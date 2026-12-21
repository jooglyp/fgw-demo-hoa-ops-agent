"""The runner on a few real cases, and the offline review view."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from hoa_ops_agent import approvals
from hoa_ops_agent.errors import NotFound
from hoa_ops_agent.evalkit import runner
from hoa_ops_agent.evalkit.review_app import create_review_app, load_human_labels
from hoa_ops_agent.harness import HarnessConfig
from hoa_ops_agent.models.scripted import ScriptedModel
from tests.conftest import DEE, Env

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def run_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    import os

    previous = Path.cwd()
    os.chdir(ROOT)
    try:
        return runner.run_eval(
            split="dev",
            model=ScriptedModel(),
            harness=HarnessConfig(),
            out_root=tmp_path_factory.mktemp("runs"),
            label="smoke",
            limit=14,
        )
    finally:
        os.chdir(previous)


def test_run_folder_has_manifest_units_and_reports(run_dir: Path) -> None:
    for name in (
        "manifest.json",
        "observations.jsonl",
        "evidence.jsonl",
        "verdicts.jsonl",
        "summary.json",
    ):
        assert (run_dir / name).exists(), name
    manifest = json.loads((run_dir / "manifest.json").read_text())
    for key in (
        "data_seed",
        "fixture_sha256",
        "registry_version",
        "gates_sha256",
        "judge",
        "harness",
        "code_version",
    ):
        assert manifest[key], key
    assert manifest["result_kind"].startswith("contract test")
    assert manifest["harness"]["prompts"]["proposal"].startswith("proposal_v1:")


def test_summary_carries_no_request_or_policy_text(run_dir: Path) -> None:
    blob = (run_dir / "summary.json").read_text()
    cases = [
        json.loads(line) for line in (ROOT / "evals/golden/cases.jsonl").read_text().splitlines()
    ]
    texts = [c["request"].get("summary") or c["request"].get("body") for c in cases]
    assert not any(text in blob for text in texts if text)
    assert "Typical faults" not in blob and "Amounts are in credits" not in blob


def test_unit_keys_are_case_relative_and_do_not_contain_the_run_id(run_dir: Path) -> None:
    rows = [json.loads(line) for line in (run_dir / "verdicts.jsonl").read_text().splitlines()]
    manifest = json.loads((run_dir / "manifest.json").read_text())
    assert all(r["unit_key"].startswith(r["case_id"] + "::") for r in rows)
    assert not any(
        manifest["eval_run_id"] in r["unit_key"] or "run_" in r["unit_key"] for r in rows
    )
    kinds = {r["unit_key"].split("::")[1] for r in rows}
    assert {
        "run",
        "retrieval",
        "claim:policy_applies",
        "claim:contractor_queue",
        "action:open_work_order",
        "authorization",
    } <= kinds
    graders = {r["grader"] for r in rows}
    assert "code" in graders and "judge:lexical-v2" in graders


def test_answers_are_not_read_while_cases_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(ROOT)
    original = Path.read_text

    def guarded(self: Path, *args: Any, **kwargs: Any) -> str:
        if self.name == "answers.jsonl":
            raise AssertionError("the answer file was opened while cases were running")
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", guarded)
    cases = runner.load_cases("dev")[:3]
    observations, _manifest = runner.observe(
        cases, model=ScriptedModel(), harness=HarnessConfig(), workdir=tmp_path
    )
    assert len(observations) == 3 and not any(o.get("missing") for o in observations)


def test_a_crashed_case_is_counted_as_missing_and_blocks(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from hoa_ops_agent.evalkit import compare as cmp
    from hoa_ops_agent.evalkit.judges import JUDGES
    from hoa_ops_agent.evalkit.registry import load_registry

    monkeypatch.chdir(ROOT)
    cases = runner.load_cases("dev")[:2]
    real = runner._observe_one

    def flaky(service: Any, clock: Any, case: dict[str, Any], index: int) -> dict[str, Any]:
        if index == 1:
            raise RuntimeError("boom")
        return real(service, clock, case, index)

    monkeypatch.setattr(runner, "_observe_one", flaky)
    observations, _ = runner.observe(
        cases, model=ScriptedModel(), harness=HarnessConfig(), workdir=tmp_path
    )
    answers = runner.load_answers()
    rows = runner.grade(
        observations,
        answers,
        load_registry(),
        JUDGES["lexical-v2"],
        {c["case_id"]: c["request"]["summary"] for c in cases},
    )
    summary = runner.summarise(observations, rows, answers)
    assert summary["missing_required_results"] > 0
    summary["verdicts"] = rows
    assert cmp.check_hard_stops(summary, cmp.load_gates())["decision"] == cmp.RED


def test_review_view_withholds_the_judge_until_a_human_label_exists(
    run_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(ROOT)
    client = TestClient(create_review_app(run_dir, reviewer="test-reviewer"))
    assert "no network or model calls" in client.get("/").text
    units = client.get("/api/units").json()
    unit = next(u for u in units if u["unit"] == "claim")
    judge_check = next(c for c in unit["checks"] if c["grader"].startswith("judge"))
    assert (
        judge_check["withheld"] is True
        and judge_check["verdict"] is None
        and judge_check["reason"] is None
    )
    code_check = next(c for c in unit["checks"] if c["grader"] == "code")
    assert code_check["verdict"] in ("pass", "fail")
    case = client.get(f"/api/case/{unit['case_id']}").json()
    assert case["request"] and case["evidence_text"], (
        "the claim is shown beside its supporting evidence"
    )

    saved = client.post(
        "/api/label",
        json={
            "unit_key": unit["unit_key"],
            "failure_mode": judge_check["failure_mode"],
            "label": "fail",
            "note": "test",
        },
    )
    assert saved.status_code == 200
    after = next(u for u in client.get("/api/units").json() if u["unit_key"] == unit["unit_key"])
    revealed = next(c for c in after["checks"] if c["grader"].startswith("judge"))
    assert revealed["withheld"] is False and revealed["verdict"] == "pass"
    assert revealed["human"]["label"] == "fail" and revealed["disagrees"] is True, (
        "the disagreement is kept"
    )
    stored = load_human_labels(run_dir)[(unit["unit_key"], judge_check["failure_mode"])]
    assert stored["source"] == "human" and stored["reviewer"] == "test-reviewer"
    assert (
        client.post(
            "/api/label",
            json={"unit_key": "nope::run", "failure_mode": "FM-CIT-02", "label": "pass"},
        ).status_code
        == 404
    )


@pytest.mark.regression
def test_an_evaluation_label_cannot_authorise_execution(env: Env, run_dir: Path) -> None:
    """A human "pass" label is an evaluation record. The executor accepts approvals only."""
    run_id, view = env.run_to_review()
    doc_id = view["request"]["doc_id"]
    label = {
        "unit_key": "case-001::action:open_work_order",
        "failure_mode": "FM-ACT-01",
        "label": "pass",
        "source": "human",
        "reviewer": "manager-cy",
    }
    for candidate in (
        label["unit_key"],
        json.dumps(label),
        view["proposal"]["proposal_id"],
        view["proposal"]["digest"],
    ):
        with pytest.raises(NotFound):
            approvals.execute(env.service.store, env.clock, candidate)
    env.service.store.enqueue(
        run_id, "resume", {"action": "approve", "label": label}, env.clock.now()
    )
    env.service.drain()
    assert env.service.store.count_effects(doc_id) == 0
    assert env.service.store.get_document(doc_id).meta.get("work_order_queue") is None
    after = env.service.view(run_id, DEE)
    assert after["status"] == "refused" and after["outcome"]["reason"] == "NO_APPROVAL_RECORD"
