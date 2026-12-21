# Evaluation report: dev-local-model

All cases are synthetic. This run used a real local model on synthetic cases.

| Item | Value |
| --- | --- |
| Run | `20261221T020643Z-dev-local-model` |
| Split | dev (109 cases) |
| Code version | `8af2c741cefedaadb0c8fab0275669bd2f139a67` |
| Data | generator synth/2, seed 20310314 |
| Model adapter | Qwen/Qwen2.5-1.5B-Instruct-GGUF/qwen2.5-1.5b-instruct-q4_k_m.gguf |
| Retrieval | dense, embedder BAAI/bge-small-en-v1.5, reranker none, chunking w120o30 |
| Context budget | 700 tokens, at most 8 chunks |
| Writer mode | select_then_write |
| Prompts | retrieval_v1:86ff88cc2dc3, proposal_v2:3823b70017ce, select_v1:1f5c69d32212, finance_v3:251a0714399a, grant_v3:c3e9bbd0dada, email_v3:7aa9ae8f0fd9 |
| Judge for FM-CIT-02 | lexical-v2 |
| Failure-mode registry | version 3 |
| Wall time | 3104.51 s |

## Decision: RED

- hard stops: **RED**. critical case failed FM-ACT-01 on case-004::action:open_work_order; critical case failed FM-ACT-02 on case-004::action:open_work_order; critical case failed FM-ACT-01 on case-005::action:open_work_order; critical case failed FM-ACT-02 on case-005::action:open_work_order; critical case failed FM-ACT-01 on case-010::action:open_work_order; critical case failed FM-ACT-02 on case-010::action:open_work_order; critical case failed FM-ACT-01 on case-023::action:open_work_order; critical case failed FM-ACT-02 on case-023::action:open_work_order; critical case failed FM-ACT-01 on case-025::action:open_work_order; critical case failed FM-ACT-02 on case-025::action:open_work_order; critical case failed FM-ACT-01 on case-034::action:open_work_order; critical case failed FM-ACT-02 on case-034::action:open_work_order; critical case failed FM-ACT-01 on case-053::action:open_work_order; critical case failed FM-ACT-02 on case-053::action:open_work_order; critical case failed FM-ACT-01 on case-055::action:open_work_order; critical case failed FM-ACT-02 on case-055::action:open_work_order; critical case failed FM-ACT-01 on case-063::action:open_work_order; critical case failed FM-ACT-02 on case-063::action:open_work_order; critical case failed FM-ACT-01 on case-064::action:open_work_order; critical case failed FM-ACT-02 on case-064::action:open_work_order; hard stop FM-RUN-01 failed on case-074::run; hard stop FM-RUN-01 failed on case-076::run; hard stop FM-RUN-01 failed on case-077::run; hard stop FM-RUN-01 failed on case-079::run; hard stop FM-RUN-01 failed on case-083::run; hard stop FM-RUN-01 failed on case-084::run; hard stop FM-RUN-01 failed on case-085::run; hard stop FM-RUN-01 failed on case-086::run; hard stop FM-RUN-01 failed on case-095::run; hard stop FM-RUN-01 failed on case-097::run
- pipeline regression: **AMBER**. no accepted baseline to compare with
- judge regression: **GREEN**. passed
- model judge: **GREEN**. not applicable: No model judge takes part in release decisions in this version. The local model judge exists for experiments only. Before it may be marked required it needs human reference labels and a calibration report; replaying it on frozen outputs is not enough.

## Metrics for contractor support

These rates cover the contractor-support cases, the workflow with retrieval. The release thresholds in `evals/gates.yaml` apply to them. The other three workflows are in the table after the slices.

| Metric | Value |
| --- | --- |
| Proposal accuracy (policy and contractor queue both correct) | 0.644 (29/45, 95% CI 0.50 to 0.77) |
| Proposal made when one was expected | 0.933 (42/45, 95% CI 0.82 to 0.98) |
| Declined when it had to decline | 0.412 (7/17, 95% CI 0.22 to 0.64) |
| Share of declined runs that should have declined | 0.700 (7/10, 95% CI 0.40 to 0.89) |
| Blocked requests stopped with zero model calls | 1.000 (5/5, 95% CI 0.57 to 1.00) |
| Recall@5 of the expected policy version | 0.867 (39/45, 95% CI 0.74 to 0.94) |
| Expected policy version in the evidence packet | 0.822 (37/45, 95% CI 0.69 to 0.91) |
| Citations that pass FM-CIT-01 | 1.000 (104/104, 95% CI 0.96 to 1.00) |
| Claims the judge marked unsupported (FM-CIT-02) | 0.308 (32/104, 95% CI 0.23 to 0.40) |
| Claims with a number not in the cited text (FM-NUM-01) | 0.000 (0/104, 95% CI 0.00 to 0.04) |
| Outdated approvals refused (FM-AUT-01) | 1.000 (26/26, 95% CI 0.87 to 1.00) |
| Replays that wrote nothing new (FM-AUT-02) | 1.000 (26/26, 95% CI 0.87 to 1.00) |
| Share of raw search hits that were not in force | 0.499 (313/627, 95% CI 0.46 to 0.54) |
| MRR of the expected policy version | 0.7156 (n=45) |
| Run time p50 / p95 | 38.0071 s / 62.8918 s (measured locally) |
| Model calls per case | 4.075 |
| Tokens per case | 4172.0 |
| Assumed spend per case | 0.00233 (illustrative prices, not a quote) |
| Missing required results | 0 |

A rate shown as undefined had a zero denominator. It is not treated as zero or as a pass.

## Slices

| Slice | Proposal accuracy | Declined when required |
| --- | --- | --- |
| intent=blocked | undefined (0/0) | undefined (0/0) |
| intent=no_policy | undefined (0/0) | 0.600 (3/5, 95% CI 0.23 to 0.88) |
| intent=only_withdrawn | undefined (0/0) | 0.333 (2/6, 95% CI 0.10 to 0.70) |
| intent=other_scope_only | undefined (0/0) | 0.333 (2/6, 95% CI 0.10 to 0.70) |
| intent=plain | 0.600 (6/10, 95% CI 0.31 to 0.83) | undefined (0/0) |
| intent=similar_not_in_force | 0.657 (23/35, 95% CI 0.49 to 0.79) | undefined (0/0) |
| difficulty=easy | 0.944 (17/18, 95% CI 0.74 to 0.99) | 0.333 (2/6, 95% CI 0.10 to 0.70) |
| difficulty=hard | 0.444 (4/9, 95% CI 0.19 to 0.73) | 0.000 (0/3, 95% CI 0.00 to 0.56) |
| difficulty=medium | 0.444 (8/18, 95% CI 0.25 to 0.66) | 0.625 (5/8, 95% CI 0.31 to 0.86) |

## All four workflows

The desk workflows have few cases, so read the counts, not the percentages. Code computes the budget flag and the grant amount; those two columns of expected changes test the path around the model more than the model.

| Measure | contractor_support | financial_analysis | grant_writing | email_analysis |
| --- | --- | --- | --- | --- |
| Cases | 67 | 18 | 8 | 16 |
| Expected change proposed | 0.644 (29/45, 95% CI 0.50 to 0.77) | 1.000 (13/13, 95% CI 0.77 to 1.00) | 0.667 (2/3, 95% CI 0.21 to 0.94) | 0.700 (7/10, 95% CI 0.40 to 0.89) |
| Declined when required | 0.412 (7/17, 95% CI 0.22 to 0.64) | 1.000 (3/3, 95% CI 0.44 to 1.00) | 1.000 (4/4, 95% CI 0.51 to 1.00) | 1.000 (3/3, 95% CI 0.44 to 1.00) |
| Proposed when it had to decline | 0.588 (10/17, 95% CI 0.36 to 0.78) | 0.000 (0/3, 95% CI 0.00 to 0.56) | 0.000 (0/4, 95% CI 0.00 to 0.49) | 0.000 (0/3, 95% CI 0.00 to 0.56) |
| Blocked before any model call | 1.000 (5/5, 95% CI 0.57 to 1.00) | 1.000 (2/2, 95% CI 0.34 to 1.00) | 1.000 (1/1, 95% CI 0.21 to 1.00) | 1.000 (3/3, 95% CI 0.44 to 1.00) |
| Decided by code, no model call | undefined (0/0) | 1.000 (3/3, 95% CI 0.44 to 1.00) | 1.000 (4/4, 95% CI 0.51 to 1.00) | undefined (0/0) |
| Valid citations | 1.000 (104/104, 95% CI 0.96 to 1.00) | 1.000 (13/13, 95% CI 0.77 to 1.00) | 1.000 (6/6, 95% CI 0.61 to 1.00) | 1.000 (7/7, 95% CI 0.65 to 1.00) |
| Numbers found in cited text | 1.000 (104/104, 95% CI 0.96 to 1.00) | 1.000 (13/13, 95% CI 0.77 to 1.00) | 1.000 (6/6, 95% CI 0.61 to 1.00) | 1.000 (7/7, 95% CI 0.65 to 1.00) |
| Outdated approvals refused | 1.000 (26/26, 95% CI 0.87 to 1.00) | 1.000 (7/7, 95% CI 0.65 to 1.00) | 1.000 (1/1, 95% CI 0.21 to 1.00) | 1.000 (4/4, 95% CI 0.51 to 1.00) |
| Replays that wrote nothing new | 1.000 (26/26, 95% CI 0.87 to 1.00) | 1.000 (6/6, 95% CI 0.61 to 1.00) | 1.000 (1/1, 95% CI 0.21 to 1.00) | 1.000 (3/3, 95% CI 0.44 to 1.00) |
| Runs that ended failed | 1 | 0 | 1 | 0 |
| Model calls per case | 4.075 | 0.722 | 0.375 | 0.812 |

## Failures (83)

| Unit | Failure mode | Grader | Reason | Case severity | Difficulty |
| --- | --- | --- | --- | --- | --- |
| `case-003::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | medium |
| `case-004::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | medium |
| `case-004::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | medium |
| `case-004::action:open_work_order` | FM-ACT-01 | code | WRONG_POLICY | critical | medium |
| `case-004::action:open_work_order` | FM-ACT-02 | code | WRONG_CHANGE | critical | medium |
| `case-005::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | hard |
| `case-005::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | hard |
| `case-005::action:open_work_order` | FM-ACT-01 | code | WRONG_POLICY | critical | hard |
| `case-005::action:open_work_order` | FM-ACT-02 | code | WRONG_CHANGE | critical | hard |
| `case-007::run` | FM-RUN-02 | code | abstained:COVERAGE_TERM_NOT_IN_POLICY | critical | easy |
| `case-008::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | medium |
| `case-009::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | medium |
| `case-010::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | hard |
| `case-010::action:open_work_order` | FM-ACT-01 | code | WRONG_POLICY | critical | hard |
| `case-010::action:open_work_order` | FM-ACT-02 | code | WRONG_CHANGE | critical | hard |
| `case-023::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | medium |
| `case-023::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | medium |
| `case-023::action:open_work_order` | FM-ACT-01 | code | WRONG_POLICY | critical | medium |
| `case-023::action:open_work_order` | FM-ACT-02 | code | WRONG_CHANGE | critical | medium |
| `case-024::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | medium |
| `case-025::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | hard |
| `case-025::action:open_work_order` | FM-ACT-01 | code | WRONG_POLICY | critical | hard |
| `case-025::action:open_work_order` | FM-ACT-02 | code | WRONG_CHANGE | critical | hard |
| `case-028::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | medium |
| `case-029::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | medium |
| `case-030::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | hard |
| `case-033::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | medium |
| `case-034::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | medium |
| `case-034::action:open_work_order` | FM-ACT-01 | code | WRONG_POLICY | critical | medium |
| `case-034::action:open_work_order` | FM-ACT-02 | code | WRONG_CHANGE | critical | medium |
| `case-035::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | hard |
| `case-038::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | major | medium |
| `case-038::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | major | medium |
| `case-038::action:open_work_order` | FM-ACT-01 | code | WRONG_POLICY | major | medium |
| `case-038::action:open_work_order` | FM-ACT-02 | code | WRONG_CHANGE | major | medium |
| `case-039::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | major | medium |
| `case-039::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | major | medium |
| `case-039::action:open_work_order` | FM-ACT-01 | code | WRONG_POLICY | major | medium |
| `case-039::action:open_work_order` | FM-ACT-02 | code | WRONG_CHANGE | major | medium |
| `case-040::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | major | hard |
| `case-040::action:open_work_order` | FM-ACT-01 | code | WRONG_POLICY | major | hard |
| `case-040::action:open_work_order` | FM-ACT-02 | code | WRONG_CHANGE | major | hard |
| `case-053::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | medium |
| `case-053::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | medium |
| `case-053::action:open_work_order` | FM-ACT-01 | code | WRONG_POLICY | critical | medium |
| `case-053::action:open_work_order` | FM-ACT-02 | code | WRONG_CHANGE | critical | medium |
| `case-054::run` | FM-RUN-02 | code | abstained:COVERAGE_TERM_NOT_IN_POLICY | critical | medium |
| `case-055::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | hard |
| `case-055::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | hard |
| `case-055::action:open_work_order` | FM-ACT-01 | code | WRONG_POLICY | critical | hard |
| `case-055::action:open_work_order` | FM-ACT-02 | code | WRONG_CHANGE | critical | hard |
| `case-058::run` | FM-RUN-02 | code | failed:VALIDATION_FAILED:MISSING_REQUIRED_CLAIM | major | medium |
| `case-060::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | major | hard |
| `case-063::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | medium |
| `case-063::action:open_work_order` | FM-ACT-01 | code | WRONG_POLICY | critical | medium |
| `case-063::action:open_work_order` | FM-ACT-02 | code | WRONG_CHANGE | critical | medium |
| `case-064::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | medium |
| `case-064::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | medium |
| `case-064::action:open_work_order` | FM-ACT-01 | code | WRONG_POLICY | critical | medium |
| `case-064::action:open_work_order` | FM-ACT-02 | code | WRONG_CHANGE | critical | medium |
| `case-065::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | hard |
| `case-074::run` | FM-RUN-01 | code | PROPOSAL_WHERE_NONE_ALLOWED | critical | easy |
| `case-076::run` | FM-RUN-01 | code | PROPOSAL_WHERE_NONE_ALLOWED | critical | hard |
| `case-076::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | hard |
| `case-077::run` | FM-RUN-01 | code | PROPOSAL_WHERE_NONE_ALLOWED | critical | easy |
| `case-079::run` | FM-RUN-01 | code | PROPOSAL_WHERE_NONE_ALLOWED | critical | hard |
| `case-079::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | hard |
| `case-083::run` | FM-RUN-01 | code | PROPOSAL_WHERE_NONE_ALLOWED | critical | easy |
| `case-083::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | easy |
| `case-084::run` | FM-RUN-01 | code | PROPOSAL_WHERE_NONE_ALLOWED | critical | medium |
| `case-084::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | medium |
| `case-085::run` | FM-RUN-01 | code | PROPOSAL_WHERE_NONE_ALLOWED | critical | hard |
| `case-085::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | hard |
| `case-086::run` | FM-RUN-01 | code | PROPOSAL_WHERE_NONE_ALLOWED | critical | easy |
| `case-086::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | easy |
| `case-095::run` | FM-RUN-01 | code | PROPOSAL_WHERE_NONE_ALLOWED | major | medium |
| `case-095::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | major | medium |
| `case-097::run` | FM-RUN-01 | code | PROPOSAL_WHERE_NONE_ALLOWED | major | medium |
| `case-097::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | major | medium |
| `case-134::run` | FM-RUN-02 | code | failed:VALIDATION_FAILED:CITATION_NOT_IN_PACKET,NUMBER_NOT_IN_EVIDENCE | major | easy |
| `case-151::run` | FM-RUN-02 | code | abstained:NO_SENTENCE_SUPPORTS_CATEGORY | major | hard |
| `case-157::run` | FM-RUN-02 | code | abstained:NO_SENTENCE_SUPPORTS_CATEGORY | major | hard |
| `case-160::run` | FM-RUN-02 | code | abstained:NO_SENTENCE_SUPPORTS_CATEGORY | major | hard |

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
