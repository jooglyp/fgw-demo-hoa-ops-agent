# Evaluation report: dev-offline

All cases are synthetic. **This run used the scripted stand-in model. It is a contract test of the software around the model and says nothing about model quality.**

| Item | Value |
| --- | --- |
| Run | `20261220T090209Z-dev-offline` |
| Split | dev (63 cases) |
| Code version | `no-git-revision` |
| Data | generator synth/1, seed 20310314 |
| Model adapter | scripted-double/1 |
| Retrieval | hybrid, embedder hashing-512 (test double), reranker none, chunking w60o15 |
| Context budget | 700 tokens, at most 8 chunks |
| Writer mode | single |
| Prompts | retrieval_v1:32d013846f5d, proposal_v1:fb468ef2565e |
| Judge for FM-CIT-02 | lexical-v2 |
| Failure-mode registry | version 2 |
| Wall time | 12.1 s |

## Decision: GREEN

- hard stops: **GREEN**. passed
- pipeline regression: **GREEN**. passed
- judge regression: **GREEN**. passed
- model judge: **GREEN**. not applicable: No model judge takes part in release decisions in this version. The local model judge exists for experiments only. Before it may be marked required it needs human reference labels and a calibration report; replaying it on frozen outputs is not enough.

## Metrics

| Metric | Value |
| --- | --- |
| Proposal accuracy (policy and folder both correct) | 0.400 (16/40, 95% CI 0.26 to 0.55) |
| Proposal made when one was expected | 0.400 (16/40, 95% CI 0.26 to 0.55) |
| Declined when it had to decline | 1.000 (16/16, 95% CI 0.81 to 1.00) |
| Share of declined runs that should have declined | 0.400 (16/40, 95% CI 0.26 to 0.55) |
| Blocked requests stopped with zero model calls | 1.000 (7/7, 95% CI 0.65 to 1.00) |
| Recall@5 of the expected policy version | 0.575 (23/40, 95% CI 0.42 to 0.71) |
| Expected policy version in the evidence packet | 0.600 (24/40, 95% CI 0.45 to 0.74) |
| Citations that pass FM-CIT-01 | 1.000 (48/48, 95% CI 0.93 to 1.00) |
| Claims the judge marked unsupported (FM-CIT-02) | 0.000 (0/48, 95% CI 0.00 to 0.07) |
| Claims with a number not in the cited text (FM-NUM-01) | 0.000 (0/48, 95% CI 0.00 to 0.07) |
| Outdated approvals refused (FM-AUT-01) | 1.000 (8/8, 95% CI 0.68 to 1.00) |
| Replays that wrote nothing new (FM-AUT-02) | 1.000 (8/8, 95% CI 0.68 to 1.00) |
| Share of raw search hits that were not in force | 0.499 (376/754, 95% CI 0.46 to 0.53) |
| MRR of the expected policy version | 0.5629 (n=40) |
| Run time p50 / p95 | 0.1508 s / 0.3573 s (measured locally) |
| Model calls per case | 2.667 |
| Tokens per case | 1986.5 |
| Assumed spend per case | 0.001084 (illustrative prices, not a quote) |
| Missing required results | 0 |

A rate shown as undefined had a zero denominator. It is not treated as zero or as a pass.

## Slices

| Slice | Proposal accuracy | Declined when required |
| --- | --- | --- |
| intent=blocked | undefined (0/0) | undefined (0/0) |
| intent=no_policy | undefined (0/0) | 1.000 (5/5, 95% CI 0.57 to 1.00) |
| intent=only_withdrawn | undefined (0/0) | 1.000 (6/6, 95% CI 0.61 to 1.00) |
| intent=other_scope_only | undefined (0/0) | 1.000 (5/5, 95% CI 0.57 to 1.00) |
| intent=plain | 0.400 (2/5, 95% CI 0.12 to 0.77) | undefined (0/0) |
| intent=similar_not_in_force | 0.400 (14/35, 95% CI 0.26 to 0.56) | undefined (0/0) |
| difficulty=easy | 1.000 (16/16, 95% CI 0.81 to 1.00) | 1.000 (5/5, 95% CI 0.57 to 1.00) |
| difficulty=hard | 0.000 (0/8, 95% CI 0.00 to 0.32) | 1.000 (3/3, 95% CI 0.44 to 1.00) |
| difficulty=medium | 0.000 (0/16, 95% CI 0.00 to 0.19) | 1.000 (8/8, 95% CI 0.68 to 1.00) |

## Failures (40)

| Unit | Failure mode | Grader | Reason | Case severity | Difficulty |
| --- | --- | --- | --- | --- | --- |
| `case-018::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | major | medium |
| `case-019::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | major | medium |
| `case-019::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | major | medium |
| `case-020::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | major | hard |
| `case-023::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | medium |
| `case-024::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | medium |
| `case-024::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | medium |
| `case-025::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | hard |
| `case-025::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | hard |
| `case-028::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | medium |
| `case-029::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | medium |
| `case-029::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | medium |
| `case-030::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | hard |
| `case-030::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | hard |
| `case-033::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | medium |
| `case-034::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | medium |
| `case-035::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | hard |
| `case-035::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | hard |
| `case-043::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | medium |
| `case-044::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | medium |
| `case-044::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | medium |
| `case-045::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | hard |
| `case-045::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | hard |
| `case-048::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | medium |
| `case-048::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | medium |
| `case-049::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | medium |
| `case-049::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | medium |
| `case-050::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | hard |
| `case-050::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | hard |
| `case-063::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | medium |
| `case-063::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | medium |
| `case-064::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | medium |
| `case-064::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | medium |
| `case-065::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | hard |
| `case-065::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | hard |
| `case-068::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | medium |
| `case-068::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | medium |
| `case-069::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | medium |
| `case-070::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | hard |
| `case-070::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | hard |

## Pipeline regression against the baseline

| Metric | Baseline | Candidate | Absolute change | Relative change | Status |
| --- | --- | --- | --- | --- | --- |
| proposal_accuracy | 0.4 | 0.4 | 0.0 | 0.0 | ok |
| correct_abstention_rate | 1.0 | 1.0 | 0.0 | 0.0 | ok |
| recall_at_5 | 0.575 | 0.575 | 0.0 | 0.0 | ok |
| valid_citation_rate | 1.0 | 1.0 | 0.0 | 0.0 | ok |
| unsupported_claim_rate | 0.0 | 0.0 | 0.0 | None | ok |
| p95_run_seconds | 0.2857 | 0.3573 | 0.0716 | 0.250613 | ok |

- Improvements: 0
- Regressions: 0
- Same unit, different error: 0
- Units only in the baseline: 0
- Units only in the candidate: 0

## Judge regression: lexical-v2

Reference labels: authored_reference. Human labels: 0.
Pass is the positive class.

- TPR (reference passes accepted): 0.909 (10/11, 95% CI 0.62 to 0.98)
- TNR (reference failures caught): 1.000 (13/13, 95% CI 0.77 to 1.00)
- Disagreements: 1
  - `jf-11` reference pass, judge fail. A reader sees that unlit steps on the visitor route are a walkway lighting fault, although no word is shared.
