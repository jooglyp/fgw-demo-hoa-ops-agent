"""Contractor support: a repair request, the maintenance policy in force, a proposed work order.

This is the workflow with retrieval. A retrieval agent searches the policy
corpus, the packet builder drops text that is out of scope or not in force,
and the writer proposes the contractor queue the policy names.
"""

from __future__ import annotations

import re
from datetime import datetime

from ..domain import (
    Document,
    EvidencePacket,
    Principal,
    Proposal,
    ProposalDraft,
    RepairRequest,
    ValidationResult,
)
from ..errors import NotFound
from ..retrieval.packet import in_force
from ..store import Store
from .base import Issues, Parts, RequestParts, WorkflowSpec

QUEUE_ROOT = "work-orders/"
_QUEUE = re.compile(r"work-orders/[A-Za-z0-9_\-/]+")
REQUIRED_CLAIMS = ("policy_applies", "contractor_queue")
APPLIES_HEADING = "Applies to. Requests about"
SCOPES = frozenset({"common-areas", "amenities", "reserve-projects"})


def make_request(request: RepairRequest, principal: Principal) -> RequestParts:
    return RequestParts(
        title="Repair request",
        body=request.summary,
        scope=principal.scopes[0] if principal.scopes else "none",
        meta={"site": request.site, "work_order_queue": None, "policy_ref": None},
    )


def queues_named(text: str) -> set[str]:
    """Contractor queues written out in a piece of policy text, each as a whole path."""
    return set(_QUEUE.findall(text))


def as_input(doc: Document) -> RepairRequest:
    return RepairRequest(summary=doc.body, site=str(doc.meta.get("site", "unknown")))


def validate_draft(
    draft: ProposalDraft, packet: EvidencePacket, scopes: list[str], as_of: datetime, store: Store
) -> ValidationResult:
    issues = Issues()
    if draft.outcome == "abstain":
        if draft.policy_ref or draft.work_order_queue or draft.claims:
            issues.add("ABSTAIN_WITH_ACTION")
        return issues.result()

    if draft.policy_ref is None or not draft.work_order_queue:
        issues.add("MISSING_ACTION_FIELDS")
        return issues.result()

    by_chunk = {i.chunk_id: i for i in packet.items}
    ref = draft.policy_ref
    kinds = [c.kind for c in draft.claims]
    if len(kinds) != len(set(kinds)):
        issues.add("DUPLICATE_CLAIM_KIND")
    for required in REQUIRED_CLAIMS:
        if required not in kinds:
            issues.add("MISSING_REQUIRED_CLAIM", required)
    for claim in draft.claims:
        if claim.kind not in (*REQUIRED_CLAIMS, "response_window"):
            issues.add("CLAIM_KIND_NOT_ALLOWED", claim.kind)
        if not claim.citations:
            issues.add("CLAIM_WITHOUT_CITATION", claim.kind)
        for cit in claim.citations:
            item = by_chunk.get(cit.chunk_id)
            if item is None or item.doc_id != cit.doc_id or item.version != cit.version:
                issues.add("CITATION_NOT_IN_PACKET", cit.chunk_id)
            elif (cit.doc_id, cit.version) != (ref.doc_id, ref.version):
                # The proposal rests on one policy version. That version is what the reviewer's
                # scope is checked against and what the executor rechecks, so no claim may
                # lean on another document.
                issues.add("CITATION_OUTSIDE_PROPOSED_POLICY", cit.chunk_id)

    policy_items = [i for i in packet.items if i.doc_id == ref.doc_id and i.version == ref.version]
    if not policy_items:
        issues.add("POLICY_NOT_IN_PACKET", f"{ref.doc_id}@v{ref.version}")
    try:
        policy = store.get_document(ref.doc_id, ref.version)
    except NotFound:
        issues.add("POLICY_NOT_FOUND", f"{ref.doc_id}@v{ref.version}")
    else:
        if policy.kind != "policy":
            issues.add("POLICY_NOT_FOUND", ref.doc_id)
        if policy.scope not in scopes:
            issues.add("POLICY_OUT_OF_SCOPE", policy.scope)
        reason = in_force(policy.valid_from, policy.valid_to, as_of)
        if reason:
            issues.add("POLICY_NOT_IN_FORCE", reason)

    # "This policy applies" must rest on the section that says what the policy applies to.
    # A fault description or a "does not apply to" sentence in some other chunk is not enough.
    applies = next((c for c in draft.claims if c.kind == "policy_applies"), None)
    if applies is not None and not any(
        APPLIES_HEADING in by_chunk[c.chunk_id].text
        for c in applies.citations
        if c.chunk_id in by_chunk and (c.doc_id, c.version) == (ref.doc_id, ref.version)
    ):
        issues.add("APPLIES_SECTION_NOT_CITED")

    queue = draft.work_order_queue
    if not queue.startswith(QUEUE_ROOT) or ".." in queue or " " in queue:
        issues.add("QUEUE_NOT_ALLOWED")
    # The whole path must be written in the policy. A prefix of a real queue is not a queue.
    if not any(queue in queues_named(i.text) for i in policy_items):
        issues.add("QUEUE_NOT_IN_EVIDENCE")
    queue_claim = next((c for c in draft.claims if c.kind == "contractor_queue"), None)
    if queue_claim is not None and not any(
        queue in queues_named(by_chunk[c.chunk_id].text)
        for c in queue_claim.citations
        if c.chunk_id in by_chunk
    ):
        issues.add("QUEUE_CLAIM_NOT_SUPPORTED")
    return issues.result()


def _validate(
    draft: ProposalDraft,
    packet: EvidencePacket,
    _doc: Document,
    scopes: list[str],
    now: datetime,
    store: Store,
) -> ValidationResult:
    return validate_draft(draft, packet, scopes, now, store)


def _parts(
    draft: ProposalDraft,
    _packet: EvidencePacket,
    _doc: Document,
    _scopes: list[str],
    _now: datetime,
    _store: Store,
) -> Parts:
    assert draft.policy_ref is not None and draft.work_order_queue is not None
    ref = draft.policy_ref
    return (
        {"work_order_queue": draft.work_order_queue, "policy_ref": f"{ref.doc_id}@v{ref.version}"},
        [ref],
        draft.claims,
    )


def _redraft(proposal: Proposal) -> ProposalDraft:
    return ProposalDraft(
        outcome="propose",
        policy_ref=proposal.evidence[0] if proposal.evidence else None,
        work_order_queue=proposal.changes.get("work_order_queue"),
        claims=proposal.claims,
    )


SPEC = WorkflowSpec(
    name="contractor_support",
    action="open_work_order",
    approver_role="approver",
    scopes=SCOPES,
    change_fields=("work_order_queue", "policy_ref"),
    input_model=RepairRequest,
    make_request=make_request,
    # The site name reaches the model too, so it is screened with the summary.
    screened_text=lambda doc: f"{doc.meta.get('site', '')}\n{doc.body}",
    gather=None,
    write=None,
    draft_model=ProposalDraft,
    validate=_validate,
    parts=_parts,
    redraft=_redraft,
)
