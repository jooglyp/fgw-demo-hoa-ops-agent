"""Financial analysis: one budget line in one period, a computed flag, a worded note.

Code reads the ledger, computes the variance, picks the flag and cites the
ledger line. The model writes one or two sentences about figures it is given
and has no field for anything else. A note that contains a number that is not
on the ledger line, leaves out the budget or the actual amount, or states the
wrong direction is rejected.
"""

from __future__ import annotations

from datetime import datetime

from .. import rules
from ..agents.proposal_writer import structured_draft
from ..domain import (
    Citation,
    Claim,
    Document,
    EvidencePacket,
    Principal,
    Proposal,
    ValidationResult,
    VarianceNoteDraft,
    VarianceQuestion,
)
from ..harness import HarnessConfig
from ..models.base import ModelAdapter
from ..retrieval.text import tokenize
from ..store import Store
from .base import (
    Gathered,
    Issues,
    Parts,
    RequestParts,
    WorkflowSpec,
    numbers_in,
    record_in_force,
    record_packet,
    ref_text,
    unsupported_numbers,
)

SCOPE = "finance"
RULES_DOC_ID = "FIN-RULES"
# Words that state a direction. A note may not use the ones that contradict the ledger.
_OVER = {"over", "above", "overspent", "overspend", "exceeds", "exceeded"}
_UNDER = {"under", "below", "underspent", "underspend"}


def ledger_id(period: str) -> str:
    return f"LEDGER-{period}"


def make_request(request: VarianceQuestion, _principal: Principal) -> RequestParts:
    return RequestParts(
        title=f"Budget question: {request.category}, {request.period}",
        body=request.question,
        scope=SCOPE,
        meta={
            "period": request.period,
            "category": request.category,
            "variance_flag": None,
            "variance_percent": None,
            "ledger_ref": None,
        },
    )


def _facts(
    doc: Document, scopes: list[str], store: Store, now: datetime
) -> tuple[str | None, Document | None, Document | None, rules.Variance | None]:
    """Return (stop code, ledger, rules document, variance). A stop code means no proposal."""
    ledger, _latest = record_in_force(store, ledger_id(str(doc.meta["period"])), "ledger", now)
    if ledger is None:
        return "LEDGER_NOT_FOUND", None, None, None
    rule_doc, _ = record_in_force(store, RULES_DOC_ID, "rules", now)
    if rule_doc is None:
        return "RULES_NOT_FOUND", ledger, None, None
    if ledger.scope not in scopes or rule_doc.scope not in scopes:
        return "NO_EVIDENCE_IN_FORCE_AND_IN_SCOPE", ledger, rule_doc, None
    line = rules.ledger_line(ledger, str(doc.meta["category"]))
    if line is None:
        return "LINE_NOT_IN_LEDGER", ledger, rule_doc, None
    computed = rules.variance(*line)
    if computed is None:
        return "ZERO_BUDGET_NO_PERCENTAGE", ledger, rule_doc, None
    return None, ledger, rule_doc, computed


def line_chunk(ledger: Document, category: str) -> str:
    return f"{ledger.doc_id}@v{ledger.version}#line-{category}"


def gather(doc: Document, principal: Principal, store: Store, now: datetime) -> Gathered:
    stop, ledger, rule_doc, computed = _facts(doc, principal.scopes, store, now)
    records = tuple(ref_text(d) for d in (ledger, rule_doc) if d is not None)
    if stop or ledger is None or rule_doc is None or computed is None:
        return Gathered(None, stop, records)
    category = str(doc.meta["category"])
    packet = record_packet(
        [
            (ledger, f"line-{category}", rules.variance_sentence(ledger, category, computed)),
            (rule_doc, "rule", rule_doc.body),
        ],
        principal.scopes,
        now,
        budget_tokens=700,
    )
    return Gathered(packet, None, records)


def write(
    model: ModelAdapter, doc: Document, packet: EvidencePacket, harness: HarnessConfig
) -> tuple[VarianceNoteDraft, int]:
    return structured_draft(
        model,
        role="finance",
        prompt=harness.finance_prompt,
        payload={
            "question": {
                "period": doc.meta["period"],
                "category": doc.meta["category"],
                "text": doc.body,
            },
            # The model sees the ledger line only. The rule text stays with the reviewer.
            "ledger_line": next(i.text for i in packet.items if "#line-" in i.chunk_id),
        },
        contract=VarianceNoteDraft,
        limits=harness.limits,
        max_tokens=200,
    )


def validate(
    draft: VarianceNoteDraft,
    packet: EvidencePacket,
    doc: Document,
    scopes: list[str],
    now: datetime,
    store: Store,
) -> ValidationResult:
    issues = Issues()
    stop, ledger, _rule_doc, computed = _facts(doc, scopes, store, now)
    if stop or ledger is None or computed is None:
        issues.add("VARIANCE_NOT_COMPUTABLE", stop or "")
        return issues.result()
    chunk_id = line_chunk(ledger, str(doc.meta["category"]))
    line_text = next((i.text for i in packet.items if i.chunk_id == chunk_id), None)
    if line_text is None:
        issues.add("LEDGER_LINE_NOT_IN_PACKET", chunk_id)
        return issues.result()
    extra = unsupported_numbers(draft.note, line_text)
    if extra:
        issues.add("NUMBER_NOT_IN_EVIDENCE", ",".join(extra))
    stated = set(numbers_in(draft.note))
    missing = [str(n) for n in (computed.budget, computed.actual) if str(n) not in stated]
    if missing:
        issues.add("FIGURES_NOT_STATED", ",".join(missing))
    wrong_way = _OVER if computed.variance < 0 else _UNDER if computed.variance > 0 else set()
    if wrong_way & set(tokenize(draft.note)):
        issues.add("DIRECTION_DIFFERS_FROM_COMPUTED")
    return issues.result()


def parts(
    draft: VarianceNoteDraft,
    _packet: EvidencePacket,
    doc: Document,
    scopes: list[str],
    now: datetime,
    store: Store,
) -> Parts:
    _stop, ledger, rule_doc, computed = _facts(doc, scopes, store, now)
    assert ledger is not None and rule_doc is not None and computed is not None
    citation = Citation(
        doc_id=ledger.doc_id,
        version=ledger.version,
        chunk_id=line_chunk(ledger, str(doc.meta["category"])),
    )
    return (
        {
            "variance_flag": computed.flag,
            "variance_percent": str(computed.percent),
            "ledger_ref": ref_text(ledger),
        },
        [ledger.ref(), rule_doc.ref()],
        [Claim(kind="variance_note", text=draft.note, citations=[citation])],
    )


def redraft(proposal: Proposal) -> VarianceNoteDraft:
    return VarianceNoteDraft(note=proposal.claims[0].text)


SPEC = WorkflowSpec(
    name="financial_analysis",
    action="flag_budget_variance",
    approver_role="treasurer",
    scopes=frozenset({SCOPE}),
    change_fields=("variance_flag", "variance_percent", "ledger_ref"),
    input_model=VarianceQuestion,
    make_request=make_request,
    screened_text=lambda doc: doc.body,
    gather=gather,
    write=write,
    draft_model=VarianceNoteDraft,
    validate=validate,
    parts=parts,
    redraft=redraft,
)
