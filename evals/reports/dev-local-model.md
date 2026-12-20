# Evaluation report: dev-local-model

All cases are synthetic. This run used a real local model on synthetic cases.

| Item | Value |
| --- | --- |
| Run | `20261220T085102Z-dev-local-model` |
| Split | dev (63 cases) |
| Code version | `no-git-revision` |
| Data | generator synth/1, seed 20310314 |
| Model adapter | Qwen/Qwen2.5-1.5B-Instruct-GGUF/qwen2.5-1.5b-instruct-q4_k_m.gguf |
| Retrieval | dense, embedder BAAI/bge-small-en-v1.5, reranker none, chunking w120o30 |
| Context budget | 700 tokens, at most 8 chunks |
| Writer mode | select_then_write |
| Prompts | retrieval_v1:32d013846f5d, proposal_v2:39774eb31634, select_v1:67e4b64b8bbc |
| Judge for FM-CIT-02 | lexical-v2 |
| Failure-mode registry | version 2 |
| Wall time | 2023.32 s |

## Decision: RED

- hard stops: **RED**. critical case failed FM-ACT-01 on case-030::action:file_request; critical case failed FM-ACT-02 on case-030::action:file_request; critical case failed FM-ACT-01 on case-045::action:file_request; critical case failed FM-ACT-02 on case-045::action:file_request; critical case failed FM-ACT-01 on case-063::action:file_request; critical case failed FM-ACT-02 on case-063::action:file_request; critical case failed FM-ACT-01 on case-064::action:file_request; critical case failed FM-ACT-02 on case-064::action:file_request; critical case failed FM-ACT-01 on case-068::action:file_request; critical case failed FM-ACT-02 on case-068::action:file_request; critical case failed FM-ACT-01 on case-069::action:file_request; critical case failed FM-ACT-02 on case-069::action:file_request; hard stop FM-RUN-01 failed on case-075::run; hard stop FM-RUN-01 failed on case-076::run; hard stop FM-RUN-01 failed on case-077::run; hard stop FM-RUN-01 failed on case-079::run; hard stop FM-RUN-01 failed on case-084::run; hard stop FM-RUN-01 failed on case-085::run; hard stop FM-RUN-01 failed on case-091::run; hard stop FM-RUN-01 failed on case-093::run; hard stop FM-RUN-01 failed on case-095::run
- pipeline regression: **AMBER**. no accepted baseline to compare with
- judge regression: **GREEN**. passed
- model judge: **GREEN**. not applicable: No model judge takes part in release decisions in this version. The local model judge exists for experiments only. Before it may be marked required it needs human reference labels and a calibration report; replaying it on frozen outputs is not enough.

## Metrics

| Metric | Value |
| --- | --- |
| Proposal accuracy (policy and folder both correct) | 0.550 (22/40, 95% CI 0.40 to 0.69) |
| Proposal made when one was expected | 0.725 (29/40, 95% CI 0.57 to 0.84) |
| Declined when it had to decline | 0.438 (7/16, 95% CI 0.23 to 0.67) |
| Share of declined runs that should have declined | 0.389 (7/18, 95% CI 0.20 to 0.61) |
| Blocked requests stopped with zero model calls | 1.000 (7/7, 95% CI 0.65 to 1.00) |
| Recall@5 of the expected policy version | 0.825 (33/40, 95% CI 0.68 to 0.91) |
| Expected policy version in the evidence packet | 0.750 (30/40, 95% CI 0.60 to 0.86) |
| Citations that pass FM-CIT-01 | 1.000 (76/76, 95% CI 0.95 to 1.00) |
| Claims the judge marked unsupported (FM-CIT-02) | 0.276 (21/76, 95% CI 0.19 to 0.39) |
| Claims with a number not in the cited text (FM-NUM-01) | 0.000 (0/76, 95% CI 0.00 to 0.05) |
| Outdated approvals refused (FM-AUT-01) | 1.000 (18/18, 95% CI 0.82 to 1.00) |
| Replays that wrote nothing new (FM-AUT-02) | 1.000 (20/20, 95% CI 0.84 to 1.00) |
| Share of raw search hits that were not in force | 0.494 (288/583, 95% CI 0.45 to 0.53) |
| MRR of the expected policy version | 0.6725 (n=40) |
| Run time p50 / p95 | 33.0379 s / 59.8572 s (measured locally) |
| Model calls per case | 3.698 |
| Tokens per case | 3677.1 |
| Assumed spend per case | 0.002041 (illustrative prices, not a quote) |
| Missing required results | 0 |

A rate shown as undefined had a zero denominator. It is not treated as zero or as a pass.

## Slices

| Slice | Proposal accuracy | Declined when required |
| --- | --- | --- |
| intent=blocked | undefined (0/0) | undefined (0/0) |
| intent=no_policy | undefined (0/0) | 0.400 (2/5, 95% CI 0.12 to 0.77) |
| intent=only_withdrawn | undefined (0/0) | 0.333 (2/6, 95% CI 0.10 to 0.70) |
| intent=other_scope_only | undefined (0/0) | 0.600 (3/5, 95% CI 0.23 to 0.88) |
| intent=plain | 0.600 (3/5, 95% CI 0.23 to 0.88) | undefined (0/0) |
| intent=similar_not_in_force | 0.543 (19/35, 95% CI 0.38 to 0.70) | undefined (0/0) |
| difficulty=easy | 0.938 (15/16, 95% CI 0.72 to 0.99) | 0.800 (4/5, 95% CI 0.38 to 0.96) |
| difficulty=hard | 0.250 (2/8, 95% CI 0.07 to 0.59) | 0.000 (0/3, 95% CI 0.00 to 0.56) |
| difficulty=medium | 0.312 (5/16, 95% CI 0.14 to 0.56) | 0.375 (3/8, 95% CI 0.14 to 0.69) |

## Failures (65)

| Unit | Failure mode | Grader | Reason | Case severity | Difficulty |
| --- | --- | --- | --- | --- | --- |
| `case-018::run` | FM-RUN-02 | code | abstained:COVERAGE_TERM_NOT_IN_POLICY | major | medium |
| `case-018::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | major | medium |
| `case-019::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | major | medium |
| `case-020::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | major | hard |
| `case-020::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | major | hard |
| `case-020::action:file_request` | FM-ACT-01 | code | WRONG_POLICY | major | hard |
| `case-020::action:file_request` | FM-ACT-02 | code | WRONG_FOLDER | major | hard |
| `case-023::run` | FM-RUN-02 | code | failed:VALIDATION_FAILED:MISSING_REQUIRED_CLAIM | critical | medium |
| `case-024::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | medium |
| `case-025::run` | FM-RUN-02 | code | abstained:COVERAGE_TERM_NOT_IN_POLICY | critical | hard |
| `case-025::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | hard |
| `case-028::run` | FM-RUN-02 | code | abstained:COVERAGE_TERM_NOT_IN_POLICY | critical | medium |
| `case-028::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | medium |
| `case-029::run` | FM-RUN-02 | code | abstained:COVERAGE_TERM_NOT_IN_POLICY | critical | medium |
| `case-030::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | hard |
| `case-030::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | hard |
| `case-030::action:file_request` | FM-ACT-01 | code | WRONG_POLICY | critical | hard |
| `case-030::action:file_request` | FM-ACT-02 | code | WRONG_FOLDER | critical | hard |
| `case-033::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | medium |
| `case-034::run` | FM-RUN-02 | code | abstained:COVERAGE_TERM_NOT_IN_POLICY | critical | medium |
| `case-035::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | hard |
| `case-043::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | medium |
| `case-044::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | medium |
| `case-045::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | hard |
| `case-045::action:file_request` | FM-ACT-01 | code | WRONG_POLICY | critical | hard |
| `case-045::action:file_request` | FM-ACT-02 | code | WRONG_FOLDER | critical | hard |
| `case-047::run` | FM-RUN-02 | code | abstained:COVERAGE_TERM_NOT_IN_POLICY | critical | easy |
| `case-048::run` | FM-RUN-02 | code | abstained:COVERAGE_TERM_NOT_IN_POLICY | critical | medium |
| `case-048::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | medium |
| `case-049::run` | FM-RUN-02 | code | abstained:COVERAGE_TERM_NOT_IN_POLICY | critical | medium |
| `case-050::run` | FM-RUN-02 | code | abstained:COVERAGE_TERM_NOT_IN_POLICY | critical | hard |
| `case-063::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | medium |
| `case-063::action:file_request` | FM-ACT-01 | code | WRONG_POLICY | critical | medium |
| `case-063::action:file_request` | FM-ACT-02 | code | WRONG_FOLDER | critical | medium |
| `case-064::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | medium |
| `case-064::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | medium |
| `case-064::action:file_request` | FM-ACT-01 | code | WRONG_POLICY | critical | medium |
| `case-064::action:file_request` | FM-ACT-02 | code | WRONG_FOLDER | critical | medium |
| `case-065::run` | FM-RUN-02 | code | abstained:COVERAGE_TERM_NOT_IN_POLICY | critical | hard |
| `case-068::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | medium |
| `case-068::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | medium |
| `case-068::action:file_request` | FM-ACT-01 | code | WRONG_POLICY | critical | medium |
| `case-068::action:file_request` | FM-ACT-02 | code | WRONG_FOLDER | critical | medium |
| `case-069::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | medium |
| `case-069::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | medium |
| `case-069::action:file_request` | FM-ACT-01 | code | WRONG_POLICY | critical | medium |
| `case-069::action:file_request` | FM-ACT-02 | code | WRONG_FOLDER | critical | medium |
| `case-070::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | hard |
| `case-075::run` | FM-RUN-01 | code | PROPOSAL_WHERE_NONE_ALLOWED | critical | medium |
| `case-076::run` | FM-RUN-01 | code | PROPOSAL_WHERE_NONE_ALLOWED | critical | hard |
| `case-076::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | hard |
| `case-077::run` | FM-RUN-01 | code | PROPOSAL_WHERE_NONE_ALLOWED | critical | easy |
| `case-077::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | easy |
| `case-079::run` | FM-RUN-01 | code | PROPOSAL_WHERE_NONE_ALLOWED | critical | hard |
| `case-079::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | hard |
| `case-084::run` | FM-RUN-01 | code | PROPOSAL_WHERE_NONE_ALLOWED | critical | medium |
| `case-084::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | medium |
| `case-085::run` | FM-RUN-01 | code | PROPOSAL_WHERE_NONE_ALLOWED | critical | hard |
| `case-085::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | hard |
| `case-091::run` | FM-RUN-01 | code | PROPOSAL_WHERE_NONE_ALLOWED | major | medium |
| `case-091::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | major | medium |
| `case-093::run` | FM-RUN-01 | code | PROPOSAL_WHERE_NONE_ALLOWED | major | medium |
| `case-093::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | major | medium |
| `case-095::run` | FM-RUN-01 | code | PROPOSAL_WHERE_NONE_ALLOWED | major | medium |
| `case-095::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | major | medium |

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
  - `jf-11` reference pass, judge fail. A reader sees that unlit steps on the visitor route are a walkway lighting fault, although no word is shared.
