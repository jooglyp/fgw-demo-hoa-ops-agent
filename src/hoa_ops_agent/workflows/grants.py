"""Grant writing: a short need statement for one project and one grant programme.

Code decides whether the project can apply and computes the amount to request.
When the answer is no, the run stops before any model call. When it is yes, the
model writes two to five sentences, each citing the record it rests on. Code
checks the amount, the citations, the numbers and the word limit.
"""

from __future__ import annotations

from datetime import datetime

from .. import rules
from ..agents.proposal_writer import evidence_payload, structured_draft
from ..domain import (
    CitedSentence,
    Claim,
    Document,
    EvidencePacket,
    GrantSectionDraft,
    GrantSectionRequest,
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
    check_citations,
    numbers_in,
    record_in_force,
    record_packet,
    ref_text,
    unsupported_numbers,
)

SCOPE = "grants"
FACT_SHEET_ID = "FACTS-ASSOC"
MIN_SENTENCES = 2
MAX_SENTENCES = 5


def make_request(request: GrantSectionRequest, _principal: Principal) -> RequestParts:
    return RequestParts(
        title=f"Grant need statement: {request.project_id} for {request.program_id}",
        body=request.brief,
        scope=SCOPE,
        meta={
            "program_id": request.program_id,
            "project_id": request.project_id,
            "grant_section": None,
            "requested_amount": None,
            "program_ref": None,
        },
    )


def _facts(
    doc: Document, scopes: list[str], store: Store, now: datetime
) -> tuple[rules.GrantCheck, Document | None, Document | None, Document | None]:
    """Return the eligibility check and the programme, estimate and fact sheet it used."""
    # The version whose window is open now. If none is, the latest version, so that the
    # decline can say whether its window has closed or has not opened yet.
    open_now, latest = record_in_force(store, str(doc.meta["program_id"]), "grant_program", now)
    program = open_now or latest
    estimate, _ = record_in_force(store, str(doc.meta["project_id"]), "project_estimate", now)
    facts, _ = record_in_force(store, FACT_SHEET_ID, "fact_sheet", now)
    found = [d for d in (program, estimate, facts) if d is not None]
    if any(d.scope not in scopes for d in found):
        return (
            rules.GrantCheck(False, "NO_EVIDENCE_IN_FORCE_AND_IN_SCOPE"),
            program,
            estimate,
            facts,
        )
    return rules.grant_check(program, estimate, facts, now), program, estimate, facts


def computed_chunk(program: Document) -> str:
    return f"{program.doc_id}@v{program.version}#computed"


def gather(doc: Document, principal: Principal, store: Store, now: datetime) -> Gathered:
    check, program, estimate, facts = _facts(doc, principal.scopes, store, now)
    records = tuple(ref_text(d) for d in (program, estimate, facts) if d is not None)
    if not check.eligible or program is None or estimate is None or facts is None:
        return Gathered(None, check.code, records)
    packet = record_packet(
        [
            (program, "programme", program.body),
            (estimate, "estimate", estimate.body),
            (facts, "facts", facts.body),
            (program, "computed", rules.grant_sentence(program, estimate, check)),
        ],
        principal.scopes,
        now,
        budget_tokens=900,
    )
    return Gathered(packet, None, records)


def write(
    model: ModelAdapter, doc: Document, packet: EvidencePacket, harness: HarnessConfig
) -> tuple[GrantSectionDraft, int]:
    return structured_draft(
        model,
        role="grant",
        prompt=harness.grant_prompt,
        payload={
            "request": {
                "program_id": doc.meta["program_id"],
                "project_id": doc.meta["project_id"],
                "brief": doc.body,
            },
            "evidence": evidence_payload(packet),
        },
        contract=GrantSectionDraft,
        limits=harness.limits,
        max_tokens=600,
    )


def validate(
    draft: GrantSectionDraft,
    packet: EvidencePacket,
    doc: Document,
    scopes: list[str],
    now: datetime,
    store: Store,
) -> ValidationResult:
    issues = Issues()
    if draft.outcome == "abstain":
        if draft.requested_amount is not None or draft.sentences:
            issues.add("ABSTAIN_WITH_ACTION")
        return issues.result()
    if draft.requested_amount is None or not draft.sentences:
        issues.add("MISSING_ACTION_FIELDS")
        return issues.result()
    check, _program, _estimate, _facts_doc = _facts(doc, scopes, store, now)
    if not check.eligible:
        issues.add("NOT_ELIGIBLE", check.code or "")
        return issues.result()
    if draft.requested_amount != check.requested:
        issues.add("AMOUNT_DIFFERS_FROM_COMPUTED", f"{draft.requested_amount}!={check.requested}")
    if not MIN_SENTENCES <= len(draft.sentences) <= MAX_SENTENCES:
        issues.add("SECTION_LENGTH", str(len(draft.sentences)))
    words = 0
    for number, sentence in enumerate(draft.sentences, start=1):
        words += len(sentence.text.split())
        cited_text = check_citations(sentence.citations, packet, issues, f"sentence {number}")
        extra = unsupported_numbers(sentence.text, cited_text)
        if extra:
            issues.add("NUMBER_NOT_IN_EVIDENCE", f"sentence {number}: {','.join(extra)}")
    if words > check.word_limit:
        issues.add("OVER_WORD_LIMIT", f"{words}>{check.word_limit}")
    if not any(str(check.requested) in numbers_in(s.text) for s in draft.sentences):
        issues.add("AMOUNT_NOT_STATED")
    return issues.result()


def parts(
    draft: GrantSectionDraft,
    _packet: EvidencePacket,
    doc: Document,
    scopes: list[str],
    now: datetime,
    store: Store,
) -> Parts:
    check, program, estimate, facts = _facts(doc, scopes, store, now)
    assert program is not None and estimate is not None and facts is not None
    return (
        {
            "grant_section": " ".join(s.text.strip() for s in draft.sentences),
            "requested_amount": str(check.requested),
            "program_ref": ref_text(program),
        },
        [program.ref(), estimate.ref(), facts.ref()],
        [Claim(kind="grant_fact", text=s.text, citations=s.citations) for s in draft.sentences],
    )


def redraft(proposal: Proposal) -> GrantSectionDraft:
    amount = proposal.changes.get("requested_amount", "")
    return GrantSectionDraft(
        outcome="propose",
        requested_amount=int(amount) if amount.isdigit() else None,
        sentences=[CitedSentence(text=c.text, citations=c.citations) for c in proposal.claims],
    )


SPEC = WorkflowSpec(
    name="grant_writing",
    action="save_grant_section",
    approver_role="board",
    scopes=frozenset({SCOPE}),
    change_fields=("grant_section", "requested_amount", "program_ref"),
    input_model=GrantSectionRequest,
    make_request=make_request,
    screened_text=lambda doc: doc.body,
    gather=gather,
    write=write,
    draft_model=GrantSectionDraft,
    validate=validate,
    parts=parts,
    redraft=redraft,
)
