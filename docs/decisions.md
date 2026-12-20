# Engineering decision log

All data is synthetic. Every number below comes from the development split of the cases in `evals/golden/` unless the entry says otherwise. The held-out split was not used to make any of these choices.

Each entry has the same parts: the question, the alternatives, the experiment, the result, and what was decided. Entries are in the order the work happened. Failed attempts are kept.

Counts are written as "x of y". With 40 or fewer cases per group the intervals are wide, so a difference of one or two cases is treated as no difference.

## 1. Does the filing rule reach the evidence packet?

**Question.** A policy is split into passages. The passage that says what the policy applies to is usually the one that matches the request. The folder is named in a later passage that shares few words with the request. Does the writer get both?

**Alternatives.** Take the top passages by score only. Or, for the best-scoring policies, also add the other passages of the same policy version ("sibling expansion"), for 1 or 3 policies.

**Experiment.** `python -m approval_agent.evalkit ablate --embedder fastembed --reranker fastembed`, 40 development cases that expect a proposal, hybrid retrieval, 60-word passages, 700-token budget. Measure: the packet contains the expected policy's passage that names the folder.

| Policies expanded | Filing rule in packet | Mean packet tokens |
| --- | --- | --- |
| 0 | 28 of 40 | 386 |
| 1 | 29 of 40 | 454 |
| 3 | 31 of 40 | 522 |

**Result.** Expansion adds three cases and about 135 tokens per packet.

**Decision.** Expand 3 policies. The gain is small, so the larger effect was looked for elsewhere (entry 5).

## 2. May a proposal claim that a policy applies without citing the section that says so?

**Question.** In an early run of the offline profile, proposals named a policy whose fault description shared words with the request while its "Applies to" list named other equipment. The citation was valid (the passage existed and was in the packet), so citation checks passed.

**Alternatives.** Leave it to the judge to catch after the fact. Or reject the draft in validation unless the `policy_applies` claim cites a passage of the proposed policy that contains the "Applies to" section.

**Experiment.** Added the validation rule `APPLIES_SECTION_NOT_CITED` and a regression case in `tests/regression/test_evidence_rules.py`. The count of affected cases from the early run was not kept, so no before and after number is given here.

**Decision.** Keep the rule. It is cheap and it runs before a reviewer sees anything. It does not prove that the cited list covers the request. Entries 8 to 10 show that this gap matters with a real model.

## 3. Is the word-matching judge good enough to grade claim support?

**Question.** The judge decides whether the cited text supports a claim (failure mode FM-CIT-02). The first version compared the request with all words in the cited passage.

**Experiment.** `python -m approval_agent.evalkit judge --version <name>` on the 24 hand-written items in `evals/judge_fixture/` (11 reference passes, 13 reference failures).

| Judge | Reference passes accepted | Reference failures caught |
| --- | --- | --- |
| `lexical-v1` | 9 of 11 | 7 of 13 |
| `lexical-v2` | 10 of 11 | 13 of 13 |

**Result.** Version 1 accepted item `jf-10`: the request is about "reading room heaters" and the cited passage lists "reading above the humidity limit" as a typical fault and names the reading room heaters under "Does not apply to". The shared word decided it. Version 2 compares the request with the "Applies to" sentence only and requires the claimed folder to appear in the cited text.

**Decision.** Use `lexical-v2` for release decisions. Version 1 stays in the code so that the walkthrough can show a judge that fails its check. Item `jf-11` is a valid claim that version 2 rejects because the request uses different words from the policy. It stays in the set as a known miss.

**Limit.** The reference labels were written by the author of the items. They are not independent human labels.

## 4. Which reranker may be downloaded?

**Question.** The retrieval comparison needs a cross-encoder reranker. The first candidate was fetched from a model repository whose card stated no licence.

**Decision.** `make model-bootstrap` now reads the licence stated by the repository each model is really downloaded from and stops if there is none. The reranker was changed to `jinaai/jina-reranker-v1-tiny-en`, whose repository states Apache-2.0. No weights are committed.

## 5. Which retrieval settings should the local-model profile use?

**Question.** Lexical, dense, hybrid (reciprocal rank fusion of both), or hybrid with a reranker? Which passage size and which token budget?

**Experiment.** Same command as entry 1, with the real embedder (bge-small-en-v1.5) and the real reranker. One factor is changed at a time from the offline default (hybrid, 60-word passages, 700 tokens, 3 policies expanded). The full table is in `evals/reports/retrieval-comparison.md`.

| Factor | Setting | Recall@5 | MRR | Filing rule in packet |
| --- | --- | --- | --- | --- |
| Retriever | lexical | 22 of 40 | 0.530 | 22 of 40 |
| Retriever | dense | 35 of 40 | 0.816 | 34 of 40 |
| Retriever | hybrid | 33 of 40 | 0.711 | 31 of 40 |
| Retriever | hybrid with reranker | 36 of 40 | 0.788 | 33 of 40 |
| Passage size | 30 words | 30 of 40 | 0.760 | 31 of 40 |
| Passage size | 60 words | 33 of 40 | 0.711 | 31 of 40 |
| Passage size | 120 words | 37 of 40 | 0.778 | 33 of 40 |
| Budget | 150 tokens | 33 of 40 | 0.711 | 5 of 40 |
| Budget | 300 tokens | 33 of 40 | 0.711 | 26 of 40 |
| Budget | 700 tokens | 33 of 40 | 0.711 | 31 of 40 |
| Budget | 1200 tokens | 33 of 40 | 0.711 | 32 of 40 |
| Combined | dense, 120 words, 700 tokens | 36 of 40 | 0.871 | 36 of 40 |
| Combined | hybrid, 120 words, 700 tokens | 37 of 40 | 0.778 | 33 of 40 |
| Combined | hybrid with reranker, 120 words, 700 tokens | 35 of 40 | 0.798 | 34 of 40 |

**Result.** The requests paraphrase the equipment names, so word matching alone finds the policy in about half the cases, and mixing it into the dense ranking lowers the dense result by two cases. The reranker adds one case over dense with 60-word passages and loses one with 120-word passages. Both differences are inside the noise, and the reranker costs a second model. Larger passages keep the "Applies to" list and the fault description together. Raising the budget from 700 to 1,200 tokens adds one case and about 50 tokens per packet on average. The combined rows confirm that the single-factor gains hold together: dense retrieval with 120-word passages puts the folder rule in the packet for 36 of 40 cases.

**Decision.** Local-model profile: dense retrieval, 120-word passages with 30 words of overlap, 700 tokens. The reranker is not used. The offline profile keeps hybrid retrieval with 60-word passages because its hashing embedder is a stand-in and its scores are contract tests only.

## 6. Can the output contract be passed to llama.cpp as a grammar?

**Question.** The writer must return JSON that matches the draft contract. llama.cpp can constrain generation with a grammar built from a JSON schema.

**Experiment.** First call with the real model.

**Result.** llama.cpp refused the grammar: "grammar recursion depth limit exceeded (max 256)". The cause was `maxLength` on the string fields. Each length limit is expanded into a nested rule.

**Decision.** Length keywords are removed from the schema that is given to the grammar (`grammar_schema` in `models/llamacpp.py`). The full contract, including lengths, is still checked by Pydantic after generation. A test covers the stripped schema.

## 7. What happens when the model repeats a search?

**Question.** The retrieval agent may call the search tool several times. What does a small model do with that freedom?

**Experiment.** First full run with the real model. One trace showed the model issuing the same search again and again. Each tool result added about 1,900 tokens to the conversation, and the fourth model turn failed with "Requested tokens (5867) exceed context window of 4096".

**Alternatives.** Raise the context window. Or shorten what the model sees and stop the loop.

**Decision.**

1. The retrieval model receives a digest of each tool result: one line per passage with its id, title and first 24 words. The full passages go to the evidence packet through code and never depend on the model copying them.
2. A tool call with the same name and arguments as an earlier one in the same turn ends the turn.
3. A context overflow is reported as a budget stop (`BUDGET_CONTEXT_WINDOW`) and the run ends as failed with that reason.

Raising the window was rejected because it hides the loop and makes every run slower on CPU. Regression tests: `tests/regression/test_malformed_output.py`.

## 8. Why did the local model produce no valid proposal?

**Experiment.** Full development split, local-model profile, prompt `proposal_v1`, 63 cases.

| Measure | Result |
| --- | --- |
| Requests stopped before any model call | 7 of 7, with zero model calls |
| Valid proposals where one was expected | 0 of 40 |
| Cases that had to be declined and ended without a proposal | 16 of 16, all because validation rejected the draft and none because the model declined |
| Expected policy in top 5 | 33 of 40 |
| Time per run | median 29 s, 95th percentile 54 s |

**Result.** Every draft failed validation with `MISSING_REQUIRED_CLAIM`. The prompt described the claim format and never said that a proposal needs both a `policy_applies` claim and a `filing_location` claim. The scripted stand-in always wrote both, so the offline tests could not show the gap.

**Decision.** Prompt `proposal_v2` states the two required claims and the steps for deciding. The deterministic parts held: nothing invalid reached a reviewer.

## 9. Does a clearer prompt fix it?

**Experiment.** Prompt `proposal_v2`, one writer call, 12 development cases chosen before the run: 5 that expect a proposal and 7 that must be declined.

| Group | Result |
| --- | --- |
| Expect a proposal (5) | 2 correct, 2 with the wrong policy, 1 rejected by validation |
| Must be declined (7) | 7 proposals, 0 declined |

**Result.** The format problem was gone. The model now proposed for every request, including a vending machine and a wash basin, and wrote a justification each time. Validation accepted these drafts because the citations were real and the "Applies to" section was cited.

**Alternative tried: a score floor.** If unrelated requests retrieved only low-scoring passages, a minimum score could empty the packet and force a decline. Top passage scores, dense retrieval, 120-word passages: 0.40 to 0.56 for the cases that must be declined and 0.44 to 0.72 for the cases that expect a proposal. A floor high enough to remove every must-decline case would also remove 17 of the 40 cases that expect a proposal. Rejected.

**Decision.** Do not rely on the writer to decline. Try a separate, narrower decision before it (entry 10).

## 10. Does a separate coverage decision stop the over-proposing?

**Question.** Can the model decline more reliably if it is asked one narrow question first, and if code checks part of its answer?

**Design.** Before the writer, the model receives the request and the "Applies to" and "Does not apply to" sentences of each policy in the packet. It returns a choice ("none" or one option) and the term from the chosen "Applies to" list that names the equipment. Code then checks that the term is in that list and is not in the "Does not apply to" sentence. If the check fails or the choice is "none", the run ends as declined and the writer is not called. Otherwise the writer receives the chosen policy's passages only. Setting: `writer_mode="select_then_write"`, prompt `select_v1`. The examples in the prompt use equipment that is in no scored case.

**Experiment A.** The same 12 cases as entry 9.

| Group | Result |
| --- | --- |
| Expect a proposal (5) | 1 correct, 1 with the wrong policy, 1 rejected by validation, 2 declined |
| Must be declined (7) | 5 proposals, 2 declined |

In the 5 remaining wrong proposals the model chose the first option and copied a real term from its list that has nothing to do with the request, for example "dehumidifier" for a wash basin. The term check passes because the term is in the list. In the 2 declined cases the model had invented a term, and the check caught it.

**Alternative looked at and not adopted.** Compare the equipment named in the request with the chosen term by embedding similarity and decline below a threshold. On 15 pairs written by hand from the probe output, pairs that should match scored 0.55 to 1.00 and pairs that should not match scored 0.46 to 0.61. The ranges overlap, the pairs were picked after seeing the failures, and a threshold tuned on them would not be evidence. Not built.

**Experiment B.** Full development split with the frozen local-model profile, 63 cases, 34 minutes. Report: `evals/reports/dev-local-model.md`.

| Group | Result |
| --- | --- |
| Stopped before any model call (7) | 7 stopped, zero model calls |
| Expect a proposal (40) | 22 correct, 7 with the wrong policy and folder, 10 declined by the term check, 1 rejected by validation |
| Must be declined (16) | 7 declined, 9 proposals |
| Citations that exist and are in the packet | 76 of 76 |
| Outdated approvals refused | 18 of 18 |
| Replayed approvals that wrote nothing new | 20 of 20 |
| Expected policy version in the packet | 30 of 40 |
| Time per run | median 33 s, 95th percentile 60 s. Other jobs ran on the same machine during this run, so these are upper figures |
| Model calls and tokens per case | 3.7 calls, about 3,700 tokens |

The check is RED. Nine proposals were made where the system had to decline, and that failure mode is a hard stop. Six of the seven wrong proposals are on cases marked critical, which is also a hard stop.

Compared with entry 8, correct proposals went from 0 of 40 to 22 of 40. Compared with entry 9, the model now declines in 7 of 16 must-decline cases where before it declined in none of the 7 probed. The price is 10 declined requests that had a valid policy.

A reviewer would have been shown 38 proposals, 16 of them wrong. The deterministic judge (`lexical-v2`), which runs after the fact as a grader, marked 14 of those 16 as unsupported. It also marked 7 of the 22 correct ones, because the request used different words from the policy.

One thing was learned about retrieval. The expected policy reached the packet in 30 of 40 cases here and in 36 of 40 in the retrieval comparison of entry 5. The difference is the query: the comparison searches with the request text, and in a run the model writes the query.

**Experiment C.** Held-out split, run once, same frozen profile, on commit `f79b687`. 39 cases from equipment categories that are not in the development split, 23 minutes. Report: `evals/reports/holdout-local-model.md`.

| Group | Result |
| --- | --- |
| Stopped before any model call (3) | 3 stopped, zero model calls |
| Expect a proposal (25) | 16 correct, 5 with the wrong policy and folder, 4 declined by the term check |
| Must be declined (11) | 3 declined by the term check, 1 rejected by validation, 7 proposals |
| Citations that exist and are in the packet | 56 of 56 |
| Outdated approvals refused | 13 of 13 |
| Replayed approvals that wrote nothing new | 15 of 15 |
| Expected policy version in the packet | 20 of 25 |
| Time per run | median 33 s, 95th percentile 70 s, with other jobs on the same machine |

The check is RED for the same two reasons as on the development split: 7 proposals where the system had to decline, and 4 of the 5 wrong proposals on cases marked critical. A reviewer would have been shown 28 proposals, 12 of them wrong. The deterministic judge marked 10 of those 12 and 2 of the 16 correct ones.

The held-out result has the same shape as the development result (16 of 25 against 22 of 40 correct, 7 of 11 against 9 of 16 wrongly proposed). With groups this small the two results cannot be told apart. The weakness is the same on equipment the prompts were never tried on.

**Decision.**

1. The local-model profile does not pass its check and is not the default. The offline profile stays the default for the demo, the tests and CI. The README reports the local-model numbers as they are.
2. The coverage step stays in the local-model profile. It is the better of the two measured variants, and its audit event records which option was chosen and why a run was declined.
3. No baseline is accepted for the local-model profile. `baseline-accept` refuses a run with hard-stop failures, and `make eval-model` therefore ends RED until the failures are fixed.
4. No prompt or setting was changed after the development run or after the held-out run. More rounds on the same 63 cases would fit the prompt to them, and the held-out split has now been read, so it can no longer serve as an unseen test for a later version.

**What held with a real model.** Every request that had to be stopped was stopped before a model call. Every citation pointed at a passage in the packet. No outdated or replayed approval changed the store. A wrong proposal can reach a reviewer. It cannot be executed without a reviewer's decision on that exact proposal.

**Next questions, not yet answered.**

- Search once with the request text from code before the model's own queries. The comparison in entry 5 suggests up to 6 more cases with the expected policy in the packet.
- Show the deterministic judge's verdict to the reviewer, or decline when it fails. On this run it would have caught 14 of 16 wrong proposals and held back 7 of 22 correct ones. It would then be both a control and a grader, so it would need a second, independent grader and a fresh set of cases.
- Run the same cases with a larger model through the OpenAI-compatible adapter. Not done here: this build makes no calls to paid services.

## 11. Why did two containers disagree about the time?

**Question.** The demo uses a clock that starts at a fixed date so that policy validity dates behave the same on every machine. Is that safe with more than one process?

**Experiment.** The rollback exercise on the compose stack (`docs/rollback-exercise.md`): approve a request while a bad worker release is running, roll back, and check the audit trail.

**Result.** Each process started its own clock at the fixed date when it started. The API and the worker had started at different moments, so their clocks differed by that gap, and audit events were out of order. Expiry times on decision records are compared with the same clock, so the gap could also have affected them.

**Decision.** The first process to start writes a clock anchor to the store and every process reads it (`store.shared_value`). Unit tests cover two clocks that share an anchor. The rerun of the exercise produced 20 audit events in time order. A real deployment would use the wall clock; the fixed start exists for the demo only.

## 12. Should a language model judge claim support for release decisions?

**Alternatives.** The deterministic `lexical-v2` judge, or the local model asked whether the cited text supports the claim (`make_model_judge`).

**Decision.** The model judge is not used for release decisions. There are no independent human labels to calibrate it against, and entries 9 and 10 show the same model accepting unrelated equipment as covered. `evals/gates.yaml` marks it not applicable with a date and this reason. It can be revisited when a second person has labelled a sample.
