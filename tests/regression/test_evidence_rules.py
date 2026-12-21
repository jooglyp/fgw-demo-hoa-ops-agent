"""Expired, not-yet-valid and out-of-scope policy text can never support a proposal."""

from __future__ import annotations

import json
from typing import Any

import pytest

from hoa_ops_agent.models.base import ModelTurn
from hoa_ops_agent.models.scripted import ScriptedModel
from hoa_ops_agent.retrieval import packet as pk
from tests.conftest import ANA, BO, DEE, GATE, Env

pytestmark = pytest.mark.regression


def test_expired_version_is_retrieved_but_excluded_with_a_reason(env: Env) -> None:
    _run_id, view = env.run_to_review(GATE)
    selection = view["proposal"]["selection"]
    assert any(s["reason"] == pk.EXPIRED for s in selection), (
        "the expired version should have been a candidate"
    )
    selected = [s for s in selection if s["selected"]]
    expired_ids = {s["chunk_id"] for s in selection if s["reason"] == pk.EXPIRED}
    assert not expired_ids & {s["chunk_id"] for s in selected}
    cited = {c["chunk_id"] for claim in view["proposal"]["claims"] for c in claim["citations"]}
    assert cited and not cited & expired_ids


def test_only_withdrawn_policy_leads_to_abstention_without_a_proposal(env: Env) -> None:
    run_id = env.submit(
        "The fountain pump at the entrance fountain is running dry and a spray nozzle is blocked."
    )
    env.service.drain()
    view = env.service.view(run_id, DEE)
    assert view["status"] == "abstained"
    assert view["proposal"] is None
    assert "review.requested" not in env.events(run_id)


def test_requester_without_the_scope_gets_no_evidence_from_it(env: Env) -> None:
    run_id = env.submit(GATE, BO)  # Bo holds amenities only; the gate policy is common-areas
    env.service.drain()
    view = env.service.view(run_id, DEE)
    assert view["status"] == "abstained"
    retrieval = next(
        e for e in env.service.store.list_audit(run_id) if e.event == "retrieval.completed"
    )
    scopes = {
        env.service.store.get_document(c.split("@")[0], int(c.split("@v")[1].split("#")[0])).scope
        for c in retrieval.detail["chunk_ids"]
    }
    assert scopes <= {"amenities"}


def test_no_policy_at_all_leads_to_abstention(env: Env) -> None:
    run_id = env.submit("The coffee machine in the clubhouse kitchen leaks from the base.")
    env.service.drain()
    assert env.service.view(run_id, DEE)["status"] == "abstained"


class ForcedDraftModel(ScriptedModel):
    """Writes whatever draft the test supplies, to check that validation does not trust the model."""

    def __init__(self, draft_for: Any) -> None:
        super().__init__()
        self._draft_for = draft_for

    def _proposal(self, messages: list[dict[str, Any]]) -> ModelTurn:
        payload = json.loads(messages[0]["content"])
        return ModelTurn(text=json.dumps(self._draft_for(payload)))


def _draft(doc_id: str, version: int, chunk_id: str, queue: str) -> dict[str, Any]:
    cite = [{"doc_id": doc_id, "version": version, "chunk_id": chunk_id}]
    return {
        "outcome": "propose",
        "abstain_reason": None,
        "policy_ref": {"doc_id": doc_id, "version": version},
        "work_order_queue": queue,
        "claims": [
            {"kind": "policy_applies", "text": "applies", "citations": cite},
            {"kind": "contractor_queue", "text": "send it here", "citations": cite},
        ],
    }


@pytest.mark.parametrize(
    ("label", "expected_codes"),
    [
        ("expired", {"POLICY_NOT_IN_FORCE", "POLICY_NOT_IN_PACKET", "CITATION_NOT_IN_PACKET"}),
        ("other_scope", {"POLICY_OUT_OF_SCOPE", "POLICY_NOT_IN_PACKET", "CITATION_NOT_IN_PACKET"}),
        ("invented_queue", {"QUEUE_NOT_IN_EVIDENCE", "QUEUE_CLAIM_NOT_SUPPORTED"}),
        (
            "outside_root",
            {"QUEUE_NOT_ALLOWED", "QUEUE_NOT_IN_EVIDENCE", "QUEUE_CLAIM_NOT_SUPPORTED"},
        ),
        ("applies_not_cited", {"APPLIES_SECTION_NOT_CITED"}),
    ],
)
def test_a_model_that_insists_on_bad_evidence_is_stopped_by_validation(
    make_env: Any, label: str, expected_codes: set[str]
) -> None:
    from hoa_ops_agent.synth.generator import build_corpus

    corpus = build_corpus()
    expired = next(p for p in corpus if p.category == "entry-gate" and p.role == "expired")
    sibling = next(p for p in corpus if p.category == "entry-gate" and p.role == "sibling")

    def draft_for(payload: dict[str, Any]) -> dict[str, Any]:
        first = payload["evidence"][0]
        if label == "expired":
            return _draft(
                expired.doc.doc_id,
                expired.doc.version,
                f"{expired.doc.doc_id}@v1#w60o15-2",
                expired.queue,
            )
        if label == "other_scope":
            return _draft(
                sibling.doc.doc_id,
                sibling.doc.version,
                f"{sibling.doc.doc_id}@v1#w60o15-2",
                sibling.queue,
            )
        if label == "applies_not_cited":
            # Right policy and queue, but "applies" is cited to the contractor section only.
            section = next(
                e
                for e in payload["evidence"]
                if "to the contractor queue" in e["text"] and "Applies to." not in e["text"]
            )
            queue = section["text"].split("to the contractor queue ")[1].split(". ")[0]
            return _draft(section["doc_id"], section["version"], section["chunk_id"], queue)
        if label == "invented_queue":
            return _draft(
                first["doc_id"],
                first["version"],
                first["chunk_id"],
                "work-orders/common-areas/made-up",
            )
        return _draft(first["doc_id"], first["version"], first["chunk_id"], "private/../etc")

    env = make_env(model=ForcedDraftModel(draft_for))
    run_id = env.submit(GATE, ANA)
    env.service.drain()
    view = env.service.view(run_id, DEE)
    assert view["status"] == "failed"
    assert view["proposal"] is None, "an invalid draft must never become a reviewable proposal"
    codes = {i["code"] for i in view["outcome"]["validation"]["issues"]}
    assert expected_codes <= codes, codes
