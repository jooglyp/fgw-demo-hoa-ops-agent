"""Email analysis: sort one inbound email into a category from the routing rules.

The model picks a category or declines. That is all it does. Code checks that
the category exists in the rules and looks for the sentence of the email that
shares the most words with the rule of that category. If no sentence shares
enough, the email stays with a person. Code also looks up the inbox queue. The
model never names a queue and never copies text.
"""

from __future__ import annotations

import re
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
_SENTENCE = re.compile(r"(?<=[.!?])\s+")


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
    """Everything of the email that a model will see: sender, subject and body."""
    return f"{doc.meta.get('sender', '')}\n{doc.meta.get('subject', '')}\n{doc.body}"


def supporting_sentence(rule: str, doc: Document) -> str | None:
    """The sentence of the email that shares the most words with a category rule.

    The subject line counts as a sentence. Returns None when no sentence shares
    at least ``rules.MIN_SHARED_WORDS`` word stems with the rule: code then has
    nothing to show a reviewer, and the email stays with a person.
    """
    subject = str(doc.meta.get("subject", "")).strip()
    sentences = [subject, *(" ".join(t.split()) for t in _SENTENCE.split(doc.body))]
    best = max(sentences, key=lambda t: len(rules.shared_rule_words(t, rule)), default="")
    return best if len(rules.shared_rule_words(best, rule)) >= rules.MIN_SHARED_WORDS else None


def routing_problem(draft: EmailTriageDraft, packet: EvidencePacket, doc: Document) -> str | None:
    """The reason code cannot confirm the proposed route, or None when it can."""
    if draft.outcome != "propose":
        return None
    if not draft.category:
        return "MISSING_ACTION_FIELDS"
    rule = next((i.text for i in packet.items if i.chunk_id.endswith(f"#{draft.category}")), None)
    if rule is None:
        return "CATEGORY_NOT_IN_RULES"
    if supporting_sentence(rule, doc) is None:
        return "NO_SENTENCE_SUPPORTS_CATEGORY"
    return None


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
    packet: EvidencePacket,
    doc: Document,
    scopes: list[str],
    now: datetime,
    store: Store,
) -> ValidationResult:
    issues = Issues()
    if draft.outcome == "abstain":
        if draft.category:
            issues.add("ABSTAIN_WITH_ACTION")
        return issues.result()
    rule_doc = _rules(store, scopes, now)
    if rule_doc is None:
        issues.add("RULES_NOT_FOUND")
        return issues.result()
    problem = routing_problem(draft, packet, doc)
    if problem:
        issues.add(problem)
    elif draft.category not in rules.routes(rule_doc):
        issues.add("CATEGORY_NOT_IN_RULES", draft.category or "")
    return issues.result()


def parts(
    draft: EmailTriageDraft,
    packet: EvidencePacket,
    doc: Document,
    scopes: list[str],
    now: datetime,
    store: Store,
) -> Parts:
    rule_doc = _rules(store, scopes, now)
    assert rule_doc is not None and draft.category is not None
    queue = rules.routes(rule_doc)[draft.category]
    chunk_id = rule_chunk(rule_doc, draft.category)
    passage = supporting_sentence(next(i.text for i in packet.items if i.chunk_id == chunk_id), doc)
    assert passage is not None
    claim = Claim(
        kind="email_category",
        text=f'The email fits the category {draft.category}. It says: "{passage}"',
        citations=[
            Citation(
                doc_id=rule_doc.doc_id,
                version=rule_doc.version,
                chunk_id=chunk_id,
            )
        ],
    )
    return ({"category": draft.category, "inbox_queue": queue}, [rule_doc.ref()], [claim])


def redraft(proposal: Proposal) -> EmailTriageDraft:
    return EmailTriageDraft(outcome="propose", category=proposal.changes.get("category"))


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
    decline=routing_problem,
)
