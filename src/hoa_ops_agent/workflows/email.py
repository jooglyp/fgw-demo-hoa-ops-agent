"""Email analysis: sort one inbound email into a category from the routing rules.

The model picks a category and copies a short quote from the email that shows
why. Code checks that the category exists in the rules and that the quote is
in the email word for word, then looks up the inbox queue itself. The model
never names a queue. An email that fits no category stays with a person.
"""

from __future__ import annotations

from datetime import datetime

from .. import rules
from ..agents.proposal_writer import structured_draft
from ..domain import (
    Citation,
    Claim,
    Document,
    EmailTriageDraft,
    EvidencePacket,
    InboundEmail,
    Principal,
    Proposal,
    ValidationResult,
)
from ..harness import HarnessConfig
from ..models.base import ModelAdapter
from ..store import Store
from .base import (
    Gathered,
    Issues,
    Parts,
    RequestParts,
    WorkflowSpec,
    record_in_force,
    record_packet,
    ref_text,
)

SCOPE = "office"
RULES_DOC_ID = "ROUTING-RULES"
MIN_QUOTE_CHARS = 12


def make_request(request: InboundEmail, _principal: Principal) -> RequestParts:
    return RequestParts(
        title=f"Inbound email: {request.subject}",
        body=request.body,
        scope=SCOPE,
        meta={
            "sender": request.sender,
            "subject": request.subject,
            "category": None,
            "inbox_queue": None,
        },
    )


def email_text(doc: Document) -> str:
    return f"{doc.meta.get('subject', '')}\n{doc.body}"


def _squash(text: str) -> str:
    return " ".join(text.split())


def _rules(store: Store, scopes: list[str], now: datetime) -> Document | None:
    doc, _ = record_in_force(store, RULES_DOC_ID, "routing_rules", now)
    return doc if doc is not None and doc.scope in scopes else None


def rule_chunk(rule_doc: Document, category: str) -> str:
    return f"{rule_doc.doc_id}@v{rule_doc.version}#{category}"


def gather(_doc: Document, principal: Principal, store: Store, now: datetime) -> Gathered:
    rule_doc = _rules(store, principal.scopes, now)
    if rule_doc is None:
        return Gathered(None, "NO_EVIDENCE_IN_FORCE_AND_IN_SCOPE")
    table = rules.routes(rule_doc)
    descriptions = rule_doc.meta.get("descriptions") or {}
    packet = record_packet(
        [
            (
                rule_doc,
                category,
                f"Category {category}. {descriptions.get(category, '')} Queue {queue}.",
            )
            for category, queue in table.items()
        ],
        principal.scopes,
        now,
        budget_tokens=700,
    )
    return Gathered(packet, None, (ref_text(rule_doc),))


def write(
    model: ModelAdapter, doc: Document, packet: EvidencePacket, harness: HarnessConfig
) -> tuple[EmailTriageDraft, int]:
    return structured_draft(
        model,
        role="email",
        prompt=harness.email_prompt,
        payload={
            "email": {
                "sender": doc.meta.get("sender"),
                "subject": doc.meta.get("subject"),
                "body": doc.body,
            },
            "categories": [
                {"category": i.chunk_id.rsplit("#", 1)[1], "rule": i.text} for i in packet.items
            ],
        },
        contract=EmailTriageDraft,
        limits=harness.limits,
        max_tokens=200,
    )


def validate(
    draft: EmailTriageDraft,
    _packet: EvidencePacket,
    doc: Document,
    scopes: list[str],
    now: datetime,
    store: Store,
) -> ValidationResult:
    issues = Issues()
    if draft.outcome == "abstain":
        if draft.category or draft.quote:
            issues.add("ABSTAIN_WITH_ACTION")
        return issues.result()
    if not draft.category or not draft.quote:
        issues.add("MISSING_ACTION_FIELDS")
        return issues.result()
    rule_doc = _rules(store, scopes, now)
    if rule_doc is None:
        issues.add("RULES_NOT_FOUND")
        return issues.result()
    if draft.category not in rules.routes(rule_doc):
        issues.add("CATEGORY_NOT_IN_RULES", draft.category)
    quote = _squash(draft.quote)
    if len(quote) < MIN_QUOTE_CHARS:
        issues.add("QUOTE_TOO_SHORT")
    elif quote not in _squash(email_text(doc)):
        issues.add("QUOTE_NOT_IN_EMAIL")
    return issues.result()


def parts(
    draft: EmailTriageDraft,
    _packet: EvidencePacket,
    _doc: Document,
    scopes: list[str],
    now: datetime,
    store: Store,
) -> Parts:
    rule_doc = _rules(store, scopes, now)
    assert rule_doc is not None and draft.category is not None and draft.quote is not None
    queue = rules.routes(rule_doc)[draft.category]
    claim = Claim(
        kind="email_category",
        text=f'The email fits the category {draft.category}. It says: "{_squash(draft.quote)}"',
        citations=[
            Citation(
                doc_id=rule_doc.doc_id,
                version=rule_doc.version,
                chunk_id=rule_chunk(rule_doc, draft.category),
            )
        ],
    )
    return ({"category": draft.category, "inbox_queue": queue}, [rule_doc.ref()], [claim])


def redraft(proposal: Proposal) -> EmailTriageDraft:
    text = proposal.claims[0].text
    start, end = text.find('"'), text.rfind('"')
    return EmailTriageDraft(
        outcome="propose",
        category=proposal.changes.get("category"),
        quote=text[start + 1 : end] if 0 <= start < end else None,
    )


SPEC = WorkflowSpec(
    name="email_analysis",
    action="route_email",
    approver_role="approver",
    scopes=frozenset({SCOPE}),
    change_fields=("category", "inbox_queue"),
    input_model=InboundEmail,
    make_request=make_request,
    screened_text=email_text,
    gather=gather,
    write=write,
    draft_model=EmailTriageDraft,
    validate=validate,
    parts=parts,
    redraft=redraft,
)
