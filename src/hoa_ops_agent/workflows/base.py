"""What every workflow has to provide, and helpers the desk workflows share.

A workflow turns one typed input into at most one proposed change to its own
request document. The supervisor graph, the approval binding and the executor
are the same for all of them. A workflow supplies:

- who may submit and which role may approve;
- how evidence is gathered (a retrieval agent, or deterministic record lookups);
- a writer with a typed draft contract;
- a validator, which also runs again at execution time;
- the fields approval may set, as an allowlist.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from ..domain import (
    Citation,
    Claim,
    DocRef,
    Document,
    EvidenceItem,
    EvidencePacket,
    Principal,
    Proposal,
    SelectionRecord,
    Strict,
    ValidationIssue,
    ValidationResult,
)
from ..errors import NotFound
from ..harness import HarnessConfig
from ..models.base import ModelAdapter
from ..retrieval.packet import OUT_OF_SCOPE, SELECTED, in_force
from ..retrieval.text import estimate_tokens
from ..store import Store

_NUMBER = re.compile(r"\d+(?:\.\d+)?")


@dataclass(frozen=True)
class Gathered:
    """Result of gathering evidence: a packet, or the reason the run stops without one."""

    packet: EvidencePacket | None
    stop: str | None = None
    records: tuple[str, ...] = ()


@dataclass(frozen=True)
class RequestParts:
    title: str
    body: str
    scope: str
    meta: dict[str, Any]


Parts = tuple[dict[str, str], list[DocRef], list[Claim]]


@dataclass(frozen=True)
class WorkflowSpec:
    name: str
    action: str
    approver_role: str
    scopes: frozenset[str]  # a requester needs at least one of these
    change_fields: tuple[str, ...]  # the only fields approval may set on the request
    input_model: type[Strict]
    make_request: Callable[[Any, Principal], RequestParts]
    screened_text: Callable[[Document], str]  # text checked before any model or tool call
    # None means the retrieval agent gathers evidence through the search tool.
    gather: Callable[[Document, Principal, Store, datetime], Gathered] | None
    # None means the supervisor runs the contractor-support writer steps.
    write: (
        Callable[[ModelAdapter, Document, EvidencePacket, HarnessConfig], tuple[Strict, int]] | None
    )
    draft_model: type[Strict]
    validate: Callable[
        [Any, EvidencePacket, Document, list[str], datetime, Store], ValidationResult
    ]
    parts: Callable[[Any, EvidencePacket, Document, list[str], datetime, Store], Parts]
    redraft: Callable[[Proposal], Strict]  # rebuild the draft from a stored proposal
    # Code's own reason to leave the request with a person after reading the draft, or None.
    decline: Callable[[Any, EvidencePacket, Document], str | None] | None = None


class Issues:
    def __init__(self) -> None:
        self.items: list[ValidationIssue] = []

    def add(self, code: str, detail: str = "") -> None:
        self.items.append(ValidationIssue(code=code, detail=detail))

    def result(self) -> ValidationResult:
        return ValidationResult(ok=not self.items, issues=self.items)


def record_in_force(
    store: Store, doc_id: str, record_type: str, now: datetime
) -> tuple[Document | None, Document | None]:
    """Find a record by id. Returns (version in force now, latest version); either may be None."""
    try:
        latest = store.get_document(doc_id)
    except NotFound:
        return None, None
    if latest.kind != "record" or latest.meta.get("record_type") != record_type:
        return None, None
    for version in range(latest.version, 0, -1):
        doc = store.get_document(doc_id, version)
        if in_force(doc.valid_from, doc.valid_to, now) is None:
            return doc, latest
    return None, latest


def record_packet(
    parts: list[tuple[Document, str, str]], scopes: list[str], as_of: datetime, budget_tokens: int
) -> EvidencePacket:
    """Build an evidence packet from record lookups: (document, chunk suffix, text) triples.

    The same scope rule as retrieved evidence applies: text from a document the
    requester's scopes do not cover is left out and recorded as left out.
    """
    items: list[EvidenceItem] = []
    selection: list[SelectionRecord] = []
    used = 0
    for doc, suffix, text in parts:
        chunk_id = f"{doc.doc_id}@v{doc.version}#{suffix}"
        if doc.scope not in scopes:
            selection.append(
                SelectionRecord(
                    chunk_id=chunk_id,
                    doc_id=doc.doc_id,
                    version=doc.version,
                    selected=False,
                    reason=OUT_OF_SCOPE,
                )
            )
            continue
        tokens = estimate_tokens(text) + estimate_tokens(doc.title) + 12
        used += tokens
        items.append(
            EvidenceItem(
                chunk_id=chunk_id,
                doc_id=doc.doc_id,
                version=doc.version,
                scope=doc.scope,
                title=doc.title,
                text=text,
                tokens=tokens,
            )
        )
        selection.append(
            SelectionRecord(
                chunk_id=chunk_id,
                doc_id=doc.doc_id,
                version=doc.version,
                selected=True,
                reason=SELECTED,
                tokens=tokens,
            )
        )
    digest = hashlib.sha256("|".join(i.chunk_id for i in items).encode()).hexdigest()[:16]
    return EvidencePacket(
        packet_id=f"pkt_{digest}",
        as_of=as_of,
        budget_tokens=budget_tokens,
        used_tokens=used,
        items=items,
        selection=selection,
    )


def check_citations(
    citations: list[Citation], packet: EvidencePacket, issues: Issues, what: str
) -> str:
    """Check that citations exist and point into the packet. Returns the cited text."""
    by_chunk = {i.chunk_id: i for i in packet.items}
    if not citations:
        issues.add("CLAIM_WITHOUT_CITATION", what)
    cited: list[str] = []
    for cit in citations:
        item = by_chunk.get(cit.chunk_id)
        if item is None or item.doc_id != cit.doc_id or item.version != cit.version:
            issues.add("CITATION_NOT_IN_PACKET", cit.chunk_id)
        else:
            cited.append(item.text)
    return " ".join(cited)


def numbers_in(text: str) -> list[str]:
    return _NUMBER.findall(text)


def unsupported_numbers(text: str, supporting_text: str) -> list[str]:
    """Numbers written in ``text`` that do not appear in ``supporting_text``."""
    known = set(numbers_in(supporting_text))
    return [n for n in numbers_in(text) if n not in known]


def ref_text(doc: Document) -> str:
    return f"{doc.doc_id}@v{doc.version}"
