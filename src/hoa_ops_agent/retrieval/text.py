"""Tokenising, token estimates and chunking."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import datetime

from ..domain import Document

_WORD = re.compile(r"[a-z0-9]+")
STOPWORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "for",
        "from",
        "has",
        "have",
        "in",
        "is",
        "it",
        "its",
        "of",
        "on",
        "or",
        "that",
        "the",
        "this",
        "to",
        "was",
        "were",
        "will",
        "with",
        "not",
        "no",
    ]
)


def tokenize(text: str) -> list[str]:
    return [t for t in _WORD.findall(text.lower()) if t not in STOPWORDS]


def stem(word: str) -> str:
    """Strip a common English ending. Crude on purpose: it only has to match word forms."""
    for suffix in ("ing", "ed", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: -len(suffix)]
    return word


def estimate_tokens(text: str) -> int:
    """Rough token count (characters / 4). Used for budgets, not for billing."""
    return math.ceil(len(text) / 4)


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    doc_id: str
    version: int
    scope: str
    title: str
    text: str
    valid_from: datetime | None
    valid_to: datetime | None


@dataclass(frozen=True)
class ChunkingConfig:
    """``max_words`` per chunk and the number of words shared with the previous chunk."""

    max_words: int = 60
    overlap_words: int = 15

    @property
    def tag(self) -> str:
        return f"w{self.max_words}o{self.overlap_words}"


def chunk_document(doc: Document, cfg: ChunkingConfig) -> list[Chunk]:
    """Pack whole paragraphs into chunks of at most ``max_words`` words.

    A paragraph longer than the limit is cut into overlapping windows. The
    chunk id contains the chunking tag, so ids from different configurations
    cannot be confused.
    """
    paragraphs = [p.strip() for p in doc.body.split("\n\n") if p.strip()]
    pieces: list[str] = []
    current: list[str] = []
    for para in paragraphs:
        words = para.split()
        if len(words) > cfg.max_words:
            if current:
                pieces.append(" ".join(current))
                current = []
            step = max(1, cfg.max_words - cfg.overlap_words)
            for start in range(0, len(words), step):
                pieces.append(" ".join(words[start : start + cfg.max_words]))
                if start + cfg.max_words >= len(words):
                    break
            continue
        if len(current) + len(words) > cfg.max_words and current:
            pieces.append(" ".join(current))
            tail = current[-cfg.overlap_words :] if cfg.overlap_words else []
            # Carry the overlap only if the next paragraph still fits beside it.
            current = tail if len(tail) + len(words) <= cfg.max_words else []
        current.extend(words)
    if current:
        pieces.append(" ".join(current))
    return [
        Chunk(
            chunk_id=f"{doc.doc_id}@v{doc.version}#{cfg.tag}-{i}",
            doc_id=doc.doc_id,
            version=doc.version,
            scope=doc.scope,
            title=doc.title,
            text=piece,
            valid_from=doc.valid_from,
            valid_to=doc.valid_to,
        )
        for i, piece in enumerate(pieces)
    ]
