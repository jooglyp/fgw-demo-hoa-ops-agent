"""In-memory index over every policy version.

Scope is applied before ranking: a chunk outside the caller's scopes is never
scored, so it cannot be returned by any mode. Validity is not applied here;
the packet builder does that and records a reason for each exclusion.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..domain import Document, Hit
from .bm25 import BM25
from .dense import Embedder
from .rerank import Reranker
from .text import Chunk, ChunkingConfig, chunk_document

MODES = ("lexical", "dense", "hybrid", "hybrid_rerank")
RRF_K = 60


def reciprocal_rank_fusion(rankings: list[list[int]], k: int = RRF_K) -> list[tuple[int, float]]:
    """Fuse rankings of item indexes. Score is the sum of 1 / (k + rank)."""
    scores: dict[int, float] = {}
    for ranking in rankings:
        for rank, idx in enumerate(ranking, start=1):
            scores[idx] = scores.get(idx, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))


@dataclass
class SearchConfig:
    mode: str = "hybrid"
    candidate_pool: int = 30  # how many candidates each retriever contributes before fusion
    rerank_pool: int = 12  # how many fused candidates the reranker scores
    # For the best-ranked document versions, also return their other chunks.
    # A request usually matches the "applies to" section, while the contractor queue
    # sits in a different section of the same policy. 0 turns this off.
    expand_docs: int = 3
    max_results: int = 24


class CorpusIndex:
    def __init__(
        self,
        docs: list[Document],
        chunking: ChunkingConfig,
        embedder: Embedder | None,
        reranker: Reranker | None = None,
    ) -> None:
        self.chunking = chunking
        self.embedder = embedder
        self.reranker = reranker
        self.chunks: list[Chunk] = [c for d in docs for c in chunk_document(d, chunking)]
        texts = [f"{c.title}. {c.text}" for c in self.chunks]
        self._bm25 = BM25(texts)
        self._vectors = embedder.embed(texts) if (embedder and texts) else None

    def search(self, query: str, scopes: list[str], k: int, cfg: SearchConfig) -> list[Hit]:
        if cfg.mode not in MODES:
            raise ValueError(f"unknown retrieval mode: {cfg.mode}")
        allowed = [i for i, c in enumerate(self.chunks) if c.scope in scopes]
        if not allowed or not query.strip():
            return []
        lexical = self._lexical(query, allowed)[: cfg.candidate_pool]
        dense = self._dense(query, allowed)[: cfg.candidate_pool] if cfg.mode != "lexical" else []
        if cfg.mode == "lexical":
            ranked = lexical
        elif cfg.mode == "dense":
            ranked = dense
        else:
            fused = reciprocal_rank_fusion([[i for i, _ in lexical], [i for i, _ in dense]])
            ranked = fused
        if cfg.mode == "hybrid_rerank":
            if self.reranker is None:
                raise ValueError("hybrid_rerank needs a reranker")
            pool = ranked[: cfg.rerank_pool]
            scores = self.reranker.score(query, [self.chunks[i].text for i, _ in pool])
            ranked = sorted(
                ((i, s) for (i, _), s in zip(pool, scores, strict=True)),
                key=lambda kv: (-kv[1], kv[0]),
            )
        ordered = self._with_siblings(ranked[:k], cfg)
        hits = []
        for rank, (idx, score, retriever) in enumerate(ordered[: cfg.max_results], start=1):
            c = self.chunks[idx]
            hits.append(
                Hit(
                    chunk_id=c.chunk_id,
                    doc_id=c.doc_id,
                    version=c.version,
                    scope=c.scope,
                    title=c.title,
                    text=c.text,
                    valid_from=c.valid_from,
                    valid_to=c.valid_to,
                    score=float(score),
                    rank=rank,
                    retriever=retriever,
                )
            )
        return hits

    def _with_siblings(
        self, ranked: list[tuple[int, float]], cfg: SearchConfig
    ) -> list[tuple[int, float, str]]:
        """Place the other chunks of the top document versions right after their best chunk."""
        if cfg.expand_docs <= 0:
            return [(i, s, cfg.mode) for i, s in ranked]
        top_docs: list[tuple[str, int]] = []
        for idx, _ in ranked:
            key = (self.chunks[idx].doc_id, self.chunks[idx].version)
            if key not in top_docs:
                top_docs.append(key)
        expand = set(top_docs[: cfg.expand_docs])
        ranked_ids = {i for i, _ in ranked}
        out: list[tuple[int, float, str]] = []
        done: set[tuple[str, int]] = set()
        for idx, score in ranked:
            out.append((idx, score, cfg.mode))
            key = (self.chunks[idx].doc_id, self.chunks[idx].version)
            if key in expand and key not in done:
                done.add(key)
                for j, c in enumerate(self.chunks):
                    # Siblings carry the score of the chunk that brought them in.
                    if (c.doc_id, c.version) == key and j not in ranked_ids:
                        out.append((j, score, "sibling"))
        return out

    def _lexical(self, query: str, allowed: list[int]) -> list[tuple[int, float]]:
        scores = self._bm25.scores(query)
        ranked = sorted(
            ((i, scores[i]) for i in allowed if scores[i] > 0), key=lambda kv: (-kv[1], kv[0])
        )
        return ranked

    def _dense(self, query: str, allowed: list[int]) -> list[tuple[int, float]]:
        if self.embedder is None or self._vectors is None:
            raise ValueError("this retrieval mode needs an embedder")
        q = self.embedder.embed([query])[0]
        sims = self._vectors[allowed] @ q
        order = np.argsort(-sims, kind="stable")
        return [(allowed[int(j)], float(sims[int(j)])) for j in order]
