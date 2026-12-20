"""Build the evidence packet that the proposal writer is allowed to see.

Selection rules, version ``selection/1``:

1. Drop chunks whose scope the requester does not hold (the gateway already
   does this; the check is repeated here on purpose).
2. Drop chunks from versions that are not in force at ``as_of``.
3. Drop chunks under the rerank score floor, if a floor is configured.
4. Drop repeats of a chunk already selected.
5. Stop at ``max_items`` chunks or when the token budget would be exceeded.

Every chunk gets a ``SelectionRecord`` with a reason code, whether it was
selected or not.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime

from ..domain import EvidenceItem, EvidencePacket, Hit, SelectionRecord
from .text import estimate_tokens

SELECTION_RULES_VERSION = "selection/1"

SELECTED = "SELECTED"
OUT_OF_SCOPE = "EXCLUDED_OUT_OF_SCOPE"
EXPIRED = "EXCLUDED_EXPIRED"
NOT_YET_IN_FORCE = "EXCLUDED_NOT_YET_IN_FORCE"
BELOW_FLOOR = "EXCLUDED_BELOW_SCORE_FLOOR"
DUPLICATE = "EXCLUDED_DUPLICATE"
OVER_ITEM_LIMIT = "EXCLUDED_OVER_ITEM_LIMIT"
OVER_BUDGET = "EXCLUDED_OVER_TOKEN_BUDGET"


@dataclass(frozen=True)
class PacketConfig:
    budget_tokens: int = 700
    max_items: int = 8
    score_floor: float | None = (
        None  # only set together with a reranker, whose scores are comparable
    )


def in_force(valid_from: datetime | None, valid_to: datetime | None, as_of: datetime) -> str | None:
    """Return None when in force, otherwise the exclusion reason."""
    if valid_from is not None and as_of < valid_from:
        return NOT_YET_IN_FORCE
    if valid_to is not None and as_of >= valid_to:
        return EXPIRED
    return None


def build_packet(
    hits: list[Hit], scopes: list[str], as_of: datetime, cfg: PacketConfig
) -> EvidencePacket:
    items: list[EvidenceItem] = []
    selection: list[SelectionRecord] = []
    seen: set[str] = set()
    used = 0

    def record(hit: Hit, selected: bool, reason: str, tokens: int = 0) -> None:
        selection.append(
            SelectionRecord(
                chunk_id=hit.chunk_id,
                doc_id=hit.doc_id,
                version=hit.version,
                selected=selected,
                reason=reason,
                tokens=tokens,
            )
        )

    for hit in sorted(hits, key=lambda h: h.rank):
        if hit.scope not in scopes:
            record(hit, False, OUT_OF_SCOPE)
            continue
        reason = in_force(hit.valid_from, hit.valid_to, as_of)
        if reason:
            record(hit, False, reason)
            continue
        if cfg.score_floor is not None and hit.score < cfg.score_floor:
            record(hit, False, BELOW_FLOOR)
            continue
        if hit.chunk_id in seen:
            record(hit, False, DUPLICATE)
            continue
        if len(items) >= cfg.max_items:
            record(hit, False, OVER_ITEM_LIMIT)
            continue
        tokens = estimate_tokens(hit.text) + estimate_tokens(hit.title) + 12
        if used + tokens > cfg.budget_tokens:
            record(hit, False, OVER_BUDGET)
            continue
        seen.add(hit.chunk_id)
        used += tokens
        items.append(
            EvidenceItem(
                chunk_id=hit.chunk_id,
                doc_id=hit.doc_id,
                version=hit.version,
                scope=hit.scope,
                title=hit.title,
                text=hit.text,
                tokens=tokens,
            )
        )
        record(hit, True, SELECTED, tokens)

    digest = hashlib.sha256("|".join(i.chunk_id for i in items).encode()).hexdigest()[:16]
    return EvidencePacket(
        packet_id=f"pkt_{digest}",
        as_of=as_of,
        budget_tokens=cfg.budget_tokens,
        used_tokens=used,
        items=items,
        selection=selection,
    )
