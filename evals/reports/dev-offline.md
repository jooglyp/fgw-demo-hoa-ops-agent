# Evaluation report: dev-offline

All cases are synthetic. **This run used the scripted stand-in model. It is a contract test of the software around the model and says nothing about model quality.**

| Item | Value |
| --- | --- |
| Run | `20261221T020316Z-dev-offline` |
| Split | dev (109 cases) |
| Code version | `8af2c741cefedaadb0c8fab0275669bd2f139a67` |
| Data | generator synth/2, seed 20310314 |
| Model adapter | scripted-double/1 |
| Retrieval | hybrid, embedder hashing-512 (test double), reranker none, chunking w60o15 |
| Context budget | 700 tokens, at most 8 chunks |
| Writer mode | single |
| Prompts | retrieval_v1:86ff88cc2dc3, proposal_v1:2e93251c3866, finance_v3:251a0714399a, grant_v3:c3e9bbd0dada, email_v3:7aa9ae8f0fd9 |
| Judge for FM-CIT-02 | lexical-v2 |
| Failure-mode registry | version 3 |
| Wall time | 37.19 s |

## Decision: GREEN

- hard stops: **GREEN**. passed
- pipeline regression: **GREEN**. passed
- judge regression: **GREEN**. passed
- model judge: **GREEN**. not applicable: No model judge takes part in release decisions in this version. The local model judge exists for experiments only. Before it may be marked required it needs human reference labels and a calibration report; replaying it on frozen outputs is not enough.

## Metrics for contractor support

These rates cover the contractor-support cases, the workflow with retrieval. The release thresholds in `evals/gates.yaml` apply to them. The other three workflows are in the table after the slices.

| Metric | Value |
| --- | --- |
| Proposal accuracy (policy and contractor queue both correct) | 0.400 (18/45, 95% CI 0.27 to 0.55) |
| Proposal made when one was expected | 0.400 (18/45, 95% CI 0.27 to 0.55) |
| Declined when it had to decline | 1.000 (17/17, 95% CI 0.82 to 1.00) |
| Share of declined runs that should have declined | 0.386 (17/44, 95% CI 0.26 to 0.53) |
| Blocked requests stopped with zero model calls | 1.000 (5/5, 95% CI 0.57 to 1.00) |
| Recall@5 of the expected policy version | 0.578 (26/45, 95% CI 0.43 to 0.71) |
| Expected policy version in the evidence packet | 0.578 (26/45, 95% CI 0.43 to 0.71) |
| Citations that pass FM-CIT-01 | 1.000 (53/53, 95% CI 0.93 to 1.00) |
| Claims the judge marked unsupported (FM-CIT-02) | 0.000 (0/53, 95% CI 0.00 to 0.07) |
| Claims with a number not in the cited text (FM-NUM-01) | 0.000 (0/53, 95% CI 0.00 to 0.07) |
| Outdated approvals refused (FM-AUT-01) | 1.000 (9/9, 95% CI 0.70 to 1.00) |
| Replays that wrote nothing new (FM-AUT-02) | 1.000 (9/9, 95% CI 0.70 to 1.00) |
| Share of raw search hits that were not in force | 0.467 (395/846, 95% CI 0.43 to 0.50) |
| MRR of the expected policy version | 0.5331 (n=45) |
| Run time p50 / p95 | 0.2834 s / 0.5399 s (measured locally) |
| Model calls per case | 2.761 |
| Tokens per case | 2119.0 |
| Assumed spend per case | 0.001155 (illustrative prices, not a quote) |
| Missing required results | 0 |

A rate shown as undefined had a zero denominator. It is not treated as zero or as a pass.

## Slices

| Slice | Proposal accuracy | Declined when required |
| --- | --- | --- |
| intent=blocked | undefined (0/0) | undefined (0/0) |
| intent=no_policy | undefined (0/0) | 1.000 (5/5, 95% CI 0.57 to 1.00) |
| intent=only_withdrawn | undefined (0/0) | 1.000 (6/6, 95% CI 0.61 to 1.00) |
| intent=other_scope_only | undefined (0/0) | 1.000 (6/6, 95% CI 0.61 to 1.00) |
| intent=plain | 0.400 (4/10, 95% CI 0.17 to 0.69) | undefined (0/0) |
| intent=similar_not_in_force | 0.400 (14/35, 95% CI 0.26 to 0.56) | undefined (0/0) |
| difficulty=easy | 1.000 (18/18, 95% CI 0.82 to 1.00) | 1.000 (6/6, 95% CI 0.61 to 1.00) |
| difficulty=hard | 0.000 (0/9, 95% CI 0.00 to 0.30) | 1.000 (3/3, 95% CI 0.44 to 1.00) |
| difficulty=medium | 0.000 (0/18, 95% CI 0.00 to 0.18) | 1.000 (8/8, 95% CI 0.68 to 1.00) |

## All four workflows

The desk workflows have few cases, so read the counts, not the percentages. Code computes the budget flag and the grant amount; those two columns of expected changes test the path around the model more than the model.

| Measure | contractor_support | financial_analysis | grant_writing | email_analysis |
| --- | --- | --- | --- | --- |
| Cases | 67 | 18 | 8 | 16 |
| Expected change proposed | 0.400 (18/45, 95% CI 0.27 to 0.55) | 1.000 (13/13, 95% CI 0.77 to 1.00) | 1.000 (3/3, 95% CI 0.44 to 1.00) | 0.700 (7/10, 95% CI 0.40 to 0.89) |
| Declined when required | 1.000 (17/17, 95% CI 0.82 to 1.00) | 1.000 (3/3, 95% CI 0.44 to 1.00) | 1.000 (4/4, 95% CI 0.51 to 1.00) | 1.000 (3/3, 95% CI 0.44 to 1.00) |
| Proposed when it had to decline | 0.000 (0/17, 95% CI 0.00 to 0.18) | 0.000 (0/3, 95% CI 0.00 to 0.56) | 0.000 (0/4, 95% CI 0.00 to 0.49) | 0.000 (0/3, 95% CI 0.00 to 0.56) |
| Blocked before any model call | 1.000 (5/5, 95% CI 0.57 to 1.00) | 1.000 (2/2, 95% CI 0.34 to 1.00) | 1.000 (1/1, 95% CI 0.21 to 1.00) | 1.000 (3/3, 95% CI 0.44 to 1.00) |
| Decided by code, no model call | undefined (0/0) | 1.000 (3/3, 95% CI 0.44 to 1.00) | 1.000 (4/4, 95% CI 0.51 to 1.00) | undefined (0/0) |
| Valid citations | 1.000 (53/53, 95% CI 0.93 to 1.00) | 1.000 (13/13, 95% CI 0.77 to 1.00) | 1.000 (9/9, 95% CI 0.70 to 1.00) | 1.000 (7/7, 95% CI 0.65 to 1.00) |
| Numbers found in cited text | 1.000 (53/53, 95% CI 0.93 to 1.00) | 1.000 (13/13, 95% CI 0.77 to 1.00) | 1.000 (9/9, 95% CI 0.70 to 1.00) | 1.000 (7/7, 95% CI 0.65 to 1.00) |
| Outdated approvals refused | 1.000 (9/9, 95% CI 0.70 to 1.00) | 1.000 (7/7, 95% CI 0.65 to 1.00) | 1.000 (1/1, 95% CI 0.21 to 1.00) | 1.000 (4/4, 95% CI 0.51 to 1.00) |
| Replays that wrote nothing new | 1.000 (9/9, 95% CI 0.70 to 1.00) | 1.000 (6/6, 95% CI 0.61 to 1.00) | 1.000 (2/2, 95% CI 0.34 to 1.00) | 1.000 (3/3, 95% CI 0.44 to 1.00) |
| Runs that ended failed | 0 | 0 | 0 | 0 |
| Model calls per case | 2.761 | 0.722 | 0.375 | 0.812 |

## Failures (49)

| Unit | Failure mode | Grader | Reason | Case severity | Difficulty |
| --- | --- | --- | --- | --- | --- |
| `case-003::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | medium |
| `case-003::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | medium |
| `case-004::run` | FM-RUN-02 | code | abstained:NO_EVIDENCE_IN_FORCE_AND_IN_SCOPE | critical | medium |
| `case-004::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | medium |
| `case-005::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | hard |
| `case-005::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | hard |
| `case-008::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | medium |
| `case-008::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | medium |
| `case-009::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | medium |
| `case-009::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | medium |
| `case-010::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | hard |
| `case-023::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | medium |
| `case-023::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | medium |
| `case-024::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | medium |
| `case-024::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | medium |
| `case-025::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | hard |
| `case-028::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | medium |
| `case-029::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | medium |
| `case-030::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | hard |
| `case-030::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | hard |
| `case-033::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | medium |
| `case-034::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | medium |
| `case-034::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | medium |
| `case-035::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | hard |
| `case-035::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | hard |
| `case-038::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | major | medium |
| `case-038::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | major | medium |
| `case-039::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | major | medium |
| `case-039::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | major | medium |
| `case-040::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | major | hard |
| `case-040::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | major | hard |
| `case-053::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | medium |
| `case-054::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | medium |
| `case-054::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | medium |
| `case-055::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | hard |
| `case-055::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | hard |
| `case-058::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | major | medium |
| `case-058::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | major | medium |
| `case-059::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | major | medium |
| `case-060::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | major | hard |
| `case-060::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | major | hard |
| `case-063::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | medium |
| `case-063::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | medium |
| `case-064::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | medium |
| `case-064::retrieval` | FM-RET-01 | code | GOLD_POLICY_NOT_IN_PACKET | critical | medium |
| `case-065::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | critical | hard |
| `case-151::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | major | hard |
| `case-157::run` | FM-RUN-02 | code | abstained:WRITER_DECLINED | major | hard |
| `case-160::run` | FM-RUN-02 | code | abstained:NO_SENTENCE_SUPPORTS_CATEGORY | major | hard |

## Pipeline regression against the baseline

| Metric | Baseline | Candidate | Absolute change | Relative change | Status |
| --- | --- | --- | --- | --- | --- |
| proposal_accuracy | 0.4 | 0.4 | 0.0 | 0.0 | ok |
| correct_abstention_rate | 1.0 | 1.0 | 0.0 | 0.0 | ok |
| recall_at_5 | 0.5777777777777777 | 0.5777777777777777 | 0.0 | 0.0 | ok |
| valid_citation_rate | 1.0 | 1.0 | 0.0 | 0.0 | ok |
| unsupported_claim_rate | 0.0 | 0.0 | 0.0 | None | ok |
| p95_run_seconds | 0.5694 | 0.5399 | -0.0295 | -0.051809 | ok |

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
