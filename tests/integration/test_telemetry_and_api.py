"""One trace per run, no free text in telemetry or audit, and the HTTP surface."""

from __future__ import annotations

import json
import time
from typing import Any

import httpx
import pytest

from hoa_ops_agent import telemetry
from tests.conftest import CY, DEE, GATE, Env

SECRET_PHRASE = "zebra-umbrella-quartz"


def test_one_trace_id_covers_api_model_tool_worker_and_approval(env: Env) -> None:
    run_id, view = env.run_to_review()
    env.service.decide(run_id, CY, "approve", view["proposal"]["digest"])
    env.service.drain()
    spans = [
        s
        for s in telemetry.memory_spans()
        if f"{s.get_span_context().trace_id:032x}" == view["trace_id"]
    ]
    names = {s.name for s in spans}
    assert {
        "run.submit",
        "run.process",
        "node.eligibility",
        "node.retrieve",
        "model.call",
        "mcp.tool.search_documents",
        "node.write",
        "node.validate",
        "approval.decide",
        "node.execute",
        "executor.execute",
    } <= names
    audit_traces = {e.trace_id for e in env.service.store.list_audit(run_id)}
    assert audit_traces == {view["trace_id"]}
    # the tool span is a child of the retrieval node, even though it ran on the server side of an HTTP call
    by_id = {s.get_span_context().span_id: s for s in spans}
    tool = next(s for s in spans if s.name == "mcp.tool.search_documents")
    chain = []
    cursor = tool
    while cursor.parent is not None and cursor.parent.span_id in by_id:
        cursor = by_id[cursor.parent.span_id]
        chain.append(cursor.name)
    assert "node.retrieve" in chain


def test_request_text_and_policy_text_never_reach_spans_or_audit(env: Env) -> None:
    summary = f"The vehicle entry gate operator hums at the keypad pedestal near the {SECRET_PHRASE} marker."
    run_id, view = env.run_to_review(summary)
    env.service.decide(run_id, CY, "approve", view["proposal"]["digest"])
    env.service.drain()
    span_blob = json.dumps(
        [{"n": s.name, "a": dict(s.attributes or {})} for s in telemetry.memory_spans()],
        default=str,
    )
    audit_blob = json.dumps([e.model_dump(mode="json") for e in env.service.store.list_audit()])
    for blob in (span_blob, audit_blob):
        assert SECRET_PHRASE not in blob
        assert "Typical faults" not in blob and "Does not apply to" not in blob  # policy body text
        assert "Bearer" not in blob
    assert (
        max(
            len(str(v))
            for s in telemetry.memory_spans()
            for v in (s.attributes or {}).values()
            if isinstance(v, str)
        )
        <= 120
    )


def test_safe_attrs_withholds_long_or_structured_values() -> None:
    out = telemetry.safe_attrs(
        {"ok": "short", "n": 3, "long": "x" * 500, "obj": {"a": 1}, "none": None}
    )
    assert out == {"ok": "short", "n": 3, "long": "<500 chars withheld>", "obj": "<dict withheld>"}


def _wait_for(
    client: httpx.Client, run_id: str, wanted: set[str], user: str = "board-dee"
) -> dict[str, Any]:
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        view = client.get(f"/api/runs/{run_id}", headers={"X-Demo-User": user}).json()
        if view["status"] in wanted:
            return view
        time.sleep(0.05)
    raise AssertionError(f"run did not reach {wanted}")


def test_http_flow_with_the_embedded_worker(make_env: Any) -> None:
    env = make_env(embedded_worker=True)
    with httpx.Client(base_url=env.base_url, timeout=10) as client:
        assert client.get("/healthz").json() == {"status": "alive"}
        ready = client.get("/readyz").json()
        assert ready["ready"] is True and ready["checks"]["worker"] is True
        assert "Synthetic data" in client.get("/").text

        assert client.post("/api/requests", json={"summary": GATE, "site": "s"}).status_code == 403
        bad = client.post(
            "/api/requests", json={"summary": "", "site": "s"}, headers={"X-Demo-User": "owner-ana"}
        )
        assert bad.status_code == 422
        extra = client.post(
            "/api/requests",
            json={"summary": GATE, "site": "s", "scopes": ["reserve-projects"]},
            headers={"X-Demo-User": "owner-ana"},
        )
        assert extra.status_code == 422, "a caller cannot pass scopes in the request body"

        run_id = client.post(
            "/api/requests",
            json={"summary": GATE, "site": "North Terrace"},
            headers={"X-Demo-User": "owner-ana"},
        ).json()["run_id"]
        view = _wait_for(client, run_id, {"awaiting_review"})
        digest = view["proposal"]["digest"]

        own = client.post(
            f"/api/runs/{run_id}/decision",
            json={"action": "approve", "proposal_digest": digest},
            headers={"X-Demo-User": "owner-ana"},
        )
        assert (own.status_code, own.json()) == (403, {"error": "REVIEWER_ROLE_REQUIRED"})
        wrong = client.post(
            f"/api/runs/{run_id}/decision",
            json={"action": "approve", "proposal_digest": "0" * 64},
            headers={"X-Demo-User": "manager-cy"},
        )
        assert (wrong.status_code, wrong.json()) == (400, {"error": "DIGEST_MISMATCH"})
        ok = client.post(
            f"/api/runs/{run_id}/decision",
            json={"action": "approve", "proposal_digest": digest},
            headers={"X-Demo-User": "manager-cy"},
        )
        assert ok.status_code == 202
        done = _wait_for(client, run_id, {"executed"})
        assert (
            done["request"]["meta"]["work_order_queue"]
            == "work-orders/common-areas/entry-gate/open"
        )
        assert (
            client.get("/api/runs/run_missing", headers={"X-Demo-User": "board-dee"}).status_code
            == 404
        )
        events = [
            e["event"]
            for e in client.get(
                "/api/audit", params={"run_id": run_id}, headers={"X-Demo-User": "board-dee"}
            ).json()
        ]
        assert events[-2:] == ["execution.applied", "run.finished"]


def test_reviewer_sees_only_evidence_inside_their_scopes(env: Env) -> None:
    run_id, _view = env.run_to_review()
    from hoa_ops_agent.domain import Principal

    # An operator may open any run, but still sees only evidence inside their own scopes.
    limited_operator = Principal(principal_id="ops", scopes=["amenities"], roles=["operator"])
    limited = env.service.view(run_id, limited_operator)
    assert limited["proposal"]["evidence_items"] == []
    assert limited["proposal"]["evidence_withheld"] > 0
    assert env.service.view(run_id, DEE)["proposal"]["evidence_withheld"] == 0


def test_a_run_is_readable_by_its_requester_an_approver_in_scope_or_an_operator(env: Env) -> None:
    from hoa_ops_agent.errors import AccessDenied
    from tests.conftest import ANA, BO, CY, FAY

    run_id, _view = env.run_to_review()  # Ana's request, scope common-areas
    for allowed in (ANA, CY, DEE):
        assert env.service.view(run_id, allowed)["run_id"] == run_id
        assert run_id in {r["run_id"] for r in env.service.list_runs(allowed)}
        assert env.service.audit_for(run_id, allowed)
    for other in (BO, FAY):  # another owner; a treasurer with no approver role for this workflow
        with pytest.raises(AccessDenied):
            env.service.view(run_id, other)
        with pytest.raises(AccessDenied):
            env.service.audit_for(run_id, other)
        assert env.service.list_runs(other) == []
    with pytest.raises(AccessDenied):
        env.service.audit_for(None, CY)  # the whole log is for operators
    assert env.service.audit_for(None, DEE)
