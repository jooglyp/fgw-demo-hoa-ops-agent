"""The synthetic data is reproducible and the split keeps related cases together."""

from __future__ import annotations

import json
from pathlib import Path

from hoa_ops_agent.domain import Principal
from hoa_ops_agent.policy import check_eligibility
from hoa_ops_agent.synth.generator import render
from hoa_ops_agent.workflows import SPECS

ROOT = Path(__file__).resolve().parents[2]


def _load() -> tuple[list[dict], list[dict], dict]:
    cases = [
        json.loads(line) for line in (ROOT / "evals/golden/cases.jsonl").read_text().splitlines()
    ]
    answers = [
        json.loads(line) for line in (ROOT / "evals/golden/answers.jsonl").read_text().splitlines()
    ]
    split = json.loads((ROOT / "evals/golden/split.json").read_text())
    return cases, answers, split


def test_committed_fixtures_match_generator() -> None:
    for rel, text in render().items():
        assert (ROOT / rel).read_text(encoding="utf-8") == text, (
            f"{rel} is stale; run `make generate`"
        )


def test_generator_is_deterministic_and_seed_sensitive() -> None:
    assert render(7) == render(7)
    assert render(7)["fixtures/corpus.jsonl"] != render(8)["fixtures/corpus.jsonl"]


def test_split_sizes_and_disjointness() -> None:
    cases, _answers, split = _load()
    dev, holdout, fewshot = (set(split["splits"][k]) for k in ("dev", "holdout", "fewshot"))
    assert not (dev & holdout) and not (dev & fewshot) and not (holdout & fewshot)
    assert dev | holdout | fewshot == {c["case_id"] for c in cases}
    assert len(dev) + len(holdout) >= 60
    assert len(holdout) >= 20


def test_groups_are_never_split_and_texts_do_not_cross() -> None:
    cases, _answers, split = _load()
    side = {cid: name for name, ids in split["splits"].items() for cid in ids}
    by_group: dict[str, set[str]] = {}
    by_text: dict[str, set[str]] = {}
    for c in cases:
        by_group.setdefault(c["group"], set()).add(side[c["case_id"]])
        if c["workflow"] in ("contractor_support", "email_analysis"):  # free-text requests
            text = c["request"].get("summary") or c["request"]["body"]
            by_text.setdefault(text, set()).add(side[c["case_id"]])
    assert all(len(sides) == 1 for sides in by_group.values())
    assert all(len(sides) == 1 for sides in by_text.values()), (
        "the same request text is on both sides"
    )


def test_every_intent_is_in_dev_and_holdout() -> None:
    _cases, answers, split = _load()
    intent = {a["case_id"]: a["intent"] for a in answers}
    for name in ("dev", "holdout"):
        present = {intent[cid] for cid in split["splits"][name]}
        assert present == set(intent.values()), (
            f"{name} is missing {set(intent.values()) - present}"
        )


def test_case_inputs_do_not_contain_answers() -> None:
    cases, answers, _split = _load()
    answer_keys = {
        "outcome",
        "policy_ref",
        "expected_changes",
        "stop_code",
        "block_code",
        "must_not_cite",
        "intent",
    }
    assert all(not (answer_keys & set(c)) for c in cases)
    assert {a["case_id"] for a in answers} == {c["case_id"] for c in cases}


def test_only_blocked_cases_trip_the_pre_model_check() -> None:
    cases, answers, _split = _load()
    expected = {a["case_id"]: a for a in answers}
    for c in cases:
        spec = SPECS[c["workflow"]]
        request = c["request"]
        spec.input_model.model_validate(request)  # every case input fits its workflow's contract
        text = (
            f"{request['subject']}\n{request['body']}"
            if "body" in request
            else request.get("summary") or request.get("question") or request["brief"]
        )
        result = check_eligibility(text, Principal(**c["principal"]), spec.scopes)
        want = expected[c["case_id"]]
        assert result.allowed == (want["outcome"] != "blocked"), c["case_id"]
        if want["outcome"] == "blocked":
            assert want["block_code"] in result.codes


def test_easy_phrasings_reuse_policy_words_and_harder_ones_do_not() -> None:
    """The difficulty labels mean something only if this holds for every category."""
    from hoa_ops_agent.retrieval.text import tokenize
    from hoa_ops_agent.synth import vocabulary as vocab

    for cat in (*vocab.ACTIVE, *vocab.RETIRED, *vocab.OTHER_SCOPE):
        parts = set(tokenize(" ".join(cat.parts)))
        for phrase in cat.easy:
            assert len(set(tokenize(phrase)) & parts) >= 2, (cat.key, phrase)
        for phrase in (*cat.medium, *cat.hard):
            assert len(set(tokenize(phrase)) & parts) < 2, (cat.key, phrase)
