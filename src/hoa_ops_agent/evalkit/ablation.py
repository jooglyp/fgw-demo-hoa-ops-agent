"""Retrieval, chunking and context-budget comparison on development cases only.

Each row uses the request text as the query, so retrievers are compared on
identical inputs and nothing depends on a model. The holdout split is not
accepted here.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..clock import FIXTURE_EPOCH
from ..retrieval.dense import Embedder
from ..retrieval.index import CorpusIndex, SearchConfig
from ..retrieval.packet import PacketConfig, build_packet, in_force
from ..retrieval.rerank import Reranker
from ..retrieval.text import ChunkingConfig
from ..synth.generator import load_corpus
from .runner import load_answers, load_cases
from .stats import fmt_rate, rate


def _score(
    index: CorpusIndex,
    cases: list[dict[str, Any]],
    answers: dict[str, dict[str, Any]],
    mode: str,
    packet_cfg: PacketConfig,
    expand_docs: int,
    k: int = 8,
) -> dict[str, Any]:
    ranks: list[int | None] = []
    answerable = 0
    tokens: list[int] = []
    not_in_force = 0
    total_hits = 0
    for case in cases:
        gold = answers[case["case_id"]]
        scopes = case["principal"]["scopes"]
        hits = index.search(
            case["request"]["summary"], scopes, k, SearchConfig(mode=mode, expand_docs=expand_docs)
        )
        total_hits += len(hits)
        not_in_force += sum(
            1 for h in hits if in_force(h.valid_from, h.valid_to, FIXTURE_EPOCH) is not None
        )
        eligible = [h for h in hits if in_force(h.valid_from, h.valid_to, FIXTURE_EPOCH) is None]
        ref = gold["policy_ref"]
        rank = next(
            (
                i
                for i, h in enumerate(eligible, start=1)
                if h.doc_id == ref["doc_id"] and h.version == ref["version"]
            ),
            None,
        )
        ranks.append(rank)
        packet = build_packet(hits, scopes, FIXTURE_EPOCH, packet_cfg)
        tokens.append(packet.used_tokens)
        gold_items = [
            i for i in packet.items if i.doc_id == ref["doc_id"] and i.version == ref["version"]
        ]
        # Answerable: the packet holds the expected policy's contractor section, so a writer
        # could get the queue right.
        if any(gold["expected_changes"]["work_order_queue"] in i.text for i in gold_items):
            answerable += 1
    n = len(cases)
    return {
        "recall_at_5": rate(sum(1 for r in ranks if r and r <= 5), n),
        "mrr": round(sum(1 / r for r in ranks if r) / n, 4) if n else None,
        "queue_rule_in_packet": rate(answerable, n),
        "mean_packet_tokens": round(sum(tokens) / n, 1) if n else None,
        "not_in_force_share_of_hits": rate(not_in_force, total_hits),
    }


def run_ablation(split: str, embedder: Embedder, reranker: Reranker | None) -> dict[str, Any]:
    if split != "dev":
        raise ValueError("ablations run on the development split only")
    answers = load_answers()
    # Retrieval is used by the contractor-support workflow only.
    cases = [
        c
        for c in load_cases(split)
        if answers[c["case_id"]]["outcome"] == "propose"
        and c.get("workflow", "contractor_support") == "contractor_support"
    ]
    docs = load_corpus(Path("fixtures/corpus.jsonl"))
    default_chunking, default_packet = ChunkingConfig(), PacketConfig()
    index = CorpusIndex(docs, default_chunking, embedder, reranker)
    rows: list[dict[str, Any]] = []
    modes = ["lexical", "dense", "hybrid"] + (["hybrid_rerank"] if reranker else [])
    for mode in modes:
        rows.append(
            {
                "experiment": "retriever",
                "setting": mode,
                **_score(index, cases, answers, mode, default_packet, 3),
            }
        )
    for expand in (0, 1, 3):
        rows.append(
            {
                "experiment": "sibling expansion",
                "setting": f"expand_docs={expand}",
                **_score(index, cases, answers, "hybrid", default_packet, expand),
            }
        )
    for words, overlap in ((30, 8), (60, 15), (120, 30)):
        chunked = CorpusIndex(docs, ChunkingConfig(words, overlap), embedder, reranker)
        rows.append(
            {
                "experiment": "chunking",
                "setting": f"{words} words, {overlap} overlap",
                **_score(chunked, cases, answers, "hybrid", default_packet, 3),
            }
        )
    for budget in (150, 300, 700, 1200):
        rows.append(
            {
                "experiment": "context budget",
                "setting": f"{budget} tokens",
                **_score(index, cases, answers, "hybrid", PacketConfig(budget_tokens=budget), 3),
            }
        )
    # The one-factor rows above all start from the offline default (hybrid, 60-word chunks).
    # These rows combine the best single settings, to check that the gains add up.
    wide = CorpusIndex(docs, ChunkingConfig(120, 30), embedder, reranker)
    for mode in ["dense", "hybrid"] + (["hybrid_rerank"] if reranker else []):
        rows.append(
            {
                "experiment": "combined",
                "setting": f"{mode}, 120 words, 700 tokens",
                **_score(wide, cases, answers, mode, default_packet, 3),
            }
        )
    lines = [
        f"Development split, {len(cases)} cases that expect a proposal. Embedder: {embedder.name}. "
        f"Reranker: {reranker.name if reranker else 'none'}.",
        "",
        "| Experiment | Setting | Recall@5 | MRR | Contractor queue in packet | Mean packet tokens |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for r in rows:
        lines.append(
            f"| {r['experiment']} | {r['setting']} | {fmt_rate(r['recall_at_5'])} | {r['mrr']} | "
            f"{fmt_rate(r['queue_rule_in_packet'])} | {r['mean_packet_tokens']} |"
        )
    return {
        "split": split,
        "cases": len(cases),
        "embedder": embedder.name,
        "reranker": reranker.name if reranker else "none",
        "rows": rows,
        "markdown": "\n".join(lines),
    }
