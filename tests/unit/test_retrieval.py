from __future__ import annotations

from datetime import timedelta

import pytest

from hoa_ops_agent.clock import FIXTURE_EPOCH
from hoa_ops_agent.domain import Hit
from hoa_ops_agent.retrieval import packet as pk
from hoa_ops_agent.retrieval.bm25 import BM25
from hoa_ops_agent.retrieval.dense import HashingEmbedder
from hoa_ops_agent.retrieval.index import MODES, CorpusIndex, SearchConfig, reciprocal_rank_fusion
from hoa_ops_agent.retrieval.rerank import OverlapReranker
from hoa_ops_agent.retrieval.text import ChunkingConfig, chunk_document
from hoa_ops_agent.synth.generator import build_corpus

DOCS = [p.doc for p in build_corpus()]


def test_bm25_prefers_the_matching_text() -> None:
    bm25 = BM25(
        ["gate operator motor stalls", "guest walkway lamp flickers", "clubhouse humidity sensor"]
    )
    scores = bm25.scores("lamp on the walkway")
    assert scores.index(max(scores)) == 1
    assert bm25.scores("zzz") == [0.0, 0.0, 0.0]


def test_rrf_rewards_agreement() -> None:
    fused = reciprocal_rank_fusion([[1, 2, 3], [2, 1, 4]])
    assert [i for i, _ in fused][:2] == [1, 2]
    assert fused[0][1] == pytest.approx(1 / 61 + 1 / 62)


def test_chunk_ids_are_stable_and_carry_the_chunking_tag() -> None:
    small, large = ChunkingConfig(30, 8), ChunkingConfig(120, 20)
    a, b = chunk_document(DOCS[0], small), chunk_document(DOCS[0], large)
    assert [c.chunk_id for c in a] == [c.chunk_id for c in chunk_document(DOCS[0], small)]
    assert len(a) > len(b)
    assert all("#w30o8-" in c.chunk_id for c in a)
    assert all(len(c.text.split()) <= 30 for c in a)


@pytest.mark.parametrize("mode", MODES)
def test_scope_is_applied_before_ranking_in_every_mode(mode: str) -> None:
    index = CorpusIndex(DOCS, ChunkingConfig(), HashingEmbedder(), OverlapReranker())
    hits = index.search(
        "roof membrane seam parapet flashing outlet riser pond aerator",
        ["common-areas"],
        10,
        SearchConfig(mode=mode),
    )
    assert hits, "the query should still match something in scope"
    assert {h.scope for h in hits} == {"common-areas"}
    assert index.search("anything", [], 10, SearchConfig(mode=mode)) == []


def test_sibling_expansion_adds_the_contractor_section() -> None:
    index = CorpusIndex(DOCS, ChunkingConfig(), HashingEmbedder())
    query = "The curb inlet and the outfall pipe are both blocked."
    plain = index.search(query, ["common-areas"], 3, SearchConfig(mode="lexical", expand_docs=0))
    expanded = index.search(query, ["common-areas"], 3, SearchConfig(mode="lexical", expand_docs=3))
    assert not any("to the contractor queue" in h.text for h in plain)
    assert {h.retriever for h in expanded} == {"lexical", "sibling"}
    assert any("to the contractor queue" in h.text for h in expanded)
    assert [h.rank for h in expanded] == list(range(1, len(expanded) + 1))


def _hit(chunk: str, rank: int, **kw: object) -> Hit:
    base = dict(
        chunk_id=chunk,
        doc_id="POL-1",
        version=1,
        scope="common-areas",
        title="t",
        text="x " * 40,
        valid_from=None,
        valid_to=None,
        score=1.0,
        rank=rank,
        retriever="lexical",
    )
    base.update(kw)
    return Hit(**base)  # type: ignore[arg-type]


def test_packet_records_a_reason_for_every_chunk() -> None:
    now = FIXTURE_EPOCH
    hits = [
        _hit("a", 1),
        _hit("b", 2, valid_to=now - timedelta(days=1)),
        _hit("c", 3, valid_from=now + timedelta(days=1)),
        _hit("d", 4, scope="reserve-projects"),
        _hit("a", 5),
        _hit("e", 6, score=0.01),
        _hit("f", 7),
        _hit("g", 8),
    ]
    packet = pk.build_packet(
        hits, ["common-areas"], now, pk.PacketConfig(budget_tokens=40, max_items=2, score_floor=0.5)
    )
    reasons = {(s.chunk_id, s.reason) for s in packet.selection}
    assert reasons == {
        ("a", pk.SELECTED),
        ("b", pk.EXPIRED),
        ("c", pk.NOT_YET_IN_FORCE),
        ("d", pk.OUT_OF_SCOPE),
        ("a", pk.DUPLICATE),
        ("e", pk.BELOW_FLOOR),
        ("f", pk.OVER_BUDGET),
        ("g", pk.OVER_BUDGET),
    }
    assert [i.chunk_id for i in packet.items] == ["a"]
    assert packet.used_tokens <= packet.budget_tokens
    limited = pk.build_packet(
        [_hit("a", 1), _hit("f", 2), _hit("g", 3)],
        ["common-areas"],
        now,
        pk.PacketConfig(budget_tokens=10_000, max_items=2),
    )
    assert limited.selection[-1].reason == pk.OVER_ITEM_LIMIT


def test_validity_boundaries() -> None:
    now = FIXTURE_EPOCH
    assert pk.in_force(now, None, now) is None  # starts exactly now
    assert pk.in_force(None, now, now) == pk.EXPIRED  # the end instant is excluded
    assert pk.in_force(now + timedelta(seconds=1), None, now) == pk.NOT_YET_IN_FORCE
