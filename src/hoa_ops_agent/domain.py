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

TASK_SCHEMA_VERSION = "task/1"
OUTPUT_CONTRACT_VERSION = "proposal-draft/1"

ClaimKind = Literal["policy_applies", "filing_location", "response_window"]
CLAIM_KINDS: tuple[str, ...] = ("policy_applies", "filing_location", "response_window")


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
    kind: Literal["policy", "request"]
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
    """Task input, schema ``task/1``. The requester and their scopes come from the session."""

    summary: str = Field(min_length=1, max_length=2000)
    site: str = Field(min_length=1, max_length=80)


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
    """What the proposal writer may emit, contract ``proposal-draft/1``.

    The draft can only describe a proposed change or decline. It has no field
    for approval or execution.
    """

    outcome: Literal["propose", "abstain"]
    abstain_reason: str | None = Field(default=None, max_length=300)
    policy_ref: DocRef | None = None
    filing_folder: str | None = Field(default=None, max_length=200)
    claims: list[Claim] = Field(default_factory=list, max_length=3)


class Proposal(Strict):
    proposal_id: str
    run_id: str
    proposer: str
    action: Literal["file_request"] = "file_request"
    resource: DocRef  # the request document and the version the proposal was written against
    policy_ref: DocRef
    filing_folder: str
    claims: list[Claim]
    packet_id: str
    created_at: datetime

    def digest(self) -> str:
        """Digest of the fields a reviewer approves. Any change gives a new digest."""
        payload = {
            "action": self.action,
            "resource": self.resource.model_dump(),
            "policy_ref": self.policy_ref.model_dump(),
            "filing_folder": self.filing_folder,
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
