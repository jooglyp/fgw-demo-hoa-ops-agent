"""Diff preview, review decisions and the deterministic executor.

The model's part ends when it has written a draft. Everything in this module
is ordinary code, and it is the same code for every workflow:

- ``build_proposal`` turns a validated draft into the proposal a reviewer sees.
- ``record_decision`` binds a human decision to the reviewer, the action, the
  resource version, the proposal digest and an expiry time.
- ``execute`` re-checks all of that against current state and applies the
  change exactly once.

An approval never overrides a failed check. It is one of the things checked.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any, Literal

from .clock import Clock
from .domain import (
    Approval,
    DiffLine,
    DiffPreview,
    DocRef,
    Document,
    Effect,
    EvidencePacket,
    Principal,
    Proposal,
    RunStatus,
)
from .errors import AccessDenied, ExecutionRefused, InvalidRequest, NotFound
from .retrieval.packet import in_force
from .store import Store, new_id
from .telemetry import span, trace_id_of
from .workflows import SPECS, WorkflowSpec, spec_for
from .workflows.contractor import validate_draft

__all__ = ["build_proposal", "execute", "preview_diff", "record_decision", "validate_draft"]


def build_proposal(
    run_id: str,
    spec: WorkflowSpec,
    draft: Any,
    packet: EvidencePacket,
    request_doc: Document,
    scopes: list[str],
    proposer: str,
    now: datetime,
    store: Store,
) -> Proposal:
    """Turn a draft that passed validation into a proposal. The workflow decides the fields."""
    changes, evidence, claims = spec.parts(draft, packet, request_doc, scopes, now, store)
    return Proposal(
        proposal_id=new_id("prop"),
        run_id=run_id,
        proposer=proposer,
        workflow=spec.name,  # pyright: ignore[reportArgumentType]
        action=spec.action,
        resource=request_doc.ref(),
        changes=changes,
        evidence=evidence,
        claims=claims,
        packet_id=packet.packet_id,
        created_at=now,
    )


def preview_diff(proposal: Proposal, store: Store) -> DiffPreview:
    """Show what approval would change, compared with the resource as it is now."""
    current = store.get_document(proposal.resource.doc_id)
    return DiffPreview(
        resource=current.ref(),
        lines=[
            DiffLine(
                field=name,
                before=None if current.meta.get(name) is None else str(current.meta.get(name)),
                after=value,
            )
            for name, value in proposal.changes.items()
        ],
    )


def record_decision(
    store: Store,
    clock: Clock,
    *,
    run_id: str,
    reviewer: Principal,
    action: Literal["approve", "reject"],
    proposal_digest: str,
    ttl_seconds: int,
) -> Approval:
    run = store.get_run(run_id)
    now = clock.now()
    trace_id = trace_id_of(run["traceparent"])
    with span(
        "approval.decide",
        traceparent=run["traceparent"],
        **{"run.id": run_id, "decision.action": action},
    ):

        def refuse(error: Exception) -> Exception:
            store.audit(
                "decision.refused",
                actor=reviewer.principal_id,
                now=now,
                run_id=run_id,
                trace_id=trace_id,
                detail={"code": getattr(error, "code", "ERROR"), "action": action},
            )
            return error

        if run["status"] != RunStatus.AWAITING_REVIEW.value:
            raise refuse(InvalidRequest(code="RUN_NOT_AWAITING_REVIEW"))
        found = store.proposal_for_run(run_id)
        if found is None:
            raise refuse(NotFound(code="PROPOSAL_NOT_FOUND"))
        proposal, _packet = found
        spec = SPECS[proposal.workflow]
        if spec.approver_role not in reviewer.roles:
            raise refuse(AccessDenied(code="REVIEWER_ROLE_REQUIRED"))
        # A reviewer cannot approve what they are not allowed to read.
        for ref in proposal.evidence:
            if store.get_document(ref.doc_id, ref.version).scope not in reviewer.scopes:
                raise refuse(AccessDenied(code="REVIEWER_SCOPE_REQUIRED"))
        if reviewer.principal_id == proposal.proposer or reviewer.principal_id.startswith("model:"):
            raise refuse(AccessDenied(code="PROPOSER_CANNOT_APPROVE"))
        if reviewer.principal_id == run["principal"]["principal_id"]:
            raise refuse(AccessDenied(code="REQUESTER_CANNOT_APPROVE"))
        if proposal_digest != proposal.digest():
            raise refuse(InvalidRequest(code="DIGEST_MISMATCH"))
        if (
            action == "approve"
            and store.current_version(proposal.resource.doc_id) != proposal.resource.version
        ):
            raise refuse(InvalidRequest(code="STALE_PROPOSAL"))
        approval = Approval(
            approval_id=new_id("appr"),
            proposal_id=proposal.proposal_id,
            proposal_digest=proposal_digest,
            run_id=run_id,
            reviewer=reviewer.principal_id,
            action=action,
            resource=proposal.resource,
            expires_at=now + timedelta(seconds=ttl_seconds),
            created_at=now,
        )
        store.save_approval(approval)
        store.audit(
            "decision.recorded",
            actor=reviewer.principal_id,
            now=now,
            run_id=run_id,
            trace_id=trace_id,
            detail={
                "approval_id": approval.approval_id,
                "action": action,
                "proposal_id": proposal.proposal_id,
                "proposal_digest": proposal_digest,
                "resource": proposal.resource.model_dump(),
                "expires_at": approval.expires_at.isoformat(),
            },
        )
        return approval


def execute(
    store: Store,
    clock: Clock,
    approval_id: str,
    as_of_scopes: list[str] | None = None,
    expected_run_id: str | None = None,
) -> Effect:
    """Apply an approved proposal, or refuse with a reason code.

    Checks, in order: the approval exists, belongs to the run that asked, and is an
    approval; the effect has not already been applied (a replay returns the first
    result); the approval is active and unexpired; it is bound to this proposal, run
    and resource version; the resource has not changed; every document version the
    proposal rests on is still the one in force; the proposed fields are ones the
    workflow may set; the proposal still passes the workflow's validation and the
    workflow, asked again now, would propose the same change.
    """
    approval = store.get_approval(approval_id)
    run = store.get_run(approval.run_id)
    trace_id = trace_id_of(run["traceparent"])
    now = clock.now()

    known: dict[str, str] = {}

    def refuse(code: str) -> Exception:
        # Another executor may have applied this very approval while the checks above ran.
        # Then the resource version has moved and the approval is consumed, and both look
        # like reasons to refuse. It is a replay, and it reports the first result.
        key = known.get("effect_key")
        late = store.get_effect(key) if key else None
        if late is not None and late.approval_id == approval_id:
            return _AlreadyApplied(late)
        store.audit(
            "execution.refused",
            actor="executor",
            now=now,
            run_id=approval.run_id,
            trace_id=trace_id,
            detail={"code": code, "approval_id": approval_id},
        )
        return ExecutionRefused(code=code)

    try:
        return _execute(
            store, approval, run, approval_id, as_of_scopes, expected_run_id, now, refuse, known
        )
    except _AlreadyApplied as done:
        store.audit(
            "execution.duplicate",
            actor="executor",
            now=now,
            run_id=approval.run_id,
            trace_id=trace_id,
            detail={"effect_key": done.effect.effect_key, "approval_id": approval_id},
        )
        return done.effect.model_copy(update={"duplicate": True})


class _AlreadyApplied(Exception):
    """Raised inside the executor when a check fails only because this approval was just applied."""

    def __init__(self, effect: Effect) -> None:
        super().__init__(effect.effect_key)
        self.effect = effect


def _execute(
    store: Store,
    approval: Approval,
    run: dict[str, Any],
    approval_id: str,
    as_of_scopes: list[str] | None,
    expected_run_id: str | None,
    now: datetime,
    refuse: Callable[[str], Exception],
    known: dict[str, str],
) -> Effect:
    trace_id = trace_id_of(run["traceparent"])
    with span("executor.execute", traceparent=run["traceparent"], **{"run.id": approval.run_id}):
        if expected_run_id is not None and approval.run_id != expected_run_id:
            raise refuse("APPROVAL_FOR_ANOTHER_RUN")
        if approval.action != "approve":
            raise refuse("NOT_AN_APPROVAL")
        proposal = store.get_proposal(approval.proposal_id)
        effect_key = proposal.digest()
        known["effect_key"] = effect_key
        prior = store.get_effect(effect_key)
        # A replay of the approval that was already carried out reports the first result.
        # Any other approval goes through every check below, however alike the proposals are.
        if prior is not None and prior.approval_id == approval_id:
            store.audit(
                "execution.duplicate",
                actor="executor",
                now=now,
                run_id=approval.run_id,
                trace_id=trace_id,
                detail={"effect_key": effect_key, "approval_id": approval_id},
            )
            return prior.model_copy(update={"duplicate": True})
        if approval.state != "active":
            raise refuse(f"APPROVAL_{approval.state.upper()}")
        if now >= approval.expires_at:
            raise refuse("APPROVAL_EXPIRED")
        if approval.proposal_digest != effect_key or approval.run_id != proposal.run_id:
            raise refuse("DIGEST_MISMATCH")
        if approval.resource != proposal.resource:
            raise refuse("RESOURCE_MISMATCH")
        if store.current_version(proposal.resource.doc_id) != proposal.resource.version:
            raise refuse("RESOURCE_CHANGED")
        if any(_evidence_changed(store, ref, now) for ref in proposal.evidence):
            raise refuse("EVIDENCE_CHANGED")
        request_doc = store.get_document(proposal.resource.doc_id, proposal.resource.version)
        spec = spec_for(request_doc)
        if spec.name != proposal.workflow or spec.action != proposal.action:
            raise refuse("WORKFLOW_MISMATCH")
        if not proposal.changes or not set(proposal.changes) <= set(spec.change_fields):
            raise refuse("CHANGE_NOT_ALLOWED")
        found = store.proposal_for_run(proposal.run_id)
        assert found is not None
        packet = EvidencePacket.model_validate_json(found[1])
        scopes = as_of_scopes if as_of_scopes is not None else list(run["principal"]["scopes"])
        if not _still_valid(spec, proposal, packet, request_doc, scopes, now, store):
            raise refuse("PREREQUISITE_FAILED")
        try:
            effect = store.apply_effect(
                effect_key=effect_key,
                run_id=approval.run_id,
                approval_id=approval_id,
                doc_id=proposal.resource.doc_id,
                from_version=proposal.resource.version,
                meta_changes={**proposal.changes, "applied_by_run": approval.run_id},
                now=now,
            )
        except ExecutionRefused as exc:
            raise refuse(exc.code) from None
        store.audit(
            "execution.duplicate" if effect.duplicate else "execution.applied",
            actor="executor",
            now=now,
            run_id=approval.run_id,
            trace_id=trace_id,
            detail={
                "effect_key": effect_key,
                "approval_id": approval_id,
                "resource_doc_id": effect.resource_doc_id,
                "from_version": effect.from_version,
                "to_version": effect.to_version,
            },
        )
        return effect


def _still_valid(
    spec: WorkflowSpec,
    proposal: Proposal,
    packet: EvidencePacket,
    request_doc: Document,
    scopes: list[str],
    now: datetime,
    store: Store,
) -> bool:
    """Validate the stored proposal again and ask the workflow what it would propose now."""
    try:
        draft = spec.redraft(proposal)
        if not spec.validate(draft, packet, request_doc, scopes, now, store).ok:
            return False
        changes, evidence, _claims = spec.parts(draft, packet, request_doc, scopes, now, store)
    except (AssertionError, KeyError, ValueError, NotFound):
        return False
    return changes == proposal.changes and evidence == proposal.evidence


def _evidence_changed(store: Store, ref: DocRef, now: datetime) -> bool:
    try:
        cited = store.get_document(ref.doc_id, ref.version)
    except NotFound:
        return True
    if in_force(cited.valid_from, cited.valid_to, now):
        return True
    # A newer version of the same document that is already in force also counts as a change.
    for version in range(ref.version + 1, store.current_version(ref.doc_id) + 1):
        newer = store.get_document(ref.doc_id, version)
        if in_force(newer.valid_from, newer.valid_to, now) is None:
            return True
    return False


def edit_request(store: Store, clock: Clock, doc_id: str, summary: str, actor: str) -> Document:
    """Change a request. This creates a new version and voids approvals bound to the old one."""
    now = clock.now()
    current = store.get_document(doc_id)
    if current.kind != "request":
        raise InvalidRequest(code="NOT_A_REQUEST")
    updated = store.add_version(doc_id, now, body=summary)
    voided = store.invalidate_approvals_for_resource(doc_id)
    store.audit(
        "request.edited",
        actor=actor,
        now=now,
        detail={"doc_id": doc_id, "new_version": updated.version, "approvals_invalidated": voided},
    )
    return updated


def packet_to_json(packet: EvidencePacket) -> str:
    return json.dumps(json.loads(packet.model_dump_json()), sort_keys=True)
