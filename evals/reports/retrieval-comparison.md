# Retrieval comparison

Synthetic data. Run on 2026-12-20 on one laptop with:

```bash
make model-bootstrap
HF_HUB_OFFLINE=1 uv run --extra local-model python -m approval_agent.evalkit ablate \
  --embedder fastembed --reranker fastembed --out var/ablation-real.json
```

Development split, 40 cases that expect a proposal. Embedder: BAAI/bge-small-en-v1.5. Reranker: jinaai/jina-reranker-v1-tiny-en.

No language model takes part. Every setting sees the same requests and the same corpus, so the rows differ only in the retrieval setting named.

## How to read the columns

- **Recall@5**: the expected policy version is among the first five passages returned by the search.
- **MRR**: mean of 1 divided by the rank of the first passage from the expected policy version. A case where it is not found counts as 0.
- **Filing rule in packet**: the evidence packet, after selection under the token budget, contains the passage of the expected policy version that names the folder. Without it a writer cannot cite the folder.
- **Mean packet tokens**: average size of the evidence packet.

The first four groups change one factor at a time from the offline default (hybrid retrieval, 60-word passages with 15 words of overlap, 700-token budget, sibling passages of the best 3 policies added). The last group combines 120-word passages with each retriever.

| Experiment | Setting | Recall@5 | MRR | Filing rule in packet | Mean packet tokens |
| --- | --- | --- | --- | --- | --- |
| retriever | lexical | 0.550 (22/40, 95% CI 0.40 to 0.69) | 0.53 | 0.550 (22/40, 95% CI 0.40 to 0.69) | 344.1 |
| retriever | dense | 0.875 (35/40, 95% CI 0.74 to 0.95) | 0.8162 | 0.850 (34/40, 95% CI 0.71 to 0.93) | 526.7 |
| retriever | hybrid | 0.825 (33/40, 95% CI 0.68 to 0.91) | 0.7106 | 0.775 (31/40, 95% CI 0.62 to 0.88) | 521.5 |
| retriever | hybrid_rerank | 0.900 (36/40, 95% CI 0.77 to 0.96) | 0.7875 | 0.825 (33/40, 95% CI 0.68 to 0.91) | 505.2 |
| sibling expansion | expand_docs=0 | 0.850 (34/40, 95% CI 0.71 to 0.93) | 0.7583 | 0.700 (28/40, 95% CI 0.55 to 0.82) | 386.0 |
| sibling expansion | expand_docs=1 | 0.825 (33/40, 95% CI 0.68 to 0.91) | 0.7192 | 0.725 (29/40, 95% CI 0.57 to 0.84) | 454.2 |
| sibling expansion | expand_docs=3 | 0.825 (33/40, 95% CI 0.68 to 0.91) | 0.7106 | 0.775 (31/40, 95% CI 0.62 to 0.88) | 521.5 |
| chunking | 30 words, 8 overlap | 0.750 (30/40, 95% CI 0.60 to 0.86) | 0.7598 | 0.775 (31/40, 95% CI 0.62 to 0.88) | 444.0 |
| chunking | 60 words, 15 overlap | 0.825 (33/40, 95% CI 0.68 to 0.91) | 0.7106 | 0.775 (31/40, 95% CI 0.62 to 0.88) | 521.5 |
| chunking | 120 words, 30 overlap | 0.925 (37/40, 95% CI 0.80 to 0.97) | 0.7783 | 0.825 (33/40, 95% CI 0.68 to 0.91) | 608.2 |
| context budget | 150 tokens | 0.825 (33/40, 95% CI 0.68 to 0.91) | 0.7106 | 0.125 (5/40, 95% CI 0.05 to 0.26) | 99.2 |
| context budget | 300 tokens | 0.825 (33/40, 95% CI 0.68 to 0.91) | 0.7106 | 0.650 (26/40, 95% CI 0.50 to 0.78) | 286.0 |
| context budget | 700 tokens | 0.825 (33/40, 95% CI 0.68 to 0.91) | 0.7106 | 0.775 (31/40, 95% CI 0.62 to 0.88) | 521.5 |
| context budget | 1200 tokens | 0.825 (33/40, 95% CI 0.68 to 0.91) | 0.7106 | 0.800 (32/40, 95% CI 0.65 to 0.90) | 573.8 |
| combined | dense, 120 words, 700 tokens | 0.900 (36/40, 95% CI 0.77 to 0.96) | 0.8708 | 0.900 (36/40, 95% CI 0.77 to 0.96) | 595.5 |
| combined | hybrid, 120 words, 700 tokens | 0.925 (37/40, 95% CI 0.80 to 0.97) | 0.7783 | 0.825 (33/40, 95% CI 0.68 to 0.91) | 608.2 |
| combined | hybrid_rerank, 120 words, 700 tokens | 0.875 (35/40, 95% CI 0.74 to 0.95) | 0.7979 | 0.850 (34/40, 95% CI 0.71 to 0.93) | 582.1 |

## What was chosen

Dense retrieval with 120-word passages and a 700-token budget, for the local-model profile: the folder rule reaches the packet in 36 of 40 cases, the best row in the table, with one model fewer than the reranked setting.

With 40 cases the 95 percent intervals of the dense, hybrid and reranked rows overlap. The choice between dense, hybrid and reranked retrieval is therefore a choice of the simpler setup among results that cannot be told apart on this sample. The reasoning is in entries 1 and 5 of `docs/decisions.md`.

## Limits

- The requests are template sentences written by the same generator as the policies. Recall on them says little about recall on text written by people.
- The held-out split was not used here.
- The four cases where the folder rule does not reach the packet are a ceiling on proposal accuracy for any writer in this configuration.
