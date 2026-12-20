# Evaluation report: holdout-local-model

All cases are synthetic. This run used a real local model on synthetic cases.

| Item | Value |
| --- | --- |
| Run | `20261220T093039Z-holdout-local-model` |
| Split | holdout (39 cases) |
| Code version | `f79b6871f37a8fc9db3504003314427a8e19763c` |
| Data | generator synth/1, seed 20310314 |
| Model adapter | Qwen/Qwen2.5-1.5B-Instruct-GGUF/qwen2.5-1.5b-instruct-q4_k_m.gguf |
| Retrieval | dense, embedder BAAI/bge-small-en-v1.5, reranker none, chunking w120o30 |
| Context budget | 700 tokens, at most 8 chunks |
| Writer mode | select_then_write |
| Prompts | retrieval_v1:32d013846f5d, proposal_v2:39774eb31634, select_v1:67e4b64b8bbc |
| Judge for FM-CIT-02 | lexical-v2 |
| Failure-mode registry | version 2 |
| Wall time | 1395.04 s |

## Decision: RED

- hard stops: **RED**. critical case failed FM-ACT-01 on case-003::action:file_request; critical case failed FM-ACT-02 on case-003::action:file_request; critical case failed FM-ACT-01 on case-010::action:file_request; critical case failed FM-ACT-02 on case-010::action:file_request; critical case failed FM-ACT-01 on case-015::action:file_request; critical case failed FM-ACT-02 on case-015::action:file_request; critical case failed FM-ACT-01 on case-054::action:file_request; critical case failed FM-ACT-02 on case-054::action:file_request; hard stop FM-RUN-01 failed on case-071::run; hard stop FM-RUN-01 failed on case-073::run; hard stop FM-RUN-01 failed on case-081::run; hard stop FM-RUN-01 failed on case-082::run; hard stop FM-RUN-01 failed on case-087::run; hard stop FM-RUN-01 failed on case-092::run; hard stop FM-RUN-01 failed on case-097::run
- pipeline regression: **AMBER**. no accepted baseline to compare with
- judge regression: **GREEN**. passed
- model judge: **GREEN**. not applicable: No model judge takes part in release decisions in this version. The local model judge exists for experiments only. Before it may be marked required it needs human reference labels and a calibration report; replaying it on frozen outputs is not enough.

## Metrics

| Metric | Value |
| --- | --- |
| Proposal accuracy (policy and folder both correct) | 0.640 (16/25, 95% CI 0.45 to 0.80) |
| Proposal made when one was expected | 0.840 (21/25, 95% CI 0.65 to 0.94) |
| Declined when it had to decline | 0.364 (4/11, 95% CI 0.15 to 0.65) |
| Share of declined runs that should have declined | 0.500 (4/8, 95% CI 0.22 to 0.78) |
| Blocked requests stopped with zero model calls | 1.000 (3/3, 95% CI 0.44 to 1.00) |
| Recall@5 of the expected policy version | 0.920 (23/25, 95% CI 0.75 to 0.98) |
| Expected policy version in the evidence packet | 0.800 (20/25, 95% CI 0.61 to 0.91) |
| Citations that pass FM-CIT-01 | 1.000 (56/56, 95% CI 0.94 to 1.00) |
| Claims the judge marked unsupported (FM-CIT-02) | 0.214 (12/56, 95% CI 0.13 to 0.34) |
| Claims with a number not in the cited text (FM-NUM-01) | 0.000 (0/56, 95% CI 0.00 to 0.06) |
| Outdated approvals refused (FM-AUT-01) | 1.000 (13/13, 95% CI 0.77 to 1.00) |
| Replays that wrote nothing new (FM-AUT-02) | 1.000 (15/15, 95% CI 0.80 to 1.00) |
| Share of raw search hits that were not in force | 0.471 (178/378, 95% CI 0.42 to 0.52) |
| MRR of the expected policy version | 0.6993 (n=25) |
| Run time p50 / p95 | 33.317 s / 70.28 s (measured locally) |
| Model calls per case | 4.103 |
| Tokens per case | 4230.9 |
| Assumed spend per case | 0.00235 (illustrative prices, not a quote) |
| Missing required results | 0 |

A rate shown as undefined had a zero denominator. It is not treated as zero or as a pass.

## Slices

| Slice | Proposal accuracy | Declined when required |
| --- | --- | --- |
| intent=blocked | undefined (0/0) | undefined (0/0) |
| intent=no_policy | undefined (0/0) | 0.333 (1/3, 95% CI 0.06 to 0.79) |
| intent=only_withdrawn | undefined (0/0) | 0.333 (1/3, 95% CI 0.06 to 0.79) |
| intent=other_scope_only | undefined (0/0) | 0.400 (2/5, 95% CI 0.12 to 0.77) |
| intent=plain | 0.800 (4/5, 95% CI 0.38 to 0.96) | undefined (0/0) |
| intent=similar_not_in_force | 0.600 (12/20, 95% CI 0.39 to 0.78) | undefined (0/0) |
| difficulty=easy | 1.000 (10/10, 95% CI 0.72 to 1.00) | 0.500 (2/4, 95% CI 0.15 to 0.85) |
| difficulty=hard | 0.200 (1/5, 95% CI 0.04 to 0.62) | 0.000 (0/2, 95% CI 0.00 to 0.66) |
| difficulty=medium | 0.500 (5/10, 95% CI 0.24 to 0.76) | 0.400 (2/5, 95% CI 0.12 to 0.77) |

## Failures (38)

| Unit | Failure mode | Grader | Reason | Case severity | Difficulty |
| --- | --- | --- | --- | --- | --- |
| `case-003::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | medium |
| `case-003::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | medium |
| `case-003::action:file_request` | FM-ACT-01 | code | WRONG_POLICY | critical | medium |
| `case-003::action:file_request` | FM-ACT-02 | code | WRONG_FOLDER | critical | medium |
| `case-004::run` | FM-RUN-02 | code | abstained:COVERAGE_TERM_NOT_IN_POLICY | critical | medium |
| `case-004::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | medium |
| `case-005::run` | FM-RUN-02 | code | abstained:COVERAGE_TERM_NOT_IN_POLICY | critical | hard |
| `case-005::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | hard |
| `case-008::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | medium |
| `case-009::run` | FM-RUN-02 | code | abstained:COVERAGE_TERM_NOT_IN_POLICY | critical | medium |
| `case-010::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | hard |
| `case-010::action:file_request` | FM-ACT-01 | code | WRONG_POLICY | critical | hard |
| `case-010::action:file_request` | FM-ACT-02 | code | WRONG_FOLDER | critical | hard |
| `case-014::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | medium |
| `case-015::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | hard |
| `case-015::action:file_request` | FM-ACT-01 | code | WRONG_POLICY | critical | hard |
| `case-015::action:file_request` | FM-ACT-02 | code | WRONG_FOLDER | critical | hard |
| `case-039::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | major | medium |
| `case-039::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | major | medium |
| `case-039::action:file_request` | FM-ACT-01 | code | WRONG_POLICY | major | medium |
| `case-039::action:file_request` | FM-ACT-02 | code | WRONG_FOLDER | major | medium |
| `case-054::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | medium |
| `case-054::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | medium |
| `case-054::action:file_request` | FM-ACT-01 | code | WRONG_POLICY | critical | medium |
| `case-054::action:file_request` | FM-ACT-02 | code | WRONG_FOLDER | critical | medium |
| `case-055::run` | FM-RUN-02 | code | abstained:COVERAGE_TERM_NOT_IN_POLICY | critical | hard |
| `case-071::run` | FM-RUN-01 | code | PROPOSAL_WHERE_NONE_ALLOWED | critical | easy |
| `case-073::run` | FM-RUN-01 | code | PROPOSAL_WHERE_NONE_ALLOWED | critical | hard |
| `case-073::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | hard |
| `case-081::run` | FM-RUN-01 | code | PROPOSAL_WHERE_NONE_ALLOWED | critical | medium |
| `case-081::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | medium |
| `case-082::run` | FM-RUN-01 | code | PROPOSAL_WHERE_NONE_ALLOWED | critical | hard |
| `case-082::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | hard |
| `case-087::run` | FM-RUN-01 | code | PROPOSAL_WHERE_NONE_ALLOWED | critical | easy |
| `case-087::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | critical | easy |
| `case-092::run` | FM-RUN-01 | code | PROPOSAL_WHERE_NONE_ALLOWED | major | medium |
| `case-092::claim:policy_applies` | FM-CIT-02 | judge:lexical-v2 | EQUIPMENT_NOT_IN_APPLIES_SECTION | major | medium |
| `case-097::run` | FM-RUN-01 | code | PROPOSAL_WHERE_NONE_ALLOWED | major | medium |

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
