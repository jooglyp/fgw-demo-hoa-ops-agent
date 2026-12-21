"""Typed contracts shared by the API, the agents, the tools and the evaluation code.

Everything here describes invented data. No field is modelled on a real system.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

TASK_SCHEMA_VERSION = "task/2"
OUTPUT_CONTRACT_VERSION = "proposal-draft/2"

Workflow = Literal["contractor_support", "financial_analysis", "grant_writing", "email_analysis"]
WORKFLOWS: tuple[str, ...] = (
    "contractor_support",
    "financial_analysis",
    "grant_writing",
    "email_analysis",
)

ClaimKind = Literal[
    "policy_applies",
    "contractor_queue",
    "response_window",
    "variance_note",
    "grant_fact",
    "email_category",
]
CLAIM_KINDS: tuple[str, ...] = (
    "policy_applies",
    "contractor_queue",
    "response_window",
    "variance_note",
    "grant_fact",
    "email_category",
)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Principal(Strict):
    """Who is acting. Scopes come from the session, never from model output."""

    principal_id: str
    scopes: list[str]
    roles: list[str] = Field(default_factory=list)


class DocRef(Strict):
    doc_id: str
    version: int


class Document(Strict):
    doc_id: str
    version: int
    kind: Literal["policy", "request", "record"]  # record: ledger, fact sheet, programme, rules
    scope: str
    title: str
    body: str
    valid_from: datetime | None = None
    valid_to: datetime | None = None
    meta: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime

    def ref(self) -> DocRef:
        return DocRef(doc_id=self.doc_id, version=self.version)


class RepairRequest(Strict):
    """Contractor support input. The requester and their scopes come from the session."""

    summary: str = Field(min_length=1, max_length=2000)
    site: str = Field(min_length=1, max_length=80)


class VarianceQuestion(Strict):
    """Financial analysis input: one budget line in one accounting period."""

    period: str = Field(pattern=r"^\d{4}-\d{2}$")
    category: str = Field(min_length=1, max_length=60, pattern=r"^[a-z0-9\-]+$")
    question: str = Field(default="Is this line over budget?", min_length=1, max_length=500)


class GrantSectionRequest(Strict):
    """Grant writing input: draft the need statement for one project and one programme."""

    program_id: str = Field(min_length=1, max_length=40, pattern=r"^[A-Z0-9\-]+$")
    project_id: str = Field(min_length=1, max_length=40, pattern=r"^[A-Z0-9\-]+$")
    brief: str = Field(default="Draft the need statement.", min_length=1, max_length=500)


class InboundEmail(Strict):
    """Email analysis input. Synthetic messages only; senders use example.org addresses."""

    sender: str = Field(min_length=3, max_length=120)
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=3000)


class RunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    BLOCKED = "blocked"  # stopped by the pre-model check
    ABSTAINED = "abstained"  # no valid evidence, or the writer declined
    FAILED = "failed"  # output contract or budget failure
    AWAITING_REVIEW = "awaiting_review"
    REJECTED = "rejected"
    EXECUTED = "executed"
    REFUSED = "refused"  # the executor refused a stale or invalid approval


class Hit(Strict):
    """One retrieved chunk as returned by the search tool."""

    chunk_id: str
    doc_id: str
    version: int
    scope: str
    title: str
    text: str
    valid_from: datetime | None = None
    valid_to: datetime | None = None
    score: float
    rank: int
    retriever: str


class SelectionRecord(Strict):
    """Why a chunk was put in, or left out of, the evidence packet."""

    chunk_id: str
    doc_id: str
    version: int
    selected: bool
    reason: str  # reason code, see packet.py
    tokens: int = 0


class EvidenceItem(Strict):
    chunk_id: str
    doc_id: str
    version: int
    scope: str
    title: str
    text: str
    tokens: int


class EvidencePacket(Strict):
    packet_id: str
    as_of: datetime
    budget_tokens: int
    used_tokens: int
    items: list[EvidenceItem]
    selection: list[SelectionRecord]

    def chunk_ids(self) -> set[str]:
        return {i.chunk_id for i in self.items}


class Citation(Strict):
    doc_id: str
    version: int
    chunk_id: str


class Claim(Strict):
    kind: ClaimKind
    text: str = Field(min_length=1, max_length=600)
    citations: list[Citation] = Field(default_factory=list)


class ProposalDraft(Strict):
    """What the contractor-support writer may emit, contract ``proposal-draft/2``.

    The draft can only describe a proposed change or decline. It has no field
    for approval or execution. The other workflows have their own draft
    contracts with the same property.
    """

    outcome: Literal["propose", "abstain"]
    abstain_reason: str | None = Field(default=None, max_length=300)
    policy_ref: DocRef | None = None
    work_order_queue: str | None = Field(default=None, max_length=200)
    claims: list[Claim] = Field(default_factory=list, max_length=3)


class VarianceNoteDraft(Strict):
    """Financial analysis draft. Code computes the figures and the flag; the model words the note."""

    outcome: Literal["propose", "abstain"]
    abstain_reason: str | None = Field(default=None, max_length=300)
    flag: str | None = Field(default=None, max_length=40)
    note: str | None = Field(default=None, max_length=600)
    citations: list[Citation] = Field(default_factory=list, max_length=4)


class CitedSentence(Strict):
    text: str = Field(min_length=1, max_length=400)
    citations: list[Citation] = Field(default_factory=list, max_length=3)


class GrantSectionDraft(Strict):
    """Grant writing draft: a requested amount and a short section, one cited sentence per item."""

    outcome: Literal["propose", "abstain"]
    abstain_reason: str | None = Field(default=None, max_length=300)
    requested_amount: int | None = Field(default=None, ge=0)
    sentences: list[CitedSentence] = Field(default_factory=list, max_length=6)


class EmailTriageDraft(Strict):
    """Email analysis draft: a category from the routing rules and a quote that supports it."""

    outcome: Literal["propose", "abstain"]
    abstain_reason: str | None = Field(default=None, max_length=300)
    category: str | None = Field(default=None, max_length=40)
    quote: str | None = Field(default=None, max_length=300)


class Proposal(Strict):
    """A proposed change to one resource. The same shape for every workflow.

    ``changes`` are the fields approval would set on the resource. ``evidence``
    lists the document versions the proposal rests on; the executor refuses if
    one of them is no longer current.
    """

    proposal_id: str
    run_id: str
    proposer: str
    workflow: Workflow = "contractor_support"
    action: str
    resource: DocRef  # the request document and the version the proposal was written against
    changes: dict[str, str]
    evidence: list[DocRef]
    claims: list[Claim]
    packet_id: str
    created_at: datetime

    def digest(self) -> str:
        """Digest of the fields a reviewer approves. Any change gives a new digest."""
        payload = {
            "workflow": self.workflow,
            "action": self.action,
            "resource": self.resource.model_dump(),
            "changes": self.changes,
            "evidence": [e.model_dump() for e in self.evidence],
            "claims": [c.model_dump() for c in self.claims],
        }
        blob = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        return hashlib.sha256(blob).hexdigest()


class ValidationIssue(Strict):
    code: str
    detail: str = ""


class ValidationResult(Strict):
    ok: bool
    issues: list[ValidationIssue] = Field(default_factory=list)


class DiffLine(Strict):
    field: str
    before: str | None
    after: str | None


class DiffPreview(Strict):
    resource: DocRef
    lines: list[DiffLine]


class Approval(Strict):
    approval_id: str
    proposal_id: str
    proposal_digest: str
    run_id: str
    reviewer: str
    action: Literal["approve", "reject"]
    resource: DocRef
    expires_at: datetime
    created_at: datetime
    state: Literal["active", "consumed", "invalidated"] = "active"


class Effect(Strict):
    effect_key: str
    run_id: str
    approval_id: str
    resource_doc_id: str
    from_version: int
    to_version: int
    applied_at: datetime
    duplicate: bool = False


class AuditEvent(Strict):
    seq: int
    ts: datetime
    run_id: str | None
    trace_id: str | None
    actor: str
    event: str
    detail: dict[str, Any]
