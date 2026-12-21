"""Financial analysis: one budget line in one period, a computed flag, a worded note.

Code reads the ledger, computes the variance and picks the flag. The model
writes one or two sentences about figures it is given. A draft whose flag
differs from the computed one, or whose note contains a number that is not in
the cited evidence, is rejected.
"""

from __future__ import annotations

from datetime import datetime

from .. import rules
from ..agents.proposal_writer import evidence_payload, structured_draft
from ..domain import (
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
from ..store import Store
from .base import (
    Gathered,
    Issues,
    Parts,
    RequestParts,
    WorkflowSpec,
    check_citations,
    record_in_force,
    record_packet,
    ref_text,
    unsupported_numbers,
)

SCOPE = "finance"
RULES_DOC_ID = "FIN-RULES"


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
            "evidence": evidence_payload(packet),
        },
        contract=VarianceNoteDraft,
        limits=harness.limits,
        max_tokens=300,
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
    if draft.outcome == "abstain":
        if draft.flag or draft.note or draft.citations:
            issues.add("ABSTAIN_WITH_ACTION")
        return issues.result()
    if not draft.flag or not draft.note:
        issues.add("MISSING_ACTION_FIELDS")
        return issues.result()
    stop, ledger, _rule_doc, computed = _facts(doc, scopes, store, now)
    if stop or ledger is None or computed is None:
        issues.add("VARIANCE_NOT_COMPUTABLE", stop or "")
        return issues.result()
    if draft.flag not in rules.FLAGS:
        issues.add("FLAG_UNKNOWN", draft.flag)
    elif draft.flag != computed.flag:
        issues.add("FLAG_DIFFERS_FROM_COMPUTED", f"{draft.flag}!={computed.flag}")
    cited_text = check_citations(draft.citations, packet, issues, "variance_note")
    if line_chunk(ledger, str(doc.meta["category"])) not in {c.chunk_id for c in draft.citations}:
        issues.add("LEDGER_LINE_NOT_CITED")
    extra = unsupported_numbers(draft.note, cited_text)
    if extra:
        issues.add("NUMBER_NOT_IN_EVIDENCE", ",".join(extra))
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
    assert draft.note is not None
    return (
        {
            "variance_flag": computed.flag,
            "variance_percent": str(computed.percent),
            "ledger_ref": ref_text(ledger),
        },
        [ledger.ref(), rule_doc.ref()],
        [Claim(kind="variance_note", text=draft.note, citations=draft.citations)],
    )


def redraft(proposal: Proposal) -> VarianceNoteDraft:
    claim = proposal.claims[0]
    return VarianceNoteDraft(
        outcome="propose",
        flag=proposal.changes.get("variance_flag"),
        note=claim.text,
        citations=claim.citations,
    )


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
