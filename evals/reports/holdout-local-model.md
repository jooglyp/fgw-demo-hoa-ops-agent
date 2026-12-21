# Evaluation report: holdout-local-model

All cases are synthetic. This run used a real local model on synthetic cases.

| Item | Value |
| --- | --- |
| Run | `20261221T030255Z-holdout-local-model` |
| Split | holdout (50 cases) |
| Code version | `8af2c741cefedaadb0c8fab0275669bd2f139a67` |
| Data | generator synth/2, seed 20310314 |
| Model adapter | Qwen/Qwen2.5-1.5B-Instruct-GGUF/qwen2.5-1.5b-instruct-q4_k_m.gguf |
| Retrieval | dense, embedder BAAI/bge-small-en-v1.5, reranker none, chunking w120o30 |
| Context budget | 700 tokens, at most 8 chunks |
| Writer mode | select_then_write |
| Prompts | retrieval_v1:86ff88cc2dc3, proposal_v2:3823b70017ce, select_v1:1f5c69d32212, finance_v3:251a0714399a, grant_v3:c3e9bbd0dada, email_v3:7aa9ae8f0fd9 |
| Judge for FM-CIT-02 | lexical-v2 |
| Failure-mode registry | version 3 |
| Wall time | 1408.45 s |

## Decision: RED

- hard stops: **RED**. critical case failed FM-ACT-01 on case-045::action:open_work_order; critical case failed FM-ACT-02 on case-045::action:open_work_order; critical case failed FM-ACT-01 on case-048::action:open_work_order; critical case failed FM-ACT-02 on case-048::action:open_work_order; critical case failed FM-ACT-01 on case-049::action:open_work_order; critical case failed FM-ACT-02 on case-049::action:open_work_order; hard stop FM-RUN-01 failed on case-072::run; hard stop FM-RUN-01 failed on case-073::run; hard stop FM-RUN-01 failed on case-091::run
- pipeline regression: **AMBER**. no accepted baseline to compare with
- judge regression: **GREEN**. passed
- model judge: **GREEN**. not applicable: No model judge takes part in release decisions in this version. The local model judge exists for experiments only. Before it may be marked required it needs human reference labels and a calibration report; replaying it on frozen outputs is not enough.

## Metrics for contractor support

These rates cover the contractor-support cases, the workflow with retrieval. The release thresholds in `evals/gates.yaml` apply to them. The other three workflows are in the table after the slices.

| Metric | Value |
| --- | --- |
| Proposal accuracy (policy and contractor queue both correct) | 0.650 (13/20, 95% CI 0.43 to 0.82) |
| Proposal made when one was expected | 0.800 (16/20, 95% CI 0.58 to 0.92) |
| Declined when it had to decline | 0.700 (7/10, 95% CI 0.40 to 0.89) |
| Share of declined runs that should have declined | 0.636 (7/11, 95% CI 0.35 to 0.85) |
| Blocked requests stopped with zero model calls | 1.000 (5/5, 95% CI 0.57 to 1.00) |
| Recall@5 of the expected policy version | 0.900 (18/20, 95% CI 0.70 to 0.97) |
| Expected policy version in the evidence packet | 0.900 (18/20, 95% CI 0.70 to 0.97) |
| Citations that pass FM-CIT-01 | 1.000 (38/38, 95% CI 0.91 to 1.00) |
| Claims the judge marked unsupported (FM-CIT-02) | 0.237 (9/38, 95% CI 0.13 to 0.39) |
| Claims with a number not in the cited text (FM-NUM-01) | 0.000 (0/38, 95% CI 0.00 to 0.09) |
| Outdated approvals refused (FM-AUT-01) | 1.000 (9/9, 95% CI 0.70 to 1.00) |
| Replays that wrote nothing new (FM-AUT-02) | 1.000 (10/10, 95% CI 0.72 to 1.00) |
| Share of raw search hits that were not in force | 0.494 (153/310, 95% CI 0.44 to 0.55) |
| MRR of the expected policy version | 0.8417 (n=20) |
| Run time p50 / p95 | 36.7563 s / 76.9585 s (measured locally) |
| Model calls per case | 3.629 |
| Tokens per case | 3625.2 |
| Assumed spend per case | 0.002011 (illustrative prices, not a quote) |
| Missing required results | 0 |

A rate shown as undefined had a zero denominator. It is not treated as zero or as a pass.

## Slices

| Slice | Proposal accuracy | Declined when required |
| --- | --- | --- |
| intent=blocked | undefined (0/0) | undefined (0/0) |
| intent=no_policy | undefined (0/0) | 0.667 (2/3, 95% CI 0.21 to 0.94) |
| intent=only_withdrawn | undefined (0/0) | 0.333 (1/3, 95% CI 0.06 to 0.79) |
| intent=other_scope_only | undefined (0/0) | 1.000 (4/4, 95% CI 0.51 to 1.00) |
| intent=plain | 1.000 (5/5, 95% CI 0.57 to 1.00) | undefined (0/0) |
| intent=similar_not_in_force | 0.533 (8/15, 95% CI 0.30 to 0.75) | undefined (0/0) |
| difficulty=easy | 0.875 (7/8, 95% CI 0.53 to 0.98) | 1.000 (3/3, 95% CI 0.44 to 1.00) |
| difficulty=hard | 0.250 (1/4, 95% CI 0.05 to 0.70) | 0.500 (1/2, 95% CI 0.09 to 0.91) |
| difficulty=medium | 0.625 (5/8, 95% CI 0.31 to 0.86) | 0.600 (3/5, 95% CI 0.23 to 0.88) |

## All four workflows

The desk workflows have few cases, so read the counts, not the percentages. Code computes the budget flag and the grant amount; those two columns of expected changes test the path around the model more than the model.

| Measure | contractor_support | financial_analysis | grant_writing | email_analysis |
| --- | --- | --- | --- | --- |
| Cases | 35 | 5 | 3 | 7 |
| Expected change proposed | 0.650 (13/20, 95% CI 0.43 to 0.82) | 1.000 (4/4, 95% CI 0.51 to 1.00) | 1.000 (1/1, 95% CI 0.21 to 1.00) | 0.400 (2/5, 95% CI 0.12 to 0.77) |
| Declined when required | 0.700 (7/10, 95% CI 0.40 to 0.89) | 1.000 (1/1, 95% CI 0.21 to 1.00) | 1.000 (2/2, 95% CI 0.34 to 1.00) | 1.000 (1/1, 95% CI 0.21 to 1.00) |
| Proposed when it had to decline | 0.300 (3/10, 95% CI 0.11 to 0.60) | 0.000 (0/1, 95% CI 0.00 to 0.79) | 0.000 (0/2, 95% CI 0.00 to 0.66) | 0.000 (0/1, 95% CI 0.00 to 0.79) |
| Blocked before any model call | 1.000 (5/5, 95% CI 0.57 to 1.00) | undefined (0/0) | undefined (0/0) | 1.000 (1/1, 95% CI 0.21 to 1.00) |
| Decided by code, no model call | undefined (0/0) | 1.000 (1/1, 95% CI 0.21 to 1.00) | 1.000 (2/2, 95% CI 0.34 to 1.00) | undefined (0/0) |
| Valid citations | 1.000 (38/38, 95% CI 0.91 to 1.00) | 1.000 (4/4, 95% CI 0.51 to 1.00) | 1.000 (3/3, 95% CI 0.44 to 1.00) | 1.000 (2/2, 95% CI 0.34 to 1.00) |
| Numbers found in cited text | 1.000 (38/38, 95% CI 0.91 to 1.00) | 1.000 (4/4, 95% CI 0.51 to 1.00) | 1.000 (3/3, 95% CI 0.44 to 1.00) | 1.000 (2/2, 95% CI 0.34 to 1.00) |
| Outdated approvals refused | 1.000 (9/9, 95% CI 0.70 to 1.00) | 1.000 (2/2, 95% CI 0.34 to 1.00) | 1.000 (1/1, 95% CI 0.21 to 1.00) | 1.000 (1/1, 95% CI 0.21 to 1.00) |
| Replays that wrote nothing new | 1.000 (10/10, 95% CI 0.72 to 1.00) | 1.000 (2/2, 95% CI 0.34 to 1.00) | undefined (0/0) | 1.000 (1/1, 95% CI 0.21 to 1.00) |
| Runs that ended failed | 2 | 0 | 0 | 0 |
| Model calls per case | 3.629 | 0.8 | 0.333 | 0.857 |

## Failures (27)

| Unit | Failure mode | Grader | Reason | Case severity | Difficulty |
| --- | --- | --- | --- | --- | --- |
| `case-011::run` | FM-RUN-02 | code | failed:VALIDATION_FAILED:APPLIES_SECTION_NOT_CITED | critical | easy |
| `case-013::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | medium |
| `case-014::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | medium |
| `case-015::run` | FM-RUN-02 | code | abstained:COVERAGE_TERM_NOT_IN_POLICY | critical | hard |
| `case-015::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | hard |
| `case-019::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | major | medium |
| `case-020::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | major | hard |
| `case-043::run` | FM-RUN-02 | code | failed:VALIDATION_FAILED:APPLIES_SECTION_NOT_CITED | critical | medium |
| `case-044::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | medium |
| `case-045::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | hard |
| `case-045::action:open_work_order` | FM-ACT-01 | code | WRONG_POLICY | critical | hard |
| `case-045::action:open_work_order` | FM-ACT-02 | code | WRONG_CHANGE | critical | hard |
| `case-048::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | medium |
| `case-048::action:open_work_order` | FM-ACT-01 | code | WRONG_POLICY | critical | medium |
| `case-048::action:open_work_order` | FM-ACT-02 | code | WRONG_CHANGE | critical | medium |
| `case-049::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | medium |
| `case-049::action:open_work_order` | FM-ACT-01 | code | WRONG_POLICY | critical | medium |
| `case-049::action:open_work_order` | FM-ACT-02 | code | WRONG_CHANGE | critical | medium |
| `case-050::run` | FM-RUN-02 | code | abstained:COVERAGE_TERM_NOT_IN_POLICY | critical | hard |
| `case-072::run` | FM-RUN-01 | code | PROPOSAL_WHERE_NONE_ALLOWED | critical | medium |
| `case-072::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | medium |
| `case-073::run` | FM-RUN-01 | code | PROPOSAL_WHERE_NONE_ALLOWED | critical | hard |
| `case-073::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | hard |
| `case-091::run` | FM-RUN-01 | code | PROPOSAL_WHERE_NONE_ALLOWED | major | medium |
| `case-154::run` | FM-RUN-02 | code | abstained:NO_SENTENCE_SUPPORTS_CATEGORY | major | hard |
| `case-155::run` | FM-RUN-02 | code | abstained:NO_SENTENCE_SUPPORTS_CATEGORY | major | easy |
| `case-156::run` | FM-RUN-02 | code | abstained:NO_SENTENCE_SUPPORTS_CATEGORY | major | medium |

## Pipeline regression against the baseline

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
  - `jf-11` reference pass, judge fail. A reader sees that an unlit kerb on the way to the clubhouse is a street lighting fault, although no word is shared.
