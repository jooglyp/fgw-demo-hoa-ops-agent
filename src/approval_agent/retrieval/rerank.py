"""Rerankers. ``OverlapReranker`` is a test double; ``FastEmbedReranker`` is a real cross-encoder."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from .text import tokenize

RERANK_MODEL_ID = "jinaai/jina-reranker-v1-tiny-en"
RERANK_MODEL_LICENSE = "Apache-2.0"


class Reranker(Protocol):
    name: str

    def score(self, query: str, texts: list[str]) -> list[float]: ...


class OverlapReranker:
    """Scores by the share of query words found in the text. Contract tests only."""

    name = "overlap (test double)"

    def score(self, query: str, texts: list[str]) -> list[float]:
        q = set(tokenize(query))
        if not q:
            return [0.0 for _ in texts]
        return [len(q & set(tokenize(t))) / len(q) for t in texts]


class FastEmbedReranker:
    def __init__(self, cache_dir: Path, model_id: str = RERANK_MODEL_ID) -> None:
        import os

        from fastembed.rerank.cross_encoder import TextCrossEncoder  # pyright: ignore[reportMissingImports]

        self.name = model_id
        self._model = TextCrossEncoder(
            model_name=model_id,
            cache_dir=str(cache_dir),
            local_files_only=os.environ.get("HF_HUB_OFFLINE") == "1",
        )

    def score(self, query: str, texts: list[str]) -> list[float]:
        return [float(s) for s in self._model.rerank(query, texts)]


def make_reranker(kind: str, cache_dir: Path) -> Reranker | None:
    if kind == "none":
        return None
    if kind == "overlap":
        return OverlapReranker()
    if kind == "fastembed":
        return FastEmbedReranker(cache_dir)
    raise ValueError(f"unknown reranker: {kind}")
