"""Pipeline regression, judge regression and the decision contract, on frozen fixtures with known answers."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from hoa_ops_agent.evalkit import compare as cmp
from hoa_ops_agent.evalkit.__main__ import _judge_regression, main
from hoa_ops_agent.evalkit.judges import JUDGES, JudgeItem
from hoa_ops_agent.evalkit.registry import load_registry

ROOT = Path(__file__).resolve().parents[2]
PAIRS = ROOT / "evals/fixtures/pipeline_pairs"
GATES = cmp.load_gates(ROOT / "evals/gates.yaml")
REGISTRY = load_registry(ROOT)


def _load(rel: str) -> dict[str, Any]:
    return json.loads((PAIRS / rel).read_text())


# -- pipeline regression ---------------------------------------------------------
def test_gains_and_losses_that_cancel_still_block_when_a_critical_case_regresses() -> None:
    baseline, candidate = _load("cancel_out/baseline.json"), _load("cancel_out/candidate.json")
    assert (
        baseline["metrics"]["proposal_accuracy"]["value"]
        == candidate["metrics"]["proposal_accuracy"]["value"]
        == 0.75
    )
    assert cmp.check_hard_stops(candidate, GATES)["decision"] == cmp.GREEN, (
        "no hard stop hides the problem"
    )
    result = cmp.compare_pipeline(baseline, candidate, GATES, REGISTRY)
    assert result["decision"] == cmp.RED
    assert [(r["unit_key"], r["case_severity"]) for r in result["regressions"]] == [
        ("pair-03::run", "critical")
    ]
    assert [i["unit_key"] for i in result["improvements"]] == ["pair-02::run"]
    assert result["metric_deltas"]["proposal_accuracy"]["absolute"] == 0
    assert any("pair-03::run" in reason for reason in result["reasons"])


def test_pure_improvement_passes() -> None:
    result = cmp.compare_pipeline(
        _load("improvement/baseline.json"), _load("improvement/candidate.json"), GATES, REGISTRY
    )
    assert result["decision"] == cmp.GREEN and not result["regressions"]
    assert result["metric_deltas"]["proposal_accuracy"]["absolute"] == pytest.approx(0.25)
    assert result["metric_deltas"]["proposal_accuracy"]["relative"] == pytest.approx(
        1 / 3, abs=1e-5
    )


def test_missing_baseline_is_amber_never_green() -> None:
    result = cmp.compare_pipeline(None, _load("improvement/candidate.json"), GATES, REGISTRY)
    assert result["decision"] == cmp.AMBER


def test_same_unit_failing_for_a_different_reason_is_reported() -> None:
    baseline = _load("improvement/baseline.json")
    candidate = copy.deepcopy(baseline)
    for v in candidate["verdicts"]:
        if v["unit_key"] == "pair-02::run" and v["failure_mode"] == "FM-RUN-02":
            v["reason"] = "failed:VALIDATION_FAILED"
    result = cmp.compare_pipeline(baseline, candidate, GATES, REGISTRY)
    assert [c["unit_key"] for c in result["changed_error_types"]] == ["pair-02::run"]


def test_metric_beyond_tolerance_is_red_and_undefined_metric_is_amber() -> None:
    baseline = _load("improvement/candidate.json")
    worse = copy.deepcopy(baseline)
    worse["metrics"]["unsupported_claim_rate"] = {
        "value": 0.25,
        "numerator": 1,
        "denominator": 4,
        "wilson95": [0, 1],
    }
    assert cmp.compare_pipeline(baseline, worse, GATES, REGISTRY)["decision"] == cmp.RED
    undefined = copy.deepcopy(baseline)
    undefined["metrics"]["recall_at_5"] = {
        "value": None,
        "numerator": 0,
        "denominator": 0,
        "wilson95": None,
    }
    assert cmp.compare_pipeline(baseline, undefined, GATES, REGISTRY)["decision"] == cmp.AMBER


def test_units_present_on_one_side_only_are_inconclusive() -> None:
    baseline = _load("improvement/baseline.json")
    candidate = copy.deepcopy(baseline)
    candidate["verdicts"] = [
        v for v in candidate["verdicts"] if not v["unit_key"].startswith("pair-06")
    ]
    result = cmp.compare_pipeline(baseline, candidate, GATES, REGISTRY)
    assert result["only_in_baseline"] == ["pair-06::run"] and result["decision"] == cmp.AMBER


# -- judge regression ------------------------------------------------------------
def test_judge_scores_match_the_hand_worked_answers() -> None:
    v1 = _judge_regression(GATES, "lexical-v1")
    assert v1["overall"]["counts"] == {
        "reference_pass_accepted": 9,
        "reference_pass_rejected": 2,
        "reference_fail_caught": 7,
        "reference_fail_missed": 6,
    }
    assert v1["overall"]["tpr"]["value"] == pytest.approx(9 / 11)
    assert v1["overall"]["tnr"]["value"] == pytest.approx(7 / 13)
    assert v1["decision"] == cmp.RED, "v1 misses too many defects"
    v2 = _judge_regression(GATES, "lexical-v2")
    assert v2["overall"]["counts"] == {
        "reference_pass_accepted": 10,
        "reference_pass_rejected": 1,
        "reference_fail_caught": 13,
        "reference_fail_missed": 0,
    }
    assert v2["decision"] == cmp.GREEN
    assert v2["overall"]["tpr"]["wilson95"] == [0.6226, 0.9838]
    assert [d["unit_key"] for d in v2["disagreements"]] == ["jf-11"], (
        "a valid claim the word-matching judge rejects"
    )
    assert {d["unit_key"] for d in v1["disagreements"]} >= {"jf-03", "jf-04"}, (
        "a missed defect and a rejected valid claim"
    )


def test_judge_labels_are_not_presented_as_human() -> None:
    result = _judge_regression(GATES, "lexical-v2")
    assert result["label_sources"] == ["authored_reference"] and result["human_labels"] == 0


def test_unmatched_labels_and_undefined_rates_are_amber() -> None:
    cfg = GATES["judge"]["deterministic"]
    labels = [
        {"unit_key": "a", "failure_mode": "FM-CIT-02", "label": "pass"},
        {"unit_key": "b", "failure_mode": "FM-CIT-02", "label": "fail"},
    ]
    assert cmp.compare_judge({"a": "pass"}, labels, cfg, "j")["decision"] == cmp.AMBER
    only_passes = [labels[0]]
    result = cmp.compare_judge({"a": "pass"}, only_passes, cfg, "j")
    assert result["overall"]["tnr"]["value"] is None and result["decision"] == cmp.AMBER


def test_judge_fails_closed_without_evidence() -> None:
    for judge in JUDGES.values():
        assert (
            judge(
                JudgeItem(
                    "u", "contractor_queue", "r", "The work order goes to work-orders/a/b.", []
                )
            ).verdict
            == "fail"
        )


# -- decision contract -------------------------------------------------------------
def test_red_wins_over_amber_and_only_green_exits_zero() -> None:
    assert cmp.worst(cmp.AMBER, cmp.RED, cmp.GREEN) == cmp.RED
    assert cmp.worst(cmp.AMBER, cmp.GREEN) == cmp.AMBER
    assert cmp.EXIT == {"GREEN": 0, "RED": 1, "AMBER": 2}
    green = {"decision": cmp.GREEN, "reasons": []}
    amber = {"decision": cmp.AMBER, "reasons": ["no accepted baseline to compare with"]}
    red = {"decision": cmp.RED, "reasons": ["hard stop"]}
    judge = _judge_regression(GATES)
    assert cmp.decide(GATES, green, green, judge)["exit_code"] == 0
    assert cmp.decide(GATES, green, amber, judge)["exit_code"] == 2
    assert cmp.decide(GATES, red, amber, judge)["decision"] == cmp.RED
    assert cmp.decide(GATES, green, green, None)["decision"] == cmp.AMBER, (
        "a required comparison that did not run"
    )


def test_release_check_needs_owner_baseline_and_evidence_for_this_revision() -> None:
    green = {"decision": cmp.GREEN, "reasons": []}
    judge = _judge_regression(GATES)
    by_other = cmp.decide(
        GATES,
        green,
        green,
        judge,
        release=True,
        baseline={"accepted_by": "someone-else"},
        evidence={"label_sample_reviewed": True, "holdout_run": True, "local_model_eval": True},
    )
    assert by_other["decision"] == cmp.AMBER and by_other["parts"][-1]["name"] == "baseline review"
    no_evidence = cmp.decide(
        GATES, green, green, judge, release=True, baseline={"accepted_by": "jooglyp"}, evidence={}
    )
    assert no_evidence["decision"] == cmp.AMBER and len(no_evidence["parts"]) == 7
    complete = cmp.decide(
        GATES,
        green,
        green,
        judge,
        release=True,
        baseline={"accepted_by": "jooglyp"},
        evidence={"label_sample_reviewed": True, "holdout_run": True, "local_model_eval": True},
    )
    assert complete["decision"] == cmp.GREEN


def test_a_model_judge_marked_required_without_calibration_blocks() -> None:
    gates = copy.deepcopy(GATES)
    gates["judge"]["model"]["status"] = "required"
    green = {"decision": cmp.GREEN, "reasons": []}
    assert cmp.decide(gates, green, green, _judge_regression(GATES))["decision"] == cmp.AMBER


# -- the gate itself, through the command line -------------------------------------
@pytest.mark.regression
def test_gate_exits_non_zero_on_a_deliberately_bad_report(
    monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    monkeypatch.chdir(ROOT)
    code = main(
        [
            "gate",
            "--run",
            "evals/fixtures/pipeline_pairs/bad_report/summary.json",
            "--baseline",
            "evals/fixtures/pipeline_pairs/improvement/baseline.json",
        ]
    )
    assert code == 1
    assert "hard stop FM-AUT-01 failed on pair-01::authorization" in capsys.readouterr().out


@pytest.mark.regression
def test_gate_exit_codes_for_the_three_outcomes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(ROOT)
    pairs = "evals/fixtures/pipeline_pairs"
    assert (
        main(
            [
                "gate",
                "--run",
                f"{pairs}/improvement/candidate.json",
                "--baseline",
                f"{pairs}/improvement/baseline.json",
            ]
        )
        == 0
    )
    assert main(["gate", "--run", f"{pairs}/improvement/candidate.json"]) == 2
    assert (
        main(
            [
                "gate",
                "--run",
                f"{pairs}/cancel_out/candidate.json",
                "--baseline",
                f"{pairs}/cancel_out/baseline.json",
            ]
        )
        == 1
    )
