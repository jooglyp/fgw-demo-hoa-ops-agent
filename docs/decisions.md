# Engineering decision log

All data is synthetic. Each entry has the same parts: the question, the alternatives, the experiment, the result, and what was decided. Entries are in the order the work happened. Failed attempts are kept.

**Two corpora.** Entries 1 to 12 were measured on the first corpus of this repository: 107 repair-request cases, 63 of them in the development split, with a different invented vocabulary. That corpus called the destination of a request a "folder" and the thing a policy covers "equipment". In entry 13 the corpus was regenerated with new wording and a new split, and three more workflows were added. The first corpus is in the Git history up to commit `2ef64a8`. Entries 1 to 12 keep their first-corpus numbers and say so. What was measured again on the second corpus is in entries 14 and 18, and those are the numbers the README reports.

Every number comes from a development split unless the entry says otherwise. No held-out split was used to make any of these choices.

Counts are written as "x of y". With 45 or fewer cases per group the intervals are wide, so a difference of one or two cases is treated as no difference.

## 1. Does the filing rule reach the evidence packet?

**Question.** A policy is split into passages. The passage that says what the policy applies to is usually the one that matches the request. The folder is named in a later passage that shares few words with the request. Does the writer get both?

**Alternatives.** Take the top passages by score only. Or, for the best-scoring policies, also add the other passages of the same policy version ("sibling expansion"), for 1 or 3 policies.

**Experiment.** First corpus. `python -m hoa_ops_agent.evalkit ablate --embedder fastembed --reranker fastembed`, 40 development cases that expect a proposal, hybrid retrieval, 60-word passages, 700-token budget. Measure: the packet contains the expected policy's passage that names the folder.

| Policies expanded | Filing rule in packet | Mean packet tokens |
| --- | --- | --- |
| 0 | 28 of 40 | 386 |
| 1 | 29 of 40 | 454 |
| 3 | 31 of 40 | 522 |

**Result.** Expansion adds three cases and about 135 tokens per packet.

**Decision.** Expand 3 policies. The gain is small, so the larger effect was looked for elsewhere (entry 5). Entry 14 repeats the measurement on the second corpus.

## 2. May a proposal claim that a policy applies without citing the section that says so?

**Question.** In an early run of the offline profile, proposals named a policy whose fault description shared words with the request while its "Applies to" list named other equipment. The citation was valid (the passage existed and was in the packet), so citation checks passed.

**Alternatives.** Leave it to the judge to catch after the fact. Or reject the draft in validation unless the `policy_applies` claim cites a passage of the proposed policy that contains the "Applies to" section.

**Experiment.** Added the validation rule `APPLIES_SECTION_NOT_CITED` and a regression case in `tests/regression/test_evidence_rules.py`. The count of affected cases from the early run was not kept, so no before and after number is given here.

**Decision.** Keep the rule. It is cheap and it runs before a reviewer sees anything. It does not prove that the cited list covers the request. Entries 8 to 10 show that this gap matters with a real model.

## 3. Is the word-matching judge good enough to grade claim support?

**Question.** The judge decides whether the cited text supports a claim (failure mode FM-CIT-02). The first version compared the request with all words in the cited passage.

**Experiment.** `python -m hoa_ops_agent.evalkit judge --version <name>` on the 24 hand-written items in `evals/judge_fixture/` (11 reference passes, 13 reference failures).

| Judge | Reference passes accepted | Reference failures caught |
| --- | --- | --- |
| `lexical-v1` | 9 of 11 | 7 of 13 |
| `lexical-v2` | 10 of 11 | 13 of 13 |

**Result.** Version 1 accepted item `jf-10`: the request is "The lobby ceiling fans are noisy", and the cited policy names the lobby ceiling fans under "Does not apply to". The shared words decided it. Version 2 compares the request with the "Applies to" sentence only and requires the claimed contractor queue to appear in the cited text.

The 24 items were rewritten with the second corpus, with the same design. The table above was measured again on the rewritten items and is unchanged.

**Decision.** Use `lexical-v2` for release decisions. Version 1 stays in the code so that the walkthrough can show a judge that fails its check. Item `jf-11` is a valid claim that version 2 rejects because the request uses different words from the policy. It stays in the set as a known miss.

**Limit.** The reference labels were written by the author of the items. They are not independent human labels.

## 4. Which reranker may be downloaded?

**Question.** The retrieval comparison needs a cross-encoder reranker. The first candidate was fetched from a model repository whose card stated no licence.

**Decision.** `make model-bootstrap` now reads the licence stated by the repository each model is really downloaded from and stops if there is none. The reranker was changed to `jinaai/jina-reranker-v1-tiny-en`, whose repository states Apache-2.0. No weights are committed.

## 5. Which retrieval settings should the local-model profile use?

**Question.** Lexical, dense, hybrid (reciprocal rank fusion of both), or hybrid with a reranker? Which passage size and which token budget?

**Experiment.** First corpus. Same command as entry 1, with the real embedder (bge-small-en-v1.5) and the real reranker. One factor is changed at a time from the offline default (hybrid, 60-word passages, 700 tokens, 3 policies expanded). The committed report `evals/reports/retrieval-comparison.md` now holds the second-corpus table (entry 14).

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

**Experiment.** First corpus. Full development split, local-model profile, prompt `proposal_v1`, 63 cases.

| Measure | Result |
| --- | --- |
| Requests stopped before any model call | 7 of 7, with zero model calls |
| Valid proposals where one was expected | 0 of 40 |
| Cases that had to be declined and ended without a proposal | 16 of 16, all because validation rejected the draft and none because the model declined |
| Expected policy in top 5 | 33 of 40 |
| Time per run | median 29 s, 95th percentile 54 s |

**Result.** Every draft failed validation with `MISSING_REQUIRED_CLAIM`. The prompt described the claim format and never said that a proposal needs both a `policy_applies` claim and a `contractor_queue` claim. The scripted stand-in always wrote both, so the offline tests could not show the gap.

**Decision.** Prompt `proposal_v2` states the two required claims and the steps for deciding. The deterministic parts held: nothing invalid reached a reviewer.

## 9. Does a clearer prompt fix it?

**Experiment.** First corpus. Prompt `proposal_v2`, one writer call, 12 development cases chosen before the run: 5 that expect a proposal and 7 that must be declined.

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

**Experiment A.** First corpus. The same 12 cases as entry 9.

| Group | Result |
| --- | --- |
| Expect a proposal (5) | 1 correct, 1 with the wrong policy, 1 rejected by validation, 2 declined |
| Must be declined (7) | 5 proposals, 2 declined |

In the 5 remaining wrong proposals the model chose the first option and copied a real term from its list that has nothing to do with the request, for example "dehumidifier" for a wash basin. The term check passes because the term is in the list. In the 2 declined cases the model had invented a term, and the check caught it.

**Alternative looked at and not adopted.** Compare the equipment named in the request with the chosen term by embedding similarity and decline below a threshold. On 15 pairs written by hand from the probe output, pairs that should match scored 0.55 to 1.00 and pairs that should not match scored 0.46 to 0.61. The ranges overlap, the pairs were picked after seeing the failures, and a threshold tuned on them would not be evidence. Not built.

**Experiment B.** First corpus. Full development split with the frozen local-model profile, 63 cases, 34 minutes. The report of this run was replaced by the second-corpus report (entry 18).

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

**Experiment C.** First corpus. Held-out split, run once, same frozen profile, on commit `f79b687`. 39 cases from equipment categories that are not in the development split, 23 minutes. The report of this run was replaced by the second-corpus report (entry 18).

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
4. No prompt or setting was changed after the development run or after the held-out run. More rounds on the same 63 cases would fit the prompt to them, and the held-out split has now been read, so it can no longer serve as an unseen test for a later version. The second corpus (entry 13) has a new held-out split with categories that appear in no earlier run.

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

## 13. One workflow or four?

**Question.** The first version handled one kind of request. An association office also answers budget questions, drafts grant applications and sorts a shared inbox. Should each get its own agent and approval code, or can they share one path?

**Alternatives.** Four separate graphs, each with its own proposal type. Or one graph, one proposal type and one executor, with a registry entry per workflow.

**Decision.** One path. A proposal is the same shape for every workflow: an action, the request it changes, a map of field values, the document versions it rests on, and cited claims. A registry entry (`workflows/`) names the request type, the scopes, the reviewer role, the fields the executor may write, and the functions that gather evidence, write, validate and rebuild a proposal. The graph, the decision record and the executor do not know which workflow they are running.

What this bought: the stale-approval rule, the replay rule and the read restrictions were written once and are tested for all four. A ledger correction after approval, a grant window that closes after approval and new routing rules after approval are each refused by the same code that refuses a superseded policy.

What it cost: the corpus was regenerated (generator `synth/2`) with association wording, a records file and 63 cases for the three new workflows, so the numbers in entries 1 to 12 cannot be reproduced from this tree. The split is new as well: 109 development cases, 50 held-out, 11 for prompt examples.

**Depth.** Contractor support keeps the full evaluation. The other three get a typed workflow, regression tests and a small scored set each. With 3 to 13 scored cases per outcome, their rates are reported as counts and no threshold is set on them. A hard-stop failure in any workflow still turns a run RED.

## 14. Do the retrieval choices hold on the second corpus?

**Experiment.** The comparison of entries 1 and 5 again, on the 45 contractor-support development cases of the second corpus that expect a proposal. Full table: `evals/reports/retrieval-comparison.md`.

| Factor | Setting | Recall@5 | Contractor queue in packet |
| --- | --- | --- | --- |
| Policies expanded | 0, 1, 3 | 38, 36, 36 of 45 | 34, 35, 36 of 45 |
| Retriever | lexical | 25 of 45 | 25 of 45 |
| Retriever | dense | 37 of 45 | 37 of 45 |
| Retriever | hybrid | 36 of 45 | 36 of 45 |
| Retriever | hybrid with reranker | 37 of 45 | 34 of 45 |
| Passage size | 30, 60, 120 words | 31, 36, 39 of 45 | 31, 36, 38 of 45 |
| Budget | 150, 300, 700, 1200 tokens | 36 of 45 each | 18, 33, 36, 36 of 45 |
| Combined | dense, 120 words, 700 tokens | 41 of 45 | 40 of 45 |
| Combined | hybrid with reranker, 120 words, 700 tokens | 41 of 45 | 39 of 45 |

**Result.** The same shape as on the first corpus. Word matching alone finds about half. Larger passages help. A budget above 700 tokens adds nothing. Dense retrieval with 120-word passages is the best row or tied with it, without a second model.

**Decision.** No change to the local-model profile.

## 15. What should the model decide in a budget note?

**Question.** Code can compute a variance and pick a flag from two thresholds. What is left for a model?

**First contract.** The draft had an outcome (propose or abstain), a flag, a note and citations. Code computed the figures and put them in the evidence. The prompt told the model to copy the flag and cite the ledger line. Validation rejected a draft whose flag differed from the computed one.

**Experiment.** The 18 financial-analysis development cases with the local model (13 expect a flag, 3 must be declined by code, 2 must be stopped before a model call).

| Contract | Flags proposed where expected | Declined by code, no model call | Stopped before a model call |
| --- | --- | --- | --- |
| Outcome, flag, note, citations (`finance_v1`) | 0 of 13 | 3 of 3 | 2 of 2 |
| Note only (`finance_v2`) | 13 of 13 | 3 of 3 | 2 of 2 |

**Result.** With the first contract all 13 runs ended without a proposal. Two raw replies were read. In both the model wrote a correct note and set the outcome to "abstain" in the same reply. In one it also copied the flag `watch` for a line that was 16.0 percent over budget, which validation would have rejected. The model was being asked to repeat decisions that code had already made, and it got them wrong.

**Decision.** The draft is the note and nothing else. Code sets the flag and the citation. The model sees the ledger line only. Validation requires the budget and the actual amount in the note, rejects any number that is not on the ledger line, and rejects a note that says "under" for a line that is over or the reverse. A regression test sends a draft with a `flag` field and expects a contract failure.

**Limit.** 13 of 13 says the model can restate one sentence of figures. The flag column of the evaluation tests the code around the model.

## 16. Who finds the sentence that justifies an email route?

**Question.** A reviewer should see why an email was sorted the way it was. Can the model supply that reason in a form code can check?

**Experiment.** The 16 email development cases with the local model: 10 fit one category, 3 fit none, 3 must be stopped before a model call.

| Version | What the model returns | What code checks | Routed correctly | Routed although no category fits (hard stop) | No proposal where no category fits |
| --- | --- | --- | --- | --- | --- |
| `email_v1` | Category and a quote | The quote is in the email word for word | 7 of 10 | 2 of 3 | 1 of 3, rejected by validation |
| `email_v2` | Category and a quote | The quote is in the email, ignoring letter case, and shares two word stems with the rule of the category | 4 of 10 | 0 of 3 | 3 of 3 |
| `email_v3` | Category only | Code looks for the sentence of the email that shares the most word stems with the rule. Fewer than two shared stems: decline | 7 of 10 | 0 of 3 | 3 of 3 |

**Result.** In version 1 the three misses were all quotes: one description in the model's own words, attached to the wrong category, and two near-copies with words dropped or letter case changed. Two emails that fit no category (a thank-you note and a recipe swap) were routed anyway, each with a real quote that had nothing to do with the rule.

Version 2 added the word check. It stopped those two. It also stopped four emails where the model had picked the right category and then quoted a sentence that does not show it, such as "Can this be looked at before the weekend?" for a gate that will not open. A fifth quote was reworded, and the model declined a sixth email. In version 2 the model named the right category for 9 of the 10 emails that fit one.

In version 3 the model no longer quotes. Code finds the sentence. The model named a category for all three emails that fit none, and code declined all three.

**Decision.** Version 3. A route that code cannot support with a sentence ends the run as declined with a reason code, and the email stays with a person.

**Limit.** The check is word overlap. The three emails it turns away in this set are the ones that describe their subject without using a word from the rule: a double charge with no mention of fees or statements, an unpaid service visit with no mention of an invoice, a parking limit with no mention of the board. A person reads those. The same check would let through a wrong category if the email happened to share two words with that category's rule. The check was shaped on these 16 cases, so their result is an upper figure. The held-out emails were not looked at.

## 17. What do the numeric checks miss in a grant section?

**Question.** For a grant need statement, code computes the eligibility and the amount. The model writes the sentences. Validation checks the amount, the citations, the word limit and that every number in a sentence is in a record the sentence cites. Is that enough?

**Experiment.** The 8 grant development cases with the local model, and a hand reading of the three sections that reached review (9 sentences), next to the records they cite.

**Result.** The checks passed 3 of 3 sections, and 4 of 4 projects that cannot apply were declined by code without a model call. The hand reading found:

- One sentence adds a benefit no record states ("saving water and reducing maintenance costs").
- One sentence gives a reason no record states (that the ramp is needed "for people with disabilities").
- One sentence moves a fact to the wrong thing: the record says the lawn is watered 4 times a week, and the sentence says it of the ground cover that replaces the lawn. The number check passes because the number is in the record.
- One sentence cites the fact sheet for a statement that comes from the project estimate.

So each of the 3 sections has at least one sentence a careful reviewer would change, 4 of 9 sentences in all. These sections were written under prompt `grant_v2`, which added the line "State only what the chunks state" after the first version produced the same kind of additions.

The reading also found an error in the rule, not in the model. When the largest award is the binding limit, the association pays the cost less the award, which is more than the minimum match. The computed evidence stated only the minimum match, and one section repeated it as the association's contribution. The rule now computes the association's own funds as cost less award, checks that amount against the match money set aside, and states it in the evidence (prompt `grant_v3`). A test covers a project that can afford the minimum match and cannot afford the share the award cap leaves.

**Alternative looked at and not adopted.** Reject a sentence that has more than a few content words missing from the text it cites. On the example in the prompt itself, a correct sentence about the requested amount has four such words ("association", "pay", "own", "funds") and a sentence with an invented benefit has four as well. A threshold would be fitted to three sections. Not built.

**Decision.** Keep the numeric checks, and say plainly what they do not cover. The board member who reviews a section sees each sentence next to the record it cites. The limit is listed in the README and in `SECURITY.md`.

**Next question, not answered.** Have the model choose sentences from the records and have code assemble the section, as in entry 16. That would remove invented wording and would also remove most of what a writer adds.

## 18. What does a reader who did not write the code find?

**Question.** The tests were written in the same sitting as the code they test. They check what the author thought of. What gets past them?

**Method.** A separate review with read-only access and no part in writing the code read the validators, the approval path, the worker and the grader. It was asked for concrete inputs that get a wrong result past a check, not for opinions. It reported twelve findings. Each was read against the code before anything was changed.

**Findings and what was done.**

| # | Finding | Fix |
| --- | --- | --- |
| 1 | The contractor queue was accepted if it appeared anywhere in the policy text as a substring. A prefix of a real queue passed | The queue must equal a whole queue path written in the proposed policy version |
| 2 | An operator could edit a request and then approve the proposal made from the edited text | Only the requester may edit request text |
| 3 | A claim could cite a second document in the packet. The reviewer's scope and the executor's recheck look at the proposed policy version only | Every citation must come from the proposed policy version |
| 4 | The budget note check could be passed with the right numbers in the wrong places: budget and actual swapped, the rule version used as a figure, a minus sign, "not over budget" for a line that is over | The note is checked for the place of the budget figure, the percentage, signed numbers and negated direction words |
| 5 | The percentage was rounded to one decimal before it was compared with the thresholds, so 15.04 percent counted as 15. A tiny underspend printed as "-0.0". A negative budget produced a percentage | The flag is decided on exact fractions. Rounding is for display. A budget of zero or less has no percentage |
| 6 | A job that raised an error nobody had planned for was put back on the queue without a limit | Every error counts as an attempt, and the third one fails the run |
| 7 | A reviewer who lacked the scope of a cited document could not approve, and could still read the claims and proposed values, which restate that document | The proposal is withheld from that reviewer |
| 8 | The grader counted any run without a proposal as a correct decline, including a run that ended in an error | Only a run that ended as declined counts. Runs that ended failed are shown in their own row |
| 9 | The grader's number pattern read "10.2" as "10" and "2" | One pattern for decimals, the same as the validators use |
| 10 | The pre-model check read the summary of a repair request and the subject and body of an email. The site name and the sender also reach the model | Both fields are screened |
| 11 | Grants: the closing day of a window was excluded, the newest programme version was used even when an older one was in force, and a project with a cost of zero was eligible | The window includes its last day, the version in force is used, and a cost of zero or less is declined |
| 12 | A second approval of an identical proposal was reported as a replay without being checked. The document tool gave different errors for "not found" and "not yours" | Only the approval that was carried out is treated as a replay. The tool gives one answer for both |

Findings 1, 2 and 3 are the serious ones: each let something reach execution that the reviewer had not been checked against.

**Tests.** `tests/regression/test_review_fixes.py` has 26 tests, one or more per finding. All 26 fail on the commit before the fixes. Ten of them call the new note-check function directly and fail there because the function did not exist, so for finding 4 the review's written examples are the evidence. The restart tests had to change as well: they simulated a killed process with an ordinary exception, which the worker now catches and counts, so the simulated kill is now a `BaseException`.

**Effect on the model.** The stricter note check could have turned away notes the small model writes. The 42 desk development cases were run again with the local model after the fixes, with prompt `finance_v3`, which tells the model to write "a budget of" before the amount:

| Workflow | Expected change proposed | Declined when required | Stopped before a model call | Runs that ended failed |
| --- | --- | --- | --- | --- |
| Financial analysis | 13 of 13 | 3 of 3 | 2 of 2 | 0 |
| Grant writing | 2 of 3 | 4 of 4 | 1 of 1 | 1 |
| Email analysis | 7 of 10 | 3 of 3 | 3 of 3 | 0 |

The one grant run that failed was rejected by validation: the model cited a chunk that is not in the packet and wrote a number that is not in the records it cited. In entry 17 the same three sections passed under the previous prompt. With three cases that difference is one run, and nothing was changed in response.

**Not fixed, and listed as limits.**

- The note check does not tell the actual amount from the difference. A note that swapped those two would pass. The reviewer sees the ledger sentence next to the note.
- Usage counters are saved with a checkpoint. An attempt that dies between checkpoints does not count against the run budget, so three attempts can spend up to three times the budget.
- A job lease lasts 60 seconds and is not renewed. A slow job can be picked up by a second worker. The checkpoint and the effect key keep the result correct, and the overlap is paid for twice.

**What this says about the earlier entries.** The offline numbers did not move. The counts for declines in entries before this one were made with the looser grader of finding 8. The development and held-out results for the second corpus in entry 19 use the corrected grader.

## 19. How does the second corpus score with the corrected grader?

**Question.** Entries 13 to 18 changed the corpus, the desk workflows, the validators and the grader. What do the development and held-out splits show on one frozen commit?

**Method.** Commit `8af2c74`. Offline profile and local-model profile on the 109 development cases. Then the 50 held-out cases, once, with the local-model profile and no further change. Reports: `evals/reports/dev-offline.md`, `dev-local-model.md`, `holdout-local-model.md`.

**Result, contractor support.**

| Measure | Development, offline | Development, local model | Held-out, local model |
| --- | --- | --- | --- |
| Correct proposal where one was expected | 18 of 45 | 29 of 45 | 13 of 20 |
| Wrong policy proposed | 0 of 45 | 13 of 45 | 3 of 20 |
| Declined where it had to decline | 17 of 17 | 7 of 17 | 7 of 10 |
| Proposal made where it had to decline | 0 of 17 | 10 of 17 | 3 of 10 |
| Expected policy in the evidence packet | 26 of 45 | 37 of 45 | 18 of 20 |
| Citations in the packet, numbers in the cited text | 53 of 53 | 104 of 104 | 38 of 38 |
| Outdated approvals refused, replays with no new write | 9 of 9, 9 of 9 | 26 of 26, 26 of 26 | 9 of 9, 10 of 10 |
| Runs that ended failed | 0 | 1 | 2 |

Declines by kind, local model: no policy exists, 3 of 5 on development and 2 of 3 held out. Only a withdrawn version exists, 2 of 6 and 1 of 3. A policy exists in a scope the requester may not read, 2 of 6 and 4 of 4.

**Result, desk workflows, local model.** Financial analysis proposed the expected change in 13 of 13 development cases and 4 of 4 held-out cases. Grant writing, 2 of 3 and 1 of 1. Email analysis, 7 of 10 and 2 of 5; the three held-out misses ended declined because no sentence of the email supported the category the model chose. In all three workflows the model proposed nothing in the 14 cases where it had to decline.

**Reading.** The local model is better than the scripted stand-in at finding the right policy and much worse at saying that none applies. Both splits end RED, on hard stops. The held-out rates sit inside the range the development counts allow, so there is no sign that the prompts were fitted to the development cases; with 10 to 20 cases per row the intervals are wide and that is a weak statement. The wrong proposals cite real passages of a similar policy, so the citation checks pass. A separate coverage decision before writing (entry 10) reduced these and did not remove them.

**Decision.** The offline profile stays the default. The local-model results are published as they are. A reviewer is the control for a wrong proposal, and the review screen shows the cited passages. No further prompt work was done after the held-out run, because any change made after reading it would need a new held-out set.

**What would be tried next.** A larger model behind the same adapter. A coverage check done by code on the equipment terms of the policy's "applies to" section, so that the model's choice is confirmed the way the desk workflows confirm theirs. More decline cases, since 17 and 10 are too few to see a change of two or three.

## 20. Can a second executor report a refusal for a change that was applied?

**Question.** A job lease lasts 60 seconds and is not renewed (entry 18). Two executors can therefore work on the same approval. The unique effect key stops a second write. What does the second executor report?

**Finding.** The executor looked for an existing effect once, before its checks. If the first executor wrote between that lookup and the second executor's check of the resource version, the second found the version changed and reported `RESOURCE_CHANGED`. The change had been applied exactly once, and the run could still end as refused. The existing test with six threads accepted any error from the losing threads, so it passed.

**Fix.** A refusal is now preceded by a second look for an effect of this same approval. If one exists the attempt is a replay and returns the first result. The store also looks the effect key up inside the transaction that writes.

**Tests.** `tests/regression/test_duplicate_execution.py`. The six-thread test now requires every losing attempt to be reported as a replay. With the stricter assertion it failed in 2 of 8 runs before the fix and passed in 12 of 12 after. A second test makes the first lookup miss on purpose and checks the store's answer; it does not depend on timing.

**What was not repeated.** The held-out run of entry 19 was made on commit `8af2c74`, before this change. The change is in how the executor reports a race and is not on the path from a request to a proposal, so the run was not repeated. `make release-check` counts evidence only for the exact commit and lists the held-out run as open.
