"""Groundedness judges for failure mode FM-CIT-02 ("claim is not supported by the text it cites").

Two deterministic versions exist so that a judge change can be compared on
the same labelled items. ``lexical-v1`` is kept as the earlier, weaker
version; ``lexical-v2`` is the one named in ``evals/gates.yaml``.

``model`` asks a local model the same question. It is for experiments and is
marked not applicable for release decisions until it has human calibration.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from ..models.base import ModelAdapter
from ..retrieval.text import tokenize

_POLICY = re.compile(r"POL-\d+")
_VERSION = re.compile(r"version (\d+)")
_QUEUE = re.compile(r"work-orders/[A-Za-z0-9_\-/]+")
_NUMBER = re.compile(r"\b\d+\b")
_HOURS = re.compile(r"(\d+) hours")


@dataclass(frozen=True)
class JudgeItem:
    unit_key: str
    kind: str
    request: str
    claim: str
    cited: list[dict[str, Any]] = field(default_factory=list)  # doc_id, version, text


@dataclass(frozen=True)
class JudgeVerdict:
    unit_key: str
    verdict: str  # pass | fail
    reasons: tuple[str, ...]
    judge: str


def _stem(word: str) -> str:
    for suffix in ("ing", "ed", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: -len(suffix)]
    return word


def _section(text: str, heading: str) -> str:
    """Text of one numbered section, for example "Applies to"."""
    match = re.search(rf"\d\. {re.escape(heading)}\.(.*?)(?=\s\d\. [A-Z]|$)", text, flags=re.S)
    return match.group(1) if match else ""


def _claim_numbers(claim: str) -> list[str]:
    stripped = _VERSION.sub("", _POLICY.sub("", _QUEUE.sub("", claim)))
    return _NUMBER.findall(stripped)


def lexical_v1(item: JudgeItem) -> JudgeVerdict:
    reasons: list[str] = []
    text = " ".join(str(c["text"]) for c in item.cited)
    if not item.cited:
        reasons.append("NO_CITATION")
    cited_ids = {c["doc_id"] for c in item.cited}
    if any(pid not in cited_ids for pid in _POLICY.findall(item.claim)):
        reasons.append("POLICY_ID_NOT_CITED")
    if any(queue.rstrip(".") not in text for queue in _QUEUE.findall(item.claim)):
        reasons.append("QUEUE_NOT_IN_TEXT")
    if any(n not in _NUMBER.findall(text) for n in _claim_numbers(item.claim)):
        reasons.append("NUMBER_NOT_IN_TEXT")
    if (
        item.kind == "policy_applies"
        and item.cited
        and not set(tokenize(item.request)) & set(tokenize(text))
    ):
        reasons.append("NO_OVERLAP_WITH_REQUEST")
    return JudgeVerdict(item.unit_key, "fail" if reasons else "pass", tuple(reasons), "lexical-v1")


def lexical_v2(item: JudgeItem) -> JudgeVerdict:
    """Stricter than v1 in four places, each added after a labelled miss:

    - the stated version must be a cited version;
    - a contractor queue must match as a whole path, not as a prefix of a longer one;
    - a response window must appear as "<n> hours", not as any number;
    - "applies" is decided on the equipment list of the "Applies to" section only,
      with light stemming, so equipment listed under "Does not apply to" and words
      from fault descriptions no longer count.
    """
    reasons: list[str] = []
    text = " ".join(str(c["text"]) for c in item.cited)
    if not item.cited:
        reasons.append("NO_CITATION")
    cited_ids = {c["doc_id"] for c in item.cited}
    if any(pid not in cited_ids for pid in _POLICY.findall(item.claim)):
        reasons.append("POLICY_ID_NOT_CITED")
    cited_versions = {str(c["version"]) for c in item.cited}
    if any(v not in cited_versions for v in _VERSION.findall(item.claim)):
        reasons.append("VERSION_NOT_CITED")
    text_queues = {q.rstrip(".") for q in _QUEUE.findall(text)}
    if any(queue.rstrip(".") not in text_queues for queue in _QUEUE.findall(item.claim)):
        reasons.append("QUEUE_NOT_IN_TEXT")
    claim_hours = _HOURS.findall(item.claim)
    if any(h not in _HOURS.findall(text) for h in claim_hours):
        reasons.append("HOURS_NOT_IN_TEXT")
    other_numbers = [n for n in _claim_numbers(item.claim) if n not in claim_hours]
    if any(n not in _NUMBER.findall(text) for n in other_numbers):
        reasons.append("NUMBER_NOT_IN_TEXT")
    if item.kind == "policy_applies" and item.cited:
        # Only the equipment list decides. The fault descriptions that follow it use
        # everyday words ("reading above the limit") that match unrelated requests.
        equipment = _section(text, "Applies to").split(". ")[0]
        applies = {_stem(w) for w in tokenize(equipment)}
        request = {_stem(w) for w in tokenize(item.request)}
        if not applies:
            reasons.append("NO_APPLIES_SECTION_CITED")
        elif not request & applies:
            reasons.append("EQUIPMENT_NOT_IN_APPLIES_SECTION")
    return JudgeVerdict(item.unit_key, "fail" if reasons else "pass", tuple(reasons), "lexical-v2")


_MODEL_JUDGE_SYSTEM = (
    "You check whether a claim is supported by the cited text. Use only the cited text. "
    'Reply with JSON: {"supported": true or false, "reason": "<short reason>"}. '
    'A policy applies only if its "Applies to" section covers the equipment in the request. '
    "A contractor queue or a number of hours is supported only if the cited text states exactly that value."
)
_MODEL_JUDGE_SCHEMA = {
    "type": "object",
    "properties": {"supported": {"type": "boolean"}, "reason": {"type": "string"}},
    "required": ["supported", "reason"],
}


def make_model_judge(model: ModelAdapter) -> Callable[[JudgeItem], JudgeVerdict]:
    def judge(item: JudgeItem) -> JudgeVerdict:
        payload = json.dumps(
            {
                "request": item.request,
                "claim": item.claim,
                "cited_text": [c["text"] for c in item.cited],
            }
        )
        turn = model.chat(
            role="judge",
            system=_MODEL_JUDGE_SYSTEM,
            messages=[{"role": "user", "content": payload}],
            json_schema=_MODEL_JUDGE_SCHEMA,
            max_tokens=120,
        )
        try:
            supported = bool(json.loads(turn.text)["supported"])
        except (json.JSONDecodeError, KeyError, TypeError):
            # An unreadable answer is not a pass.
            return JudgeVerdict(
                item.unit_key, "fail", ("JUDGE_OUTPUT_UNREADABLE",), f"model:{model.model_id}"
            )
        return JudgeVerdict(
            item.unit_key, "pass" if supported else "fail", (), f"model:{model.model_id}"
        )

    return judge


JUDGES: dict[str, Callable[[JudgeItem], JudgeVerdict]] = {
    "lexical-v1": lexical_v1,
    "lexical-v2": lexical_v2,
}
