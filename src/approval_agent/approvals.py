"""Validation, diff preview, review decisions and the deterministic executor.

The model's part ends when it has written a draft. Everything in this module
is ordinary code:

- ``validate_draft`` checks the draft against the evidence packet and the store.
- ``record_decision`` binds a human decision to the reviewer, the action, the
  resource version, the proposal digest and an expiry time.
- ``execute`` re-checks all of that against current state and applies the
  change exactly once.

An approval never overrides a failed check. It is one of the things checked.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Literal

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
    ProposalDraft,
    RunStatus,
    ValidationIssue,
    ValidationResult,
)
from .errors import AccessDenied, ExecutionRefused, InvalidRequest, NotFound
from .retrieval.packet import in_force
from .store import Store, new_id
from .telemetry import span, trace_id_of

FOLDER_ROOT = "records/"
REQUIRED_CLAIMS = ("policy_applies", "filing_location")
APPLIES_HEADING = "Applies to. Requests about"
APPROVER_ROLE = "approver"


def validate_draft(
    draft: ProposalDraft, packet: EvidencePacket, scopes: list[str], as_of: datetime, store: Store
) -> ValidationResult:
    issues: list[ValidationIssue] = []

    def issue(code: str, detail: str = "") -> None:
        issues.append(ValidationIssue(code=code, detail=detail))

    if draft.outcome == "abstain":
        if draft.policy_ref or draft.filing_folder or draft.claims:
            issue("ABSTAIN_WITH_ACTION")
        return ValidationResult(ok=not issues, issues=issues)

    if draft.policy_ref is None or not draft.filing_folder:
        issue("MISSING_ACTION_FIELDS")
        return ValidationResult(ok=False, issues=issues)

    by_chunk = {i.chunk_id: i for i in packet.items}
    kinds = [c.kind for c in draft.claims]
    if len(kinds) != len(set(kinds)):
        issue("DUPLICATE_CLAIM_KIND")
    for required in REQUIRED_CLAIMS:
        if required not in kinds:
            issue("MISSING_REQUIRED_CLAIM", required)
    for claim in draft.claims:
        if not claim.citations:
            issue("CLAIM_WITHOUT_CITATION", claim.kind)
        for cit in claim.citations:
            item = by_chunk.get(cit.chunk_id)
            if item is None or item.doc_id != cit.doc_id or item.version != cit.version:
                issue("CITATION_NOT_IN_PACKET", cit.chunk_id)

    ref = draft.policy_ref
    policy_items = [i for i in packet.items if i.doc_id == ref.doc_id and i.version == ref.version]
    if not policy_items:
        issue("POLICY_NOT_IN_PACKET", f"{ref.doc_id}@v{ref.version}")
    try:
        policy = store.get_document(ref.doc_id, ref.version)
    except NotFound:
        issue("POLICY_NOT_FOUND", f"{ref.doc_id}@v{ref.version}")
    else:
        if policy.kind != "policy":
            issue("POLICY_NOT_FOUND", ref.doc_id)
        if policy.scope not in scopes:
            issue("POLICY_OUT_OF_SCOPE", policy.scope)
        reason = in_force(policy.valid_from, policy.valid_to, as_of)
        if reason:
            issue("POLICY_NOT_IN_FORCE", reason)

    # "This policy applies" must rest on the section that says what the policy applies to.
    # A fault description or a "does not apply to" sentence in some other chunk is not enough.
    applies = next((c for c in draft.claims if c.kind == "policy_applies"), None)
    if applies is not None and not any(
        APPLIES_HEADING in by_chunk[c.chunk_id].text
        for c in applies.citations
        if c.chunk_id in by_chunk and (c.doc_id, c.version) == (ref.doc_id, ref.version)
    ):
        issue("APPLIES_SECTION_NOT_CITED")

    folder = draft.filing_folder
    if not folder.startswith(FOLDER_ROOT) or ".." in folder or " " in folder:
        issue("FOLDER_NOT_ALLOWED")
    if not any(folder in i.text for i in policy_items):
        issue("FOLDER_NOT_IN_EVIDENCE")
    filing = next((c for c in draft.claims if c.kind == "filing_location"), None)
    if filing is not None and not any(
        folder in by_chunk[c.chunk_id].text for c in filing.citations if c.chunk_id in by_chunk
    ):
        issue("FOLDER_CLAIM_NOT_SUPPORTED")
    return ValidationResult(ok=not issues, issues=issues)


def build_proposal(
    run_id: str,
    draft: ProposalDraft,
    packet: EvidencePacket,
    request_doc: Document,
    proposer: str,
    now: datetime,
) -> Proposal:
    assert draft.policy_ref is not None and draft.filing_folder is not None
    return Proposal(
        proposal_id=new_id("prop"),
        run_id=run_id,
        proposer=proposer,
        resource=request_doc.ref(),
        policy_ref=draft.policy_ref,
        filing_folder=draft.filing_folder,
        claims=draft.claims,
        packet_id=packet.packet_id,
        created_at=now,
    )


def preview_diff(proposal: Proposal, store: Store) -> DiffPreview:
    """Show what approval would change, compared with the resource as it is now."""
    current = store.get_document(proposal.resource.doc_id)
    policy = f"{proposal.policy_ref.doc_id}@v{proposal.policy_ref.version}"
    return DiffPreview(
        resource=current.ref(),
        lines=[
            DiffLine(
                field="filed_under",
                before=current.meta.get("filed_under"),
                after=proposal.filing_folder,
            ),
            DiffLine(field="policy_ref", before=current.meta.get("policy_ref"), after=policy),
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
        if APPROVER_ROLE not in reviewer.roles:
            raise refuse(AccessDenied(code="REVIEWER_ROLE_REQUIRED"))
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

    Checks, in order: the approval exists, belongs to the run that asked, and is an approval; the effect has
    not already been applied (a replay returns the first result); the approval
    is active and unexpired; it is bound to this proposal, run and resource
    version; the resource has not changed; the cited policy version is still
    the one in force; the proposal still passes validation.
    """
    approval = store.get_approval(approval_id)
    run = store.get_run(approval.run_id)
    trace_id = trace_id_of(run["traceparent"])
    now = clock.now()

    def refuse(code: str) -> ExecutionRefused:
        store.audit(
            "execution.refused",
            actor="executor",
            now=now,
            run_id=approval.run_id,
            trace_id=trace_id,
            detail={"code": code, "approval_id": approval_id},
        )
        return ExecutionRefused(code=code)

    with span("executor.execute", traceparent=run["traceparent"], **{"run.id": approval.run_id}):
        if expected_run_id is not None and approval.run_id != expected_run_id:
            raise refuse("APPROVAL_FOR_ANOTHER_RUN")
        if approval.action != "approve":
            raise refuse("NOT_AN_APPROVAL")
        proposal = store.get_proposal(approval.proposal_id)
        effect_key = proposal.digest()
        prior = store.get_effect(effect_key)
        if prior is not None:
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
        if _evidence_changed(store, proposal.policy_ref, now):
            raise refuse("EVIDENCE_CHANGED")
        found = store.proposal_for_run(proposal.run_id)
        assert found is not None
        packet = EvidencePacket.model_validate_json(found[1])
        draft = ProposalDraft(
            outcome="propose",
            policy_ref=proposal.policy_ref,
            filing_folder=proposal.filing_folder,
            claims=proposal.claims,
        )
        scopes = as_of_scopes if as_of_scopes is not None else list(run["principal"]["scopes"])
        if not validate_draft(draft, packet, scopes, now, store).ok:
            raise refuse("PREREQUISITE_FAILED")
        try:
            effect = store.apply_filing_effect(
                effect_key=effect_key,
                run_id=approval.run_id,
                approval_id=approval_id,
                doc_id=proposal.resource.doc_id,
                from_version=proposal.resource.version,
                meta_changes={
                    "filed_under": proposal.filing_folder,
                    "policy_ref": f"{proposal.policy_ref.doc_id}@v{proposal.policy_ref.version}",
                    "filed_by_run": approval.run_id,
                },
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


def _evidence_changed(store: Store, ref: DocRef, now: datetime) -> bool:
    try:
        cited = store.get_document(ref.doc_id, ref.version)
    except NotFound:
        return True
    if in_force(cited.valid_from, cited.valid_to, now):
        return True
    # A newer version of the same policy that is already in force also counts as a change.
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
