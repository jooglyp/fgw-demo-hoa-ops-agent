# Retrieval comparison

Synthetic data. Run on 2026-12-20 on one laptop with:

```bash
make model-bootstrap
HF_HUB_OFFLINE=1 uv run --extra local-model python -m hoa_ops_agent.evalkit ablate \
  --embedder fastembed --reranker fastembed --out var/ablation-real.json
```

Development split, the 45 contractor-support cases that expect a proposal. Embedder: BAAI/bge-small-en-v1.5. Reranker: jinaai/jina-reranker-v1-tiny-en.

No language model takes part. Every setting sees the same requests and the same corpus, so the rows differ only in the retrieval setting named. The three desk workflows are not in this comparison: they look records up by id and search nothing.

## How to read the columns

- **Recall@5**: the expected policy version is among the first five passages returned by the search.
- **MRR**: mean of 1 divided by the rank of the first passage from the expected policy version. A case where it is not found counts as 0.
- **Contractor queue in packet**: the evidence packet, after selection under the token budget, contains the passage of the expected policy version that names the contractor queue. Without it a writer cannot cite the queue.
- **Mean packet tokens**: average size of the evidence packet.

The first four groups change one factor at a time from the offline default (hybrid retrieval, 60-word passages with 15 words of overlap, 700-token budget, sibling passages of the best 3 policies added). The last group combines 120-word passages with each retriever.

| Experiment | Setting | Recall@5 | MRR | Contractor queue in packet | Mean packet tokens |
| --- | --- | --- | --- | --- | --- |
| retriever | lexical | 0.556 (25/45, 95% CI 0.41 to 0.69) | 0.5576 | 0.556 (25/45, 95% CI 0.41 to 0.69) | 360.0 |
| retriever | dense | 0.822 (37/45, 95% CI 0.69 to 0.91) | 0.7907 | 0.822 (37/45, 95% CI 0.69 to 0.91) | 550.0 |
| retriever | hybrid | 0.800 (36/45, 95% CI 0.66 to 0.89) | 0.7696 | 0.800 (36/45, 95% CI 0.66 to 0.89) | 560.5 |
| retriever | hybrid_rerank | 0.822 (37/45, 95% CI 0.69 to 0.91) | 0.7251 | 0.756 (34/45, 95% CI 0.61 to 0.86) | 518.6 |
| sibling expansion | expand_docs=0 | 0.844 (38/45, 95% CI 0.71 to 0.92) | 0.783 | 0.756 (34/45, 95% CI 0.61 to 0.86) | 426.6 |
| sibling expansion | expand_docs=1 | 0.800 (36/45, 95% CI 0.66 to 0.89) | 0.78 | 0.778 (35/45, 95% CI 0.64 to 0.87) | 468.4 |
| sibling expansion | expand_docs=3 | 0.800 (36/45, 95% CI 0.66 to 0.89) | 0.7696 | 0.800 (36/45, 95% CI 0.66 to 0.89) | 560.5 |
| chunking | 30 words, 8 overlap | 0.689 (31/45, 95% CI 0.54 to 0.80) | 0.6985 | 0.689 (31/45, 95% CI 0.54 to 0.80) | 451.5 |
| chunking | 60 words, 15 overlap | 0.800 (36/45, 95% CI 0.66 to 0.89) | 0.7696 | 0.800 (36/45, 95% CI 0.66 to 0.89) | 560.5 |
| chunking | 120 words, 30 overlap | 0.867 (39/45, 95% CI 0.74 to 0.94) | 0.7939 | 0.844 (38/45, 95% CI 0.71 to 0.92) | 618.4 |
| context budget | 150 tokens | 0.800 (36/45, 95% CI 0.66 to 0.89) | 0.7696 | 0.400 (18/45, 95% CI 0.27 to 0.55) | 100.9 |
| context budget | 300 tokens | 0.800 (36/45, 95% CI 0.66 to 0.89) | 0.7696 | 0.733 (33/45, 95% CI 0.59 to 0.84) | 276.9 |
| context budget | 700 tokens | 0.800 (36/45, 95% CI 0.66 to 0.89) | 0.7696 | 0.800 (36/45, 95% CI 0.66 to 0.89) | 560.5 |
| context budget | 1200 tokens | 0.800 (36/45, 95% CI 0.66 to 0.89) | 0.7696 | 0.800 (36/45, 95% CI 0.66 to 0.89) | 642.9 |
| combined | dense, 120 words, 700 tokens | 0.911 (41/45, 95% CI 0.79 to 0.96) | 0.8315 | 0.889 (40/45, 95% CI 0.77 to 0.95) | 599.8 |
| combined | hybrid, 120 words, 700 tokens | 0.867 (39/45, 95% CI 0.74 to 0.94) | 0.7939 | 0.844 (38/45, 95% CI 0.71 to 0.92) | 618.4 |
| combined | hybrid_rerank, 120 words, 700 tokens | 0.911 (41/45, 95% CI 0.79 to 0.96) | 0.7619 | 0.867 (39/45, 95% CI 0.74 to 0.94) | 603.6 |

## What was chosen

Dense retrieval with 120-word passages and a 700-token budget, for the local-model profile: the passage that names the contractor queue reaches the packet in 40 of 45 cases, the best row in the table, with one model fewer than the reranked setting.

With 45 cases the 95 percent intervals of the dense, hybrid and reranked rows overlap. The choice between dense, hybrid and reranked retrieval is therefore a choice of the simpler setup among results that cannot be told apart on this sample. The reasoning is in entries 1 and 5 of `docs/decisions.md`.

The same comparison on the first corpus of this repository (40 cases, different wording) led to the same choice. Those numbers are in the decision log.

## Limits

- The requests are template sentences written by the same generator as the policies. Recall on them says little about recall on text written by people.
- The held-out split was not used here.
- The five cases where the contractor queue does not reach the packet are a ceiling on proposal accuracy for any writer in this configuration.
- This comparison searches with the request text. In a run the model writes the search query, and the expected policy reaches the packet less often. The evaluation reports give that number.
