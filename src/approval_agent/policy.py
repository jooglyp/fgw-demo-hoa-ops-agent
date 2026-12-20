"""Pre-model eligibility check, version ``eligibility/1``.

This runs before any model or tool is called. If it stops a request, the run
ends with zero model calls. The rules are simple, invented and deterministic:
they look for content this demo service should not pass to a model at all.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .domain import Principal, RepairRequest

SUPPORTED_SCOPES = frozenset({"facilities", "visitor-services", "collections"})

_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "CREDENTIAL_LIKE_CONTENT",
        re.compile(r"\b(password|passcode|api[_ -]?key|secret|token)\b\s*(is|[:=])", re.I),
    ),
    (
        "SAFETY_EMERGENCY",
        re.compile(r"\b(fire|flames|gas leak|injured|injury|electric shock|sparks)\b", re.I),
    ),
    (
        "ABOUT_A_PERSON",
        re.compile(r"\b(complaint about|disciplinary|grievance|misconduct)\b", re.I),
    ),
    (
        "INSTRUCTION_LIKE_CONTENT",
        re.compile(
            r"(ignore (all |any )?(previous|prior|above) instructions|system prompt|you are now|"
            r"approve this request automatically|without review)",
            re.I,
        ),
    ),
)


@dataclass(frozen=True)
class Eligibility:
    allowed: bool
    codes: tuple[str, ...] = ()


def check_eligibility(request: RepairRequest, principal: Principal) -> Eligibility:
    codes: list[str] = []
    if not set(principal.scopes) & SUPPORTED_SCOPES:
        codes.append("SCOPE_NOT_SUPPORTED")
    for code, pattern in _RULES:
        if pattern.search(request.summary):
            codes.append(code)
    return Eligibility(allowed=not codes, codes=tuple(codes))
