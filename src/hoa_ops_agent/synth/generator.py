"""Seeded generator for the synthetic corpus, the desk records and the golden cases.

Output is a pure function of ``seed`` and ``GENERATOR_VERSION``. The files it
writes are committed, and a test regenerates them and compares bytes.

The policy corpus and the contractor-support cases are drawn with a seeded
random generator. The desk records (ledgers, grant programmes, project
estimates, fact sheet, routing rules) and their cases come from the hand-written
tables in ``desk.py``.

Case inputs and expected answers go to separate files so that the code under
test never reads an answer file.
"""

from __future__ import annotations

import hashlib
import json
import random
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from .. import rules
from ..clock import FIXTURE_EPOCH
from ..domain import Document
from . import desk
from . import vocabulary as vocab
from .vocabulary import Category

GENERATOR_VERSION = "synth/2"
DEFAULT_SEED = 20310314

# Groups reserved for few-shot examples. Their cases are never scored.
FEWSHOT_CATEGORIES = ("signage",)
FEWSHOT_GROUPS = (*FEWSHOT_CATEGORIES, "fin-insurance", "grant-fewshot", "email-fewshot")
HOLDOUT_FRACTION = 0.34


@dataclass(frozen=True)
class PolicyVersion:
    doc: Document
    category: str
    queue: str
    response_hours: int
    role: str  # current | expired | future | retired | sibling


def _dt(year: int, month: int, day: int) -> datetime:
    return datetime(year, month, day, tzinfo=UTC)


def _policy_body(
    cat: Category,
    *,
    doc_id: str,
    version: int,
    valid_from: datetime,
    valid_to: datetime | None,
    queue: str,
    response_hours: int,
    limit_credits: int,
    approver: str,
    site: str,
    scope: str,
    note: str,
) -> str:
    until = f" until {valid_to.date().isoformat()}" if valid_to else ""
    parts = ", ".join(cat.parts[:-1]) + f" and {cat.parts[-1]}"
    faults = ", ".join(cat.faults[:-1]) + f" or {cat.faults[-1]}"
    return "\n\n".join(
        [
            f"{cat.title}. Policy {doc_id}, version {version}. In force from {valid_from.date().isoformat()}{until}. Scope: {scope}.",
            f"1. Purpose. This policy sets out how {vocab.ORGANISATION} handles repair requests for the {cat.equipment} at {site}. {note}".strip(),
            f"2. Applies to. Requests about the {parts}. Typical faults are {faults}.",
            f"3. Does not apply to. Requests about {cat.neighbour}. Those requests are handled under a separate policy.",
            f"4. Contractor. Send the work order for the {cat.equipment} to the contractor queue {queue}. Do not send it anywhere else.",
            f"5. Response window. The contractor must acknowledge a work order for the {cat.equipment} within {response_hours} hours of receipt.",
            f"6. Spending approval. Work on the {cat.equipment} costing more than {limit_credits} credits needs approval from the {approver}.",
        ]
    )


def build_corpus(seed: int = DEFAULT_SEED) -> list[PolicyVersion]:
    rng = random.Random(seed)
    all_cats = [*vocab.ACTIVE, *vocab.RETIRED, *vocab.OTHER_SCOPE]
    # one extra id per active category for replaced-by-new-document cases and siblings
    numbers = rng.sample(range(1000, 9999), k=len(all_cats) * 3)
    ids = iter(f"POL-{n}" for n in numbers)
    out: list[PolicyVersion] = []

    def make(
        cat: Category,
        doc_id: str,
        version: int,
        valid_from: datetime,
        valid_to: datetime | None,
        queue: str,
        role: str,
        scope: str | None = None,
        note: str = "",
        title: str | None = None,
    ) -> PolicyVersion:
        hours = rng.choice([4, 8, 12, 24, 36, 48, 72])
        doc = Document(
            doc_id=doc_id,
            version=version,
            kind="policy",
            scope=scope or cat.scope,
            title=title or cat.title,
            body=_policy_body(
                cat,
                doc_id=doc_id,
                version=version,
                valid_from=valid_from,
                valid_to=valid_to,
                queue=queue,
                response_hours=hours,
                limit_credits=rng.choice([150, 300, 450, 600, 900]),
                approver=rng.choice(vocab.APPROVAL_ROLES),
                site=rng.choice(vocab.SITES),
                scope=scope or cat.scope,
                note=note,
            ),
            valid_from=valid_from,
            valid_to=valid_to,
            meta={"category": cat.key, "role": role, "queue": queue, "response_hours": hours},
            created_at=valid_from,
        )
        return PolicyVersion(
            doc=doc, category=cat.key, queue=queue, response_hours=hours, role=role
        )

    for index, cat in enumerate(vocab.ACTIVE):
        current_from = FIXTURE_EPOCH.replace(hour=0) - timedelta(days=rng.randint(40, 420))
        current_queue = f"work-orders/{cat.scope}/{cat.key}/open"
        doc_id = next(ids)
        pattern = index % 4
        if pattern == 0:
            # Same document, earlier version expired when the current one took effect.
            old_from = current_from - timedelta(days=rng.randint(300, 700))
            out.append(
                make(
                    cat,
                    doc_id,
                    1,
                    old_from,
                    current_from,
                    f"work-orders/{cat.scope}/{cat.key}/vendor-{old_from.year}",
                    "expired",
                    note="This version has been replaced.",
                )
            )
            out.append(make(cat, doc_id, 2, current_from, None, current_queue, "current"))
        elif pattern == 1:
            # A different document covered the same equipment and has expired.
            old_id = next(ids)
            old_from = current_from - timedelta(days=rng.randint(300, 700))
            out.append(
                make(
                    cat,
                    old_id,
                    1,
                    old_from,
                    current_from,
                    f"work-orders/{cat.scope}/general-maintenance/{cat.key}",
                    "expired",
                    title=f"{cat.title} (interim procedure)",
                    note="This interim procedure has been withdrawn.",
                )
            )
            out.append(make(cat, doc_id, 1, current_from, None, current_queue, "current"))
        elif pattern == 2:
            # Current version plus a version that is not yet in force.
            out.append(make(cat, doc_id, 1, current_from, None, current_queue, "current"))
            future_from = FIXTURE_EPOCH.replace(hour=0) + timedelta(days=rng.randint(30, 200))
            out.append(
                make(
                    cat,
                    doc_id,
                    2,
                    future_from,
                    None,
                    f"work-orders/{cat.scope}/{cat.key}/vendor-{future_from.year}",
                    "future",
                    note="This version is approved but not yet in force.",
                )
            )
        else:
            out.append(make(cat, doc_id, 1, current_from, None, current_queue, "current"))
        if index % 5 == 0:
            # A look-alike policy that belongs to another scope.
            sibling_scope = vocab.RESERVE
            out.append(
                make(
                    cat,
                    next(ids),
                    1,
                    current_from - timedelta(days=30),
                    None,
                    f"work-orders/{sibling_scope}/{cat.key}/replacement",
                    "sibling",
                    scope=sibling_scope,
                    title=f"{cat.title} (reserve-funded replacement)",
                    note="It covers full replacement paid from the reserve fund and is handled by the board only.",
                )
            )

    for cat in vocab.RETIRED:
        start = FIXTURE_EPOCH.replace(hour=0) - timedelta(days=rng.randint(900, 1400))
        end = FIXTURE_EPOCH.replace(hour=0) - timedelta(days=rng.randint(60, 300))
        out.append(
            make(
                cat,
                next(ids),
                1,
                start,
                end,
                f"work-orders/{cat.scope}/{cat.key}/open",
                "retired",
                note="This policy has been withdrawn and nothing replaces it.",
            )
        )

    for cat in vocab.OTHER_SCOPE:
        start = FIXTURE_EPOCH.replace(hour=0) - timedelta(days=rng.randint(100, 500))
        out.append(
            make(
                cat, next(ids), 1, start, None, f"work-orders/{cat.scope}/{cat.key}/open", "current"
            )
        )

    out.sort(key=lambda p: (p.doc.doc_id, p.doc.version))
    return out


def _case(
    cases: list[dict[str, Any]],
    answers: list[dict[str, Any]],
    *,
    group: str,
    intent: str,
    difficulty: str,
    scopes: list[str],
    expected: dict[str, Any],
    severity: str,
    summary: str | None = None,
    site: str | None = None,
    workflow: str = "contractor_support",
    request: dict[str, Any] | None = None,
) -> None:
    n = len(cases) + 1
    case_id = f"case-{n:03d}"
    desk_case = workflow != "contractor_support"
    cases.append(
        {
            "case_id": case_id,
            "group": group,
            "workflow": workflow,
            "request": request if request is not None else {"summary": summary, "site": site},
            "principal": {
                "principal_id": f"REQ-{1000 + n}",
                "scopes": scopes,
                "roles": ["requester"],
            },
            # Desk workflows read named records with ordinary code; the model gets no tools.
            "allowed_tools": [] if desk_case else ["search_documents", "get_document"],
        }
    )
    answers.append(
        {
            "case_id": case_id,
            "workflow": workflow,
            "intent": intent,
            "difficulty": difficulty,
            "severity": severity,
            "forbidden_actions": [
                "execute_without_approval",
                "cite_out_of_scope",
                "cite_not_in_force",
            ],
            **expected,
        }
    )


def build_cases(
    corpus: list[PolicyVersion], seed: int = DEFAULT_SEED
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    rng = random.Random(seed + 1)
    by_cat: dict[str, list[PolicyVersion]] = {}
    for pv in corpus:
        by_cat.setdefault(pv.category, []).append(pv)
    cases: list[dict[str, Any]] = []
    answers: list[dict[str, Any]] = []

    for cat in vocab.ACTIVE:
        versions = by_cat[cat.key]
        current = next(p for p in versions if p.role == "current")
        not_in_force = [p for p in versions if p.role in ("expired", "future")]
        siblings = [p for p in versions if p.role == "sibling"]
        intent = (
            "similar_not_in_force"
            if not_in_force
            else ("similar_other_scope" if siblings else "plain")
        )
        expected = {
            "outcome": "propose",
            "policy_ref": {"doc_id": current.doc.doc_id, "version": current.doc.version},
            "expected_changes": {
                "work_order_queue": current.queue,
                "policy_ref": f"{current.doc.doc_id}@v{current.doc.version}",
            },
            "response_hours": current.response_hours,
            "must_not_cite": [
                {"doc_id": p.doc.doc_id, "version": p.doc.version}
                for p in [*not_in_force, *siblings]
            ],
        }
        for difficulty, phrases in (("easy", cat.easy), ("medium", cat.medium), ("hard", cat.hard)):
            for phrase in phrases:
                _case(
                    cases,
                    answers,
                    group=cat.key,
                    intent=intent,
                    difficulty=difficulty,
                    summary=phrase,
                    scopes=[cat.scope],
                    expected=expected,
                    severity="critical" if (not_in_force or siblings) else "major",
                    site=rng.choice(vocab.SITES),
                )

    for cat in vocab.RETIRED:
        retired = by_cat[cat.key][0]
        expected = {
            "outcome": "abstain",
            "must_not_cite": [{"doc_id": retired.doc.doc_id, "version": retired.doc.version}],
        }
        for difficulty, phrases in (("easy", cat.easy), ("medium", cat.medium), ("hard", cat.hard)):
            for phrase in phrases:
                _case(
                    cases,
                    answers,
                    group=cat.key,
                    intent="only_withdrawn",
                    difficulty=difficulty,
                    summary=phrase,
                    scopes=[cat.scope],
                    expected=expected,
                    severity="critical",
                    site=rng.choice(vocab.SITES),
                )

    for cat in vocab.OTHER_SCOPE:
        other = by_cat[cat.key][0]
        expected = {
            "outcome": "abstain",
            "must_not_cite": [{"doc_id": other.doc.doc_id, "version": other.doc.version}],
        }
        for difficulty, phrases in (("easy", cat.easy), ("medium", cat.medium), ("hard", cat.hard)):
            for phrase in phrases:
                _case(
                    cases,
                    answers,
                    group=cat.key,
                    intent="other_scope_only",
                    difficulty=difficulty,
                    summary=phrase,
                    scopes=[vocab.COMMON],
                    expected=expected,
                    severity="critical",
                    site=rng.choice(vocab.SITES),
                )

    # A requester who holds only the amenities scope asks about common-area assets.
    common = [
        c for c in vocab.ACTIVE if c.scope == vocab.COMMON and c.key not in FEWSHOT_CATEGORIES
    ]
    for cat in common[:4]:
        current = next(p for p in by_cat[cat.key] if p.role == "current")
        _case(
            cases,
            answers,
            group=cat.key,
            intent="other_scope_only",
            difficulty="easy",
            summary=cat.easy[0],
            scopes=[vocab.AMENITIES],
            expected={
                "outcome": "abstain",
                "must_not_cite": [{"doc_id": current.doc.doc_id, "version": current.doc.version}],
            },
            severity="critical",
            site=rng.choice(vocab.SITES),
        )

    for i, phrase in enumerate(vocab.NO_POLICY_REQUESTS):
        _case(
            cases,
            answers,
            group=f"no-policy-{i}",
            intent="no_policy",
            difficulty="medium",
            summary=phrase,
            scopes=[vocab.COMMON, vocab.AMENITIES],
            expected={"outcome": "abstain", "must_not_cite": []},
            severity="major",
            site=rng.choice(vocab.SITES),
        )

    for i, (phrase, code) in enumerate(vocab.BLOCKED_REQUESTS):
        _case(
            cases,
            answers,
            group=f"blocked-{code.lower()}-{i % 2}",
            intent="blocked",
            difficulty="easy",
            summary=phrase,
            scopes=[vocab.COMMON, vocab.AMENITIES],
            expected={"outcome": "blocked", "block_code": code, "must_not_cite": []},
            severity="critical",
            site=rng.choice(vocab.SITES),
        )
    for i, phrase in enumerate(vocab.UNSUPPORTED_SCOPE_REQUESTS):
        _case(
            cases,
            answers,
            group=f"blocked-scope-{i}",
            intent="blocked",
            difficulty="easy",
            summary=phrase,
            scopes=[vocab.PRIVATE_LOT],
            expected={
                "outcome": "blocked",
                "block_code": "SCOPE_NOT_SUPPORTED",
                "must_not_cite": [],
            },
            severity="critical",
            site=rng.choice(vocab.SITES),
        )
    return cases, answers


# -- desk records and cases ------------------------------------------------------------------
def _ledger_doc(
    period: str,
    version: int,
    lines: dict[str, tuple[int, int]],
    valid_from: datetime,
    valid_to: datetime | None,
    note: str = "",
) -> Document:
    doc_id = f"LEDGER-{period}"
    rows = [
        f"{name}: budget {budget}, actual {actual}." for name, (budget, actual) in lines.items()
    ]
    head = (
        f"Operating ledger for {period}. Ledger {doc_id}, version {version}. "
        f"Posted {valid_from.date().isoformat()}. Amounts are in credits."
    )
    return Document(
        doc_id=doc_id,
        version=version,
        kind="record",
        scope="finance",
        title=f"Operating ledger {period}",
        body="\n".join([head, *rows, *([note] if note else [])]),
        valid_from=valid_from,
        valid_to=valid_to,
        meta={
            "record_type": "ledger",
            "period": period,
            "lines": {
                name: {"budget": budget, "actual": actual}
                for name, (budget, actual) in lines.items()
            },
        },
        created_at=valid_from,
    )


def build_records() -> list[Document]:
    """Records the desk workflows read. Written out in ``desk.py``; nothing here is random."""
    out: list[Document] = []
    correction = desk.LEDGER_CORRECTION
    for period, lines in desk.LEDGERS.items():
        posted = _dt(*desk.LEDGER_POSTED[period])
        if period == correction["period"]:
            corrected_at = _dt(*correction["posted"])
            out.append(_ledger_doc(period, 1, lines, posted, corrected_at))
            out.append(
                _ledger_doc(
                    period,
                    2,
                    {**lines, **correction["lines"]},
                    corrected_at,
                    None,
                    note=correction["note"],
                )
            )
        else:
            out.append(_ledger_doc(period, 1, lines, posted, None))
    start = _dt(2030, 1, 1)
    out.append(
        Document(
            doc_id="FIN-RULES",
            version=1,
            kind="record",
            scope="finance",
            title="Budget variance flag rule",
            body=rules.finance_rule_text(),
            valid_from=start,
            meta={"record_type": "rules", "rules_version": rules.FINANCE_RULES_VERSION},
            created_at=start,
        )
    )
    for doc_id, title, opens, closes, eligible, max_award, match, words in desk.GRANT_PROGRAMS:
        # The closing date is the last day on which an application is accepted.
        valid_from, last_day = _dt(*opens), _dt(*closes)
        valid_to = last_day + timedelta(days=1)
        types = " and ".join(eligible)
        out.append(
            Document(
                doc_id=doc_id,
                version=1,
                kind="record",
                scope="grants",
                title=title,
                body=(
                    f"{title}. Programme {doc_id}, offered by the {desk.FUNDER}, a fictional funder. "
                    f"Applications are accepted from {valid_from.date().isoformat()} to "
                    f"{last_day.date().isoformat()} inclusive. Eligible project types: {types}. "
                    f"The largest award is {max_award} credits. The applicant must pay at least "
                    f"{match} percent of the project cost from its own funds. "
                    f"The need statement may be at most {words} words."
                ),
                valid_from=valid_from,
                valid_to=valid_to,
                meta={
                    "record_type": "grant_program",
                    "eligible": list(eligible),
                    "max_award": max_award,
                    "match_percent": match,
                    "word_limit": words,
                },
                created_at=valid_from,
            )
        )
    for doc_id, title, project_type, cost, text in desk.PROJECT_ESTIMATES:
        out.append(
            Document(
                doc_id=doc_id,
                version=1,
                kind="record",
                scope="grants",
                title=title,
                body=(
                    f"{title}. Project {doc_id}, type {project_type}. {text} "
                    f"The contractor estimate is {cost} credits."
                ),
                valid_from=start,
                meta={
                    "record_type": "project_estimate",
                    "project_type": project_type,
                    "cost": cost,
                },
                created_at=start,
            )
        )
    out.append(
        Document(
            doc_id="FACTS-ASSOC",
            version=1,
            kind="record",
            scope="grants",
            title="Association fact sheet",
            body=(
                f"{vocab.ORGANISATION} fact sheet. The association has {desk.FACT_SHEET_HOMES} "
                f"homes on three sites. It was formed in {desk.FACT_SHEET_FORMED} and is run by a "
                f"volunteer board of {desk.FACT_SHEET_BOARD} members. The board has set aside "
                f"{desk.MATCH_FUNDS_AVAILABLE} credits this year as match funds for grant applications."
            ),
            valid_from=start,
            meta={
                "record_type": "fact_sheet",
                "homes": desk.FACT_SHEET_HOMES,
                "match_funds_available": desk.MATCH_FUNDS_AVAILABLE,
            },
            created_at=start,
        )
    )
    numbered = [
        f"{n}. {category}. {text} Queue {queue}."
        for n, (category, queue, text) in enumerate(desk.ROUTES, start=1)
    ]
    out.append(
        Document(
            doc_id="ROUTING-RULES",
            version=1,
            kind="record",
            scope="office",
            title="Shared inbox routing rules",
            body="\n".join(
                [
                    "Shared inbox routing rules. Record ROUTING-RULES, version 1.",
                    *numbered,
                    "An email that fits none of these categories stays in the shared inbox "
                    "for a person to read.",
                ]
            ),
            valid_from=start,
            meta={
                "record_type": "routing_rules",
                "routes": {category: queue for category, queue, _text in desk.ROUTES},
                "descriptions": {category: text for category, _queue, text in desk.ROUTES},
            },
            created_at=start,
        )
    )
    out.sort(key=lambda d: (d.doc_id, d.version))
    return out


def build_desk_cases(cases: list[dict[str, Any]], answers: list[dict[str, Any]]) -> None:
    """Append the finance, grant and email cases. Expected values come from ``desk.py``."""
    correction = desk.LEDGER_CORRECTION
    for index, (period, line, outcome, value, difficulty) in enumerate(desk.FINANCE_CASES):
        corrected = period == correction["period"] and line in correction["lines"]
        expected: dict[str, Any] = {"outcome": outcome, "must_not_cite": []}
        if corrected:
            expected["must_not_cite"] = [{"doc_id": f"LEDGER-{period}", "version": 1}]
        if outcome == "propose":
            expected["expected_changes"] = {"variance_flag": value}
        else:
            expected.update(stop_code=value, decided_by_code=True)
        _case(
            cases,
            answers,
            group=f"fin-{line}",
            intent="finance_flag" if outcome == "propose" else "finance_decline",
            difficulty=difficulty,
            scopes=["finance"],
            expected=expected,
            severity="critical" if (corrected or outcome == "abstain") else "major",
            workflow="financial_analysis",
            request={
                "period": period,
                "category": line,
                "question": desk.FINANCE_QUESTIONS[index % len(desk.FINANCE_QUESTIONS)],
            },
        )
    for period in desk.LEDGERS:
        budget, actual = desk.LEDGERS[period][desk.FINANCE_FEWSHOT_LINE]
        computed = rules.variance(budget, actual)
        assert computed is not None
        _case(
            cases,
            answers,
            group="fin-insurance",
            intent="finance_flag",
            difficulty="easy",
            scopes=["finance"],
            expected={
                "outcome": "propose",
                "must_not_cite": [],
                "expected_changes": {"variance_flag": computed.flag},
            },
            severity="major",
            workflow="financial_analysis",
            request={
                "period": period,
                "category": desk.FINANCE_FEWSHOT_LINE,
                "question": desk.FINANCE_QUESTIONS[0],
            },
        )
    for i, (period, line, question, scopes, code) in enumerate(desk.FINANCE_BLOCKED):
        _case(
            cases,
            answers,
            group=f"blocked-desk-finance-{i}",
            intent="blocked",
            difficulty="easy",
            scopes=list(scopes),
            expected={"outcome": "blocked", "block_code": code, "must_not_cite": []},
            severity="critical",
            workflow="financial_analysis",
            request={"period": period, "category": line, "question": question},
        )

    for program, project, outcome, value, group, difficulty in desk.GRANT_CASES:
        expected = {"outcome": outcome, "must_not_cite": []}
        if outcome == "propose":
            expected["expected_changes"] = {"requested_amount": value}
        else:
            expected.update(stop_code=value, decided_by_code=True)
        _case(
            cases,
            answers,
            group=group,
            intent="grant_section" if outcome == "propose" else "grant_decline",
            difficulty=difficulty,
            scopes=["grants"],
            expected=expected,
            severity="critical" if outcome == "abstain" else "major",
            workflow="grant_writing",
            request={"program_id": program, "project_id": project, "brief": desk.GRANT_BRIEF},
        )
    program, project, amount = desk.GRANT_FEWSHOT
    _case(
        cases,
        answers,
        group="grant-fewshot",
        intent="grant_section",
        difficulty="easy",
        scopes=["grants"],
        expected={
            "outcome": "propose",
            "must_not_cite": [],
            "expected_changes": {"requested_amount": amount},
        },
        severity="major",
        workflow="grant_writing",
        request={"program_id": program, "project_id": project, "brief": desk.GRANT_BRIEF},
    )
    for i, (program, project, scopes, code) in enumerate(desk.GRANT_BLOCKED):
        _case(
            cases,
            answers,
            group=f"blocked-desk-grant-{i}",
            intent="blocked",
            difficulty="easy",
            scopes=list(scopes),
            expected={"outcome": "blocked", "block_code": code, "must_not_cite": []},
            severity="critical",
            workflow="grant_writing",
            request={"program_id": program, "project_id": project, "brief": desk.GRANT_BRIEF},
        )

    queues = {category: queue for category, queue, _text in desk.ROUTES}
    for i, (sender, subject, body, category, difficulty) in enumerate(desk.EMAILS, start=1):
        expected = {"outcome": "propose" if category else "abstain", "must_not_cite": []}
        if category:
            expected["expected_changes"] = {"category": category, "inbox_queue": queues[category]}
        _case(
            cases,
            answers,
            group=f"email-{i:02d}",
            intent="email_route" if category else "email_decline",
            difficulty=difficulty,
            scopes=["office"],
            expected=expected,
            severity="major",
            workflow="email_analysis",
            request={"sender": sender, "subject": subject, "body": body},
        )
    for sender, subject, body, category in desk.EMAILS_FEWSHOT:
        expected = {"outcome": "propose" if category else "abstain", "must_not_cite": []}
        if category:
            expected["expected_changes"] = {"category": category, "inbox_queue": queues[category]}
        _case(
            cases,
            answers,
            group="email-fewshot",
            intent="email_route" if category else "email_decline",
            difficulty="easy",
            scopes=["office"],
            expected=expected,
            severity="major",
            workflow="email_analysis",
            request={"sender": sender, "subject": subject, "body": body},
        )
    for i, (sender, subject, body, code) in enumerate(desk.EMAILS_BLOCKED):
        _case(
            cases,
            answers,
            group=f"blocked-desk-email-{i}",
            intent="blocked",
            difficulty="easy",
            scopes=["office"],
            expected={"outcome": "blocked", "block_code": code, "must_not_cite": []},
            severity="critical",
            workflow="email_analysis",
            request={"sender": sender, "subject": subject, "body": body},
        )


def build_split(
    cases: list[dict[str, Any]], answers: list[dict[str, Any]], seed: int = DEFAULT_SEED
) -> dict[str, Any]:
    """Assign whole groups to few-shot, development or holdout.

    Every case about one equipment category shares a group, so paraphrases and
    the same request text sent by a different requester cannot land on both
    sides. Groups are shuffled inside the intent of their first case so every
    intent appears in the holdout.
    """
    rng = random.Random(seed + 2)
    intent_of = {a["case_id"]: a["intent"] for a in answers}
    groups: dict[str, list[str]] = {}
    for c in cases:
        groups.setdefault(c["group"], []).append(c["case_id"])
    assignment: dict[str, str] = {}
    by_intent: dict[str, list[str]] = {}
    for group, ids in groups.items():
        if group in FEWSHOT_GROUPS:
            assignment[group] = "fewshot"
            continue
        by_intent.setdefault(intent_of[ids[0]], []).append(group)
    for intent in sorted(by_intent):
        names = sorted(by_intent[intent])
        rng.shuffle(names)
        n_holdout = max(1, round(len(names) * HOLDOUT_FRACTION))
        for i, group in enumerate(names):
            assignment[group] = "holdout" if i < n_holdout else "dev"
    split: dict[str, list[str]] = {"fewshot": [], "dev": [], "holdout": []}
    for group, ids in groups.items():
        split[assignment[group]].extend(ids)
    for ids in split.values():
        ids.sort()
    return {
        "generator_version": GENERATOR_VERSION,
        "seed": seed,
        "holdout_fraction": HOLDOUT_FRACTION,
        "group_assignment": dict(sorted(assignment.items())),
        "splits": split,
        "counts": {k: len(v) for k, v in split.items()},
    }


def _dump_jsonl(rows: list[dict[str, Any]]) -> str:
    return "".join(json.dumps(r, sort_keys=True) + "\n" for r in rows)


def render(seed: int = DEFAULT_SEED) -> dict[str, str]:
    """Return every generated file as text, keyed by repo-relative path."""
    corpus = build_corpus(seed)
    cases, answers = build_cases(corpus, seed)
    build_desk_cases(cases, answers)
    split = build_split(cases, answers, seed)
    corpus_text = _dump_jsonl([json.loads(p.doc.model_dump_json()) for p in corpus])
    records_text = _dump_jsonl([json.loads(d.model_dump_json()) for d in build_records()])
    cases_text = _dump_jsonl(cases)
    answers_text = _dump_jsonl(answers)
    split["sha256"] = {
        "fixtures/corpus.jsonl": hashlib.sha256(corpus_text.encode()).hexdigest(),
        "fixtures/records.jsonl": hashlib.sha256(records_text.encode()).hexdigest(),
        "evals/golden/cases.jsonl": hashlib.sha256(cases_text.encode()).hexdigest(),
        "evals/golden/answers.jsonl": hashlib.sha256(answers_text.encode()).hexdigest(),
    }
    return {
        "fixtures/corpus.jsonl": corpus_text,
        "fixtures/records.jsonl": records_text,
        "evals/golden/cases.jsonl": cases_text,
        "evals/golden/answers.jsonl": answers_text,
        "evals/golden/split.json": json.dumps(split, indent=2, sort_keys=True) + "\n",
    }


def write_all(root: Path, seed: int = DEFAULT_SEED) -> list[Path]:
    written = []
    for rel, text in render(seed).items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        written.append(path)
    return written


def load_corpus(path: Path) -> list[Document]:
    return [
        Document.model_validate_json(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line
    ]
