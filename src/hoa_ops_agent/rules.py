"""Deterministic rules for the desk workflows. All thresholds are invented for this demo.

Numbers and decisions come from the functions in this module. A model may word
a note or a sentence about them; it never computes them, and a draft whose
values differ from these is rejected by validation and again at execution.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from fractions import Fraction

from .domain import Document
from .retrieval.packet import in_force
from .retrieval.text import stem, tokenize

# -- financial analysis -------------------------------------------------------------------
FINANCE_RULES_VERSION = "finance/1"
WATCH_PERCENT = 5.0  # more than this over budget: watch
REVIEW_PERCENT = 15.0  # more than this over budget: review; more than this under: note
FLAGS = ("within_budget", "watch", "over_budget_review", "underspend_note")


@dataclass(frozen=True)
class Variance:
    budget: int
    actual: int
    variance: int
    percent: float
    flag: str


def ledger_line(ledger: Document, category: str) -> tuple[int, int] | None:
    """Budget and actual for one line of a ledger document, or None if the line does not exist."""
    line = (ledger.meta.get("lines") or {}).get(category)
    if not isinstance(line, dict):
        return None
    return int(line["budget"]), int(line["actual"])


def variance(budget: int, actual: int) -> Variance | None:
    """Variance of one budget line. None when the budget is zero or negative: a percentage
    is undefined there, and it is reported as undefined, never as zero.

    The flag is decided on the exact figures. The percentage is rounded to one decimal for
    display only, so 15.04 percent is shown as 15.0 and is still more than 15.
    """
    if budget <= 0:
        return None
    diff = actual - budget
    exact = Fraction(100 * diff, budget)
    watch, review = Fraction(str(WATCH_PERCENT)), Fraction(str(REVIEW_PERCENT))
    if exact > review:
        flag = "over_budget_review"
    elif exact > watch:
        flag = "watch"
    elif exact < -review:
        flag = "underspend_note"
    else:
        flag = "within_budget"
    percent = round(float(exact), 1) + 0.0  # adding 0.0 turns -0.0 into 0.0
    return Variance(budget=budget, actual=actual, variance=diff, percent=percent, flag=flag)


def variance_sentence(ledger: Document, category: str, v: Variance) -> str:
    if v.variance == 0:
        direction = ", on budget"
    else:
        direction = " over budget" if v.variance > 0 else " under budget"
    return (
        f"Ledger {ledger.doc_id} version {ledger.version}, period {ledger.meta.get('period')}, "
        f"budget line {category}: budget {v.budget} credits, actual {v.actual} credits, "
        f"difference {abs(v.variance)} credits, {abs(v.percent)} percent{direction}. "
        f"Flag computed by rule {FINANCE_RULES_VERSION}: {v.flag}."
    )


def finance_rule_text() -> str:
    return (
        f"Rule {FINANCE_RULES_VERSION}. A line more than {WATCH_PERCENT:g} percent over budget is "
        f"flagged watch. A line more than {REVIEW_PERCENT:g} percent over budget is flagged "
        f"over_budget_review. A line more than {REVIEW_PERCENT:g} percent under budget is flagged "
        "underspend_note. Any other line is flagged within_budget. The flag is decided on the "
        "exact figures; percentages are shown rounded to one decimal. A line with a zero budget "
        "has no percentage and gets no flag."
    )


# -- grant writing ------------------------------------------------------------------------
GRANT_RULES_VERSION = "grants/1"


@dataclass(frozen=True)
class GrantCheck:
    eligible: bool
    code: str | None  # why not, when not eligible
    cost: int = 0
    match_required: int = 0  # the least the applicant must pay under the programme's terms
    requested: int = 0
    own_funds: int = 0  # what the applicant pays: the cost less the requested amount
    word_limit: int = 0


def grant_check(
    program: Document | None, estimate: Document | None, facts: Document | None, now: datetime
) -> GrantCheck:
    """Can this project apply to this programme, and for how much?"""
    if program is None:
        return GrantCheck(False, "PROGRAM_NOT_FOUND")
    if estimate is None:
        return GrantCheck(False, "PROJECT_NOT_FOUND")
    if facts is None:
        return GrantCheck(False, "FACT_SHEET_NOT_FOUND")
    reason = in_force(program.valid_from, program.valid_to, now)
    if reason:
        return GrantCheck(
            False, "WINDOW_CLOSED" if reason == "EXCLUDED_EXPIRED" else "WINDOW_NOT_YET_OPEN"
        )
    if estimate.meta.get("project_type") not in (program.meta.get("eligible") or []):
        return GrantCheck(False, "PROJECT_TYPE_NOT_ELIGIBLE")
    cost = int(estimate.meta["cost"])
    if cost <= 0:
        return GrantCheck(False, "PROJECT_COST_INVALID")
    match_required = math.ceil(cost * int(program.meta["match_percent"]) / 100)
    requested = min(cost - match_required, int(program.meta["max_award"]))
    # When the largest award is the limit, the applicant pays more than the required match.
    own_funds = cost - requested
    if own_funds > int(facts.meta.get("match_funds_available", 0)):
        return GrantCheck(
            False,
            "MATCH_NOT_AVAILABLE",
            cost=cost,
            match_required=match_required,
            requested=requested,
            own_funds=own_funds,
        )
    return GrantCheck(
        True,
        None,
        cost=cost,
        match_required=match_required,
        requested=requested,
        own_funds=own_funds,
        word_limit=int(program.meta["word_limit"]),
    )


def grant_sentence(program: Document, estimate: Document, check: GrantCheck) -> str:
    return (
        f"Computed by rule {GRANT_RULES_VERSION} for programme {program.doc_id} version "
        f"{program.version} and project {estimate.doc_id}: project cost {check.cost} credits, "
        f"requested amount {check.requested} credits, the association pays the remaining "
        f"{check.own_funds} credits from its own funds. "
        f"The need statement may be at most {check.word_limit} words."
    )


# -- email analysis -----------------------------------------------------------------------
ROUTING_RULES_VERSION = "routing/1"


# Words every routing rule contains. They say nothing about which rule fits.
RULE_FILLER = frozenset({"category", "emails", "queue", "inbox", "such", "about"})
MIN_SHARED_WORDS = 2


def shared_rule_words(text: str, rule: str) -> set[str]:
    """Word stems that ``text`` shares with a category rule, with filler words left out."""

    def stems(value: str) -> set[str]:
        return {stem(word) for word in tokenize(value) if word not in RULE_FILLER}

    return stems(text) & stems(rule)


def routes(rules: Document) -> dict[str, str]:
    """Category to inbox queue, as stated by the routing rules document."""
    table = rules.meta.get("routes") or {}
    return {str(k): str(v) for k, v in table.items()}
