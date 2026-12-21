"""An approval is good for one proposal, one resource version and a limited time.

Includes the trace the brief asks for: an outdated proposal is refused and a
fresh review of the changed request succeeds.
"""

from __future__ import annotations

import pytest

from hoa_ops_agent import approvals, telemetry
from hoa_ops_agent.errors import AccessDenied, ExecutionRefused, InvalidRequest
from tests.conftest import ANA, CY, DEE, Env

pytestmark = pytest.mark.regression


def _queue(env: Env, doc_id: str) -> object:
    return env.service.store.get_document(doc_id).meta.get("work_order_queue")


def test_edit_after_approval_is_refused_and_fresh_review_succeeds(env: Env) -> None:
    run_id, view = env.run_to_review()
    doc_id = view["request"]["doc_id"]
    env.service.decide(run_id, CY, "approve", view["proposal"]["digest"])
    env.service.edit_request(
        doc_id, "The vehicle entry gate operator hums and the gate hinge post is bent.", ANA
    )
    env.service.drain()

    refused = env.service.view(run_id, DEE)
    assert refused["status"] == "refused" and refused["outcome"]["reason"] == "APPROVAL_INVALIDATED"
    assert _queue(env, doc_id) is None, "no work order may be opened from the outdated proposal"
    assert env.service.store.count_effects(doc_id) == 0
    assert refused["proposal"]["stale"] is True

    fresh = env.service.start_run(doc_id, ANA)
    env.service.drain()
    fresh_view = env.service.view(fresh, DEE)
    assert fresh_view["proposal"]["resource"]["version"] == 2
    assert fresh_view["proposal"]["digest"] != view["proposal"]["digest"]
    env.service.decide(fresh, CY, "approve", fresh_view["proposal"]["digest"])
    env.service.drain()
    assert env.service.view(fresh, DEE)["status"] == "executed"
    assert _queue(env, doc_id) == "work-orders/common-areas/entry-gate/open"
    assert env.service.store.count_effects(doc_id) == 1

    # The refused run is one trace that shows the refusal and its reason.
    spans = [
        s
        for s in telemetry.memory_spans()
        if f"{s.get_span_context().trace_id:032x}" == refused["trace_id"]
    ]
    by_name = {s.name: s for s in spans}
    assert {
        "run.submit",
        "node.retrieve",
        "model.call",
        "mcp.tool.search_documents",
        "approval.decide",
        "executor.execute",
    } <= set(by_name)
    assert by_name["executor.execute"].attributes["error.code"] == "APPROVAL_INVALIDATED"
    assert "execution.refused" in env.events(run_id)


def test_edit_before_decision_blocks_approval_at_decision_time(env: Env) -> None:
    run_id, view = env.run_to_review()
    env.service.edit_request(view["request"]["doc_id"], "Different text now.", ANA)
    with pytest.raises(InvalidRequest) as err:
        env.service.decide(run_id, CY, "approve", view["proposal"]["digest"])
    assert err.value.code == "STALE_PROPOSAL"


def test_expired_approval_is_refused(env: Env) -> None:
    run_id, view = env.run_to_review()
    env.service.decide(run_id, CY, "approve", view["proposal"]["digest"])
    env.clock.advance(seconds=env.settings.approval_ttl_seconds + 1)
    env.service.drain()
    after = env.service.view(run_id, DEE)
    assert after["status"] == "refused" and after["outcome"]["reason"] == "APPROVAL_EXPIRED"
    assert _queue(env, view["request"]["doc_id"]) is None


def test_policy_change_after_proposal_is_refused_and_fresh_review_uses_the_new_version(
    env: Env,
) -> None:
    run_id, view = env.run_to_review(
        "A fence panel on the perimeter fence is coming off the top rail."
    )
    policy_id = view["proposal"]["evidence"][0]["doc_id"]
    updated = env.service.supersede_policy(policy_id, DEE)
    env.service.decide(run_id, CY, "approve", view["proposal"]["digest"])
    env.service.drain()
    after = env.service.view(run_id, DEE)
    assert after["status"] == "refused" and after["outcome"]["reason"] == "EVIDENCE_CHANGED"

    fresh = env.service.start_run(view["request"]["doc_id"], ANA)
    env.service.drain()
    fresh_view = env.service.view(fresh, DEE)
    assert fresh_view["proposal"]["evidence"] == [{"doc_id": policy_id, "version": updated.version}]
    assert fresh_view["proposal"]["changes"]["work_order_queue"].endswith(f"-rev{updated.version}")


def test_approval_is_bound_to_the_digest_and_the_reviewer_role(env: Env) -> None:
    run_id, view = env.run_to_review()
    with pytest.raises(InvalidRequest) as err:
        env.service.decide(run_id, CY, "approve", "0" * 64)
    assert err.value.code == "DIGEST_MISMATCH"
    with pytest.raises(AccessDenied) as denied:
        env.service.decide(run_id, ANA, "approve", view["proposal"]["digest"])
    assert denied.value.code == "REVIEWER_ROLE_REQUIRED"
    refusals = [
        e.detail["code"]
        for e in env.service.store.list_audit(run_id)
        if e.event == "decision.refused"
    ]
    assert refusals == ["DIGEST_MISMATCH", "REVIEWER_ROLE_REQUIRED"]


def test_requester_with_approver_role_cannot_approve_their_own_request(env: Env) -> None:
    run_id, view = env.run_to_review(who=CY)
    with pytest.raises(AccessDenied) as denied:
        env.service.decide(run_id, CY, "approve", view["proposal"]["digest"])
    assert denied.value.code == "REQUESTER_CANNOT_APPROVE"


def test_a_rejection_cannot_be_executed(env: Env) -> None:
    run_id, view = env.run_to_review()
    approval_id = env.service.decide(run_id, CY, "reject", view["proposal"]["digest"])
    env.service.drain()
    assert env.service.view(run_id, DEE)["status"] == "rejected"
    with pytest.raises(ExecutionRefused) as err:
        approvals.execute(env.service.store, env.clock, approval_id)
    assert err.value.code == "NOT_AN_APPROVAL"
    assert _queue(env, view["request"]["doc_id"]) is None


def test_an_approval_from_another_run_cannot_be_used(env: Env) -> None:
    run_a, view_a = env.run_to_review()
    run_b, view_b = env.run_to_review(
        "A fence panel on the perimeter fence is coming off the top rail."
    )
    approval_b = approvals.record_decision(
        env.service.store,
        env.clock,
        run_id=run_b,
        reviewer=CY,
        action="approve",
        proposal_digest=view_b["proposal"]["digest"],
        ttl_seconds=900,
    )
    # A resume message for run A that names run B's approval.
    env.service.store.enqueue(
        run_a,
        "resume",
        {"approval_id": approval_b.approval_id, "action": "approve"},
        env.clock.now(),
    )
    env.service.drain()
    after = env.service.view(run_a, DEE)
    assert after["status"] == "refused" and after["outcome"]["reason"] == "APPROVAL_FOR_ANOTHER_RUN"
    assert _queue(env, view_a["request"]["doc_id"]) is None
    assert _queue(env, view_b["request"]["doc_id"]) is None, "run B's approval was not spent either"
