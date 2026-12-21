"""Proposal writer: turns an evidence packet into a typed draft, or fails closed.

The writer sees the request and the packet and nothing else. Its reply must
parse as ``ProposalDraft``. A reply that does not parse is retried a bounded
number of times; after that the run fails and no proposal exists.

``select_policy`` is an optional step before the writer, used with small models
that propose whether or not a policy fits. The model must choose one policy, or
none, and name the equipment term from that policy's own list. Code then checks
the term against the policy text. Every doubtful answer becomes "none", so the
step can cost a proposal and cannot create one.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ValidationError

from ..domain import DocRef, EvidencePacket, ProposalDraft, RepairRequest
from ..errors import MalformedOutput
from ..harness import Limits, load_prompt
from ..models.base import ModelAdapter


def _extract_json(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text[4:] if text.lower().startswith("json") else text
    start, end = text.find("{"), text.rfind("}")
    return text[start : end + 1] if start != -1 and end > start else text


def structured_draft[T: BaseModel](
    model: ModelAdapter,
    *,
    role: str,
    prompt: str,
    payload: dict[str, Any],
    contract: type[T],
    limits: Limits,
    max_tokens: int = 700,
) -> tuple[T, int]:
    """Ask for one JSON object that parses as ``contract``. Returns it and the attempts used.

    A reply that does not parse is retried up to ``limits.max_output_retries`` times.
    After that the call raises ``MalformedOutput`` and the run fails with no proposal.
    """
    messages: list[dict[str, str]] = [{"role": "user", "content": json.dumps(payload)}]
    schema = contract.model_json_schema()
    last_error = "UNKNOWN"
    for attempt in range(1, limits.max_output_retries + 2):
        turn = model.chat(
            role=role,
            system=load_prompt(prompt),
            messages=messages,
            json_schema=schema,
            max_tokens=max_tokens,
        )
        try:
            return contract.model_validate(json.loads(_extract_json(turn.text))), attempt
        except json.JSONDecodeError:
            last_error = "NOT_JSON"
        except ValidationError:
            last_error = "SCHEMA_MISMATCH"
        messages = [
            messages[0],
            {"role": "assistant", "content": turn.text[:2000]},
            {
                "role": "user",
                "content": f"That reply was rejected ({last_error}). "
                "Reply again with one JSON object that matches the contract exactly.",
            },
        ]
    raise MalformedOutput(code=f"MALFORMED_OUTPUT_{last_error}")


def evidence_payload(packet: EvidencePacket) -> list[dict[str, Any]]:
    return [
        {
            "chunk_id": i.chunk_id,
            "doc_id": i.doc_id,
            "version": i.version,
            "title": i.title,
            "text": i.text,
        }
        for i in packet.items
    ]


def write_proposal(
    model: ModelAdapter,
    request: RepairRequest,
    packet: EvidencePacket,
    limits: Limits,
    prompt: str = "proposal_v1",
) -> tuple[ProposalDraft, int]:
    """Return the draft and how many attempts it took."""
    return structured_draft(
        model,
        role="proposal",
        prompt=prompt,
        payload={
            "request": {"summary": request.summary, "site": request.site},
            "evidence": evidence_payload(packet),
        },
        contract=ProposalDraft,
        limits=limits,
    )


# -- optional coverage decision before the writer ------------------------------------------
# Policies in this corpus have numbered sections. These patterns read two of them.
_SECTION_END = r"(?=\s+\d+\.\s+[A-Z]|\Z)"
_APPLIES_SECTION = re.compile(r"(?<!not )Applies to\.\s+(.*?)" + _SECTION_END, re.S)
_EXCLUDES_SECTION = re.compile(r"Does not apply to\.\s+(.*?)" + _SECTION_END, re.S)
MIN_TERM_CHARS = 4

COVERAGE_CHOSEN = "COVERAGE_CHOSEN"
COVERAGE_NONE = "COVERAGE_NONE"
COVERAGE_NO_OPTIONS = "COVERAGE_NO_OPTIONS"
COVERAGE_TERM_NOT_IN_POLICY = "COVERAGE_TERM_NOT_IN_POLICY"
COVERAGE_TERM_EXCLUDED = "COVERAGE_TERM_EXCLUDED"


@dataclass(frozen=True)
class PolicyOption:
    ref: DocRef
    title: str
    applies_to: str  # the sentence that lists the equipment
    typical_faults: str
    does_not_apply_to: str


@dataclass(frozen=True)
class CoverageDecision:
    choice: DocRef | None
    code: str
    options: list[DocRef]
    attempts: int


def coverage_options(packet: EvidencePacket) -> list[PolicyOption]:
    """One option per policy version whose "Applies to" section is in the packet."""
    options: dict[tuple[str, int], PolicyOption] = {}
    excludes: dict[tuple[str, int], str] = {}
    for item in packet.items:
        key = (item.doc_id, item.version)
        found = _EXCLUDES_SECTION.search(item.text)
        if found and key not in excludes:
            excludes[key] = found.group(1).strip()
        found = _APPLIES_SECTION.search(item.text)
        if found and key not in options:
            equipment, _, rest = found.group(1).strip().partition(". ")
            options[key] = PolicyOption(
                ref=DocRef(doc_id=item.doc_id, version=item.version),
                title=item.title,
                applies_to=equipment.rstrip(".") + ".",
                typical_faults=rest.strip(),
                does_not_apply_to="",
            )
    return [
        PolicyOption(o.ref, o.title, o.applies_to, o.typical_faults, excludes.get(key, ""))
        for key, o in options.items()
    ]


def _selection_schema(count: int) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "equipment": {"type": "string"},
            "choice": {"enum": ["none", *[str(n) for n in range(1, count + 1)]]},
            "matching_term": {"type": ["string", "null"]},
        },
        "required": ["equipment", "choice", "matching_term"],
        "additionalProperties": False,
    }


def _contains(text: str, term: str) -> bool:
    return term.strip().lower().removeprefix("the ") in text.lower()


def select_policy(
    model: ModelAdapter,
    request: RepairRequest,
    packet: EvidencePacket,
    limits: Limits,
    prompt: str = "select_v1",
) -> CoverageDecision:
    """Ask which policy covers the request. Returns a choice only when code can confirm the term."""
    options = coverage_options(packet)
    refs = [o.ref for o in options]
    if not options:
        return CoverageDecision(None, COVERAGE_NO_OPTIONS, refs, 0)
    payload = json.dumps(
        {
            "request": {"summary": request.summary, "site": request.site},
            "options": [
                {
                    "option": str(number),
                    "policy": f"{o.ref.doc_id} version {o.ref.version}",
                    "title": o.title,
                    "applies_to": o.applies_to,
                    "typical_faults": o.typical_faults,
                    "does_not_apply_to": o.does_not_apply_to,
                }
                for number, o in enumerate(options, start=1)
            ],
        }
    )
    messages: list[dict[str, str]] = [{"role": "user", "content": payload}]
    last_error = "UNKNOWN"
    for attempt in range(1, limits.max_output_retries + 2):
        turn = model.chat(
            role="select",
            system=load_prompt(prompt),
            messages=messages,
            json_schema=_selection_schema(len(options)),
            max_tokens=120,
        )
        try:
            reply = json.loads(_extract_json(turn.text))
            choice = str(reply["choice"])
            term = reply.get("matching_term")
            if choice != "none" and not (choice.isdigit() and 1 <= int(choice) <= len(options)):
                raise KeyError("choice")
        except json.JSONDecodeError:
            last_error = "NOT_JSON"
        except (KeyError, TypeError, AttributeError):
            last_error = "SCHEMA_MISMATCH"
        else:
            if choice == "none":
                return CoverageDecision(None, COVERAGE_NONE, refs, attempt)
            option = options[int(choice) - 1]
            if not isinstance(term, str) or len(term.strip()) < MIN_TERM_CHARS:
                return CoverageDecision(None, COVERAGE_TERM_NOT_IN_POLICY, refs, attempt)
            if not _contains(option.applies_to, term):
                return CoverageDecision(None, COVERAGE_TERM_NOT_IN_POLICY, refs, attempt)
            if option.does_not_apply_to and _contains(option.does_not_apply_to, term):
                return CoverageDecision(None, COVERAGE_TERM_EXCLUDED, refs, attempt)
            return CoverageDecision(option.ref, COVERAGE_CHOSEN, refs, attempt)
        messages = [
            messages[0],
            {"role": "assistant", "content": turn.text[:1000]},
            {
                "role": "user",
                "content": f"That reply was rejected ({last_error}). "
                "Reply again with one JSON object that matches the contract exactly.",
            },
        ]
    raise MalformedOutput(code=f"MALFORMED_OUTPUT_{last_error}")
