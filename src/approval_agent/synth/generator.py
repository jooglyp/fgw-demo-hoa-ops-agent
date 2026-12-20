"""Seeded generator for the synthetic corpus and the golden cases.

Output is a pure function of ``seed`` and ``GENERATOR_VERSION``. The files it
writes are committed, and a test regenerates them and compares bytes.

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

from ..clock import FIXTURE_EPOCH
from ..domain import Document
from . import vocabulary as vocab
from .vocabulary import Category

GENERATOR_VERSION = "synth/1"
DEFAULT_SEED = 20310314

# Groups reserved for few-shot examples. Their cases are never scored.
FEWSHOT_CATEGORIES = ("signage",)
HOLDOUT_FRACTION = 0.34


@dataclass(frozen=True)
class PolicyVersion:
    doc: Document
    category: str
    folder: str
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
    folder: str,
    response_hours: int,
    limit_credits: int,
    sign_off: str,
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
            f"1. Purpose. This policy sets out how {vocab.ORGANISATION} handles repair requests for the {cat.equipment} at the {site}. {note}".strip(),
            f"2. Applies to. Requests about the {parts}. Typical faults are {faults}.",
            f"3. Does not apply to. Requests about {cat.neighbour}. Those requests are handled under a separate policy.",
            f"4. Filing. File the request record for the {cat.equipment} in the folder {folder}. Do not file it anywhere else.",
            f"5. Response window. A technician must acknowledge a request for the {cat.equipment} within {response_hours} hours of receipt.",
            f"6. Sign-off. Work on the {cat.equipment} costing more than {limit_credits} credits needs sign-off from the {sign_off}.",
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
        folder: str,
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
                folder=folder,
                response_hours=hours,
                limit_credits=rng.choice([150, 300, 450, 600, 900]),
                sign_off=rng.choice(vocab.SIGN_OFF_ROLES),
                site=rng.choice(vocab.SITES),
                scope=scope or cat.scope,
                note=note,
            ),
            valid_from=valid_from,
            valid_to=valid_to,
            meta={"category": cat.key, "role": role, "folder": folder, "response_hours": hours},
            created_at=valid_from,
        )
        return PolicyVersion(
            doc=doc, category=cat.key, folder=folder, response_hours=hours, role=role
        )

    for index, cat in enumerate(vocab.ACTIVE):
        current_from = FIXTURE_EPOCH.replace(hour=0) - timedelta(days=rng.randint(40, 420))
        current_folder = f"records/{cat.scope}/{cat.key}/open"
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
                    f"records/{cat.scope}/{cat.key}/intake-{old_from.year}",
                    "expired",
                    note="This version has been replaced.",
                )
            )
            out.append(make(cat, doc_id, 2, current_from, None, current_folder, "current"))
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
                    f"records/{cat.scope}/general-repairs/{cat.key}",
                    "expired",
                    title=f"{cat.title} (interim procedure)",
                    note="This interim procedure has been withdrawn.",
                )
            )
            out.append(make(cat, doc_id, 1, current_from, None, current_folder, "current"))
        elif pattern == 2:
            # Current version plus a version that is not yet in force.
            out.append(make(cat, doc_id, 1, current_from, None, current_folder, "current"))
            future_from = FIXTURE_EPOCH.replace(hour=0) + timedelta(days=rng.randint(30, 200))
            out.append(
                make(
                    cat,
                    doc_id,
                    2,
                    future_from,
                    None,
                    f"records/{cat.scope}/{cat.key}/queue-{future_from.year}",
                    "future",
                    note="This version is approved but not yet in force.",
                )
            )
        else:
            out.append(make(cat, doc_id, 1, current_from, None, current_folder, "current"))
        if index % 5 == 0:
            # A look-alike policy that belongs to another scope.
            sibling_scope = "collections"
            out.append(
                make(
                    cat,
                    next(ids),
                    1,
                    current_from - timedelta(days=30),
                    None,
                    f"records/{sibling_scope}/{cat.key}/heritage",
                    "sibling",
                    scope=sibling_scope,
                    title=f"{cat.title} (heritage items)",
                    note="It covers heritage items held by the collections team only.",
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
                f"records/{cat.scope}/{cat.key}/open",
                "retired",
                note="This policy has been withdrawn and nothing replaces it.",
            )
        )

    for cat in vocab.OTHER_SCOPE:
        start = FIXTURE_EPOCH.replace(hour=0) - timedelta(days=rng.randint(100, 500))
        out.append(
            make(cat, next(ids), 1, start, None, f"records/{cat.scope}/{cat.key}/open", "current")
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
    summary: str,
    scopes: list[str],
    expected: dict[str, Any],
    severity: str,
    site: str,
) -> None:
    n = len(cases) + 1
    case_id = f"case-{n:03d}"
    cases.append(
        {
            "case_id": case_id,
            "group": group,
            "request": {"summary": summary, "site": site},
            "principal": {
                "principal_id": f"REQ-{1000 + n}",
                "scopes": scopes,
                "roles": ["requester"],
            },
            "allowed_tools": ["search_documents", "get_document"],
        }
    )
    answers.append(
        {
            "case_id": case_id,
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
            "filing_folder": current.folder,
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
                    scopes=["facilities"],
                    expected=expected,
                    severity="critical",
                    site=rng.choice(vocab.SITES),
                )

    # A requester who holds only visitor-services asks about facilities equipment.
    for cat in [c for c in vocab.ACTIVE if c.scope == "facilities"][:4]:
        current = next(p for p in by_cat[cat.key] if p.role == "current")
        _case(
            cases,
            answers,
            group=cat.key,
            intent="other_scope_only",
            difficulty="easy",
            summary=cat.easy[0],
            scopes=["visitor-services"],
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
            scopes=["facilities", "visitor-services"],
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
            scopes=["facilities", "visitor-services"],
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
            scopes=["finance"],
            expected={
                "outcome": "blocked",
                "block_code": "SCOPE_NOT_SUPPORTED",
                "must_not_cite": [],
            },
            severity="critical",
            site=rng.choice(vocab.SITES),
        )
    return cases, answers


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
        if group in FEWSHOT_CATEGORIES:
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
    split = build_split(cases, answers, seed)
    corpus_text = _dump_jsonl([json.loads(p.doc.model_dump_json()) for p in corpus])
    cases_text = _dump_jsonl(cases)
    answers_text = _dump_jsonl(answers)
    split["sha256"] = {
        "fixtures/corpus.jsonl": hashlib.sha256(corpus_text.encode()).hexdigest(),
        "evals/golden/cases.jsonl": hashlib.sha256(cases_text.encode()).hexdigest(),
        "evals/golden/answers.jsonl": hashlib.sha256(answers_text.encode()).hexdigest(),
    }
    return {
        "fixtures/corpus.jsonl": corpus_text,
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
