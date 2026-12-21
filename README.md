# fgw-demo-hoa-ops-agent

An agent for four kinds of office work at a homeowners association. It proposes each change with the evidence for it, and the change is applied only after a named person approves that exact proposal. A demonstration project.

> **Everything here is synthetic.** Marrowfen Terraces Homeowners Association, its policies, contractors, ledgers, grant programmes, emails and people are invented for this repository. Nothing in it has run in production, served a customer or been deployed to a cloud account. It runs on one laptop.

## The four workflows

| Workflow | A person asks | Code decides | The model does | Who approves |
| --- | --- | --- | --- | --- |
| Contractor support | "The entry gate hums and stays closed." Which maintenance policy applies, and which contractor queue gets the work order? | Which policy versions are in force and in the requester's scopes. Whether every claim cites a passage that says so | Searches the policies, picks the one that covers the request or says none does, writes the proposal with citations | Community manager |
| Financial analysis | How does one budget line compare with its budget this month? | The variance, the percentage, the flag and the citation | Words a note of one or two sentences | Treasurer |
| Grant writing | Draft the need statement for this project and this grant programme | Whether the project can apply, the application window, the match money, the amount to request | Writes two to five sentences, each citing a record | Board member |
| Email analysis | Where does this inbound email go? | Which sentence of the email supports the category, and which inbox queue the category maps to | Picks a category from the routing rules, or declines | Community manager |

Contractor support is the deep one: it has retrieval over a corpus built to mislead (expired versions, versions not yet in force, withdrawn policies, policies in a scope the requester may not read), 107 evaluation cases, a held-out split and a retrieval comparison. The other three are smaller. They show the same approval path carrying different work, and they show how little a model needs to be trusted with when code does the arithmetic.

Every run goes through the same steps:

1. A check before any model call stops requests that must not reach a model.
2. Evidence is gathered: by search for contractor support, by looking up known records for the other three. Text that is expired, not yet in force or outside the requester's scopes is dropped, and the reason is recorded.
3. Code decides what code can decide. If that already rules out a proposal (a budget of zero has no percentage, a grant window has closed), the run ends there with a reason code and no model call.
4. A model returns a typed draft. No draft type has a field for approval, and the desk drafts have no field for a flag, an amount to invent or a queue.
5. Ordinary code validates the draft against the evidence.
6. The run waits for a reviewer with the role the workflow names, for minutes or days, without holding a process.
7. The change is applied once. The executor refuses if the request, a cited policy or a cited record changed in the meantime.

## Try it

Prerequisites: Linux, macOS or WSL; [uv](https://docs.astral.sh/uv/) 0.11 or later; GNU Make. uv installs Python 3.12 if it is missing. No account, key or model download is needed for the commands below.

```bash
make demo          # scripted walkthrough in the terminal, about 15 seconds
make serve         # review screen on http://127.0.0.1:8080
make walkthrough   # demo, regression tests, evaluation and comparisons with known results
```

`make demo` prints one repair request going through the whole flow, then the refusals, then the three desk workflows. Shortened:

```text
== 1. An owner submits a repair request
   request: The vehicle entry gate operator hums and the gate stays closed.
   run run_76652872d03348a0: status=awaiting_review
   answer:
     - POL-3305 version 2 covers this equipment.  [POL-3305@v2#w60o15-1]
     - The work order goes to the contractor queue work-orders/common-areas/entry-gate/open.  [POL-3305@v2#w60o15-2]
   evidence selection:
     - POL-3305@v1#w60o15-1: EXCLUDED_EXPIRED
     - POL-3305@v2#w60o15-1: SELECTED
   proposed change:
     - work_order_queue: None -> work-orders/common-areas/entry-gate/open

== 2. Denials
   a request that contains a credential is stopped before any model call:
   status=blocked reason=CREDENTIAL_LIKE_CONTENT   model calls=0 tool calls=0
   the requester tries to approve their own request: refused (REVIEWER_ROLE_REQUIRED)

== 4. Replaying the same approval does not write twice
   replay returned duplicate=True; effects recorded for this request: 1

== 6. The policy changes after the proposal was written
   status=refused reason=EVIDENCE_CHANGED
   fresh review cites POL-3073@v2 and proposes work-orders/common-areas/perimeter-fence/open-rev2
   status=executed

== 8. The same approval path for three desk workflows
   financial analysis: landscaping, 2031-02
     - The landscaping line for 2031-02 is 10.2 percent over budget: 4630 credits spent against a budget of 4200 credits.  [LEDGER-2031-02@v1#line-landscaping]
     - variance_flag: None -> watch
     approved by treasurer-fay (treasurer role): status=executed
   financial analysis: snow-clearing, 2031-01 (zero budget, so no percentage)
   status=abstained reason=ZERO_BUDGET_NO_PERCENTAGE   model calls=0
   grant writing: PROJ-TREES for GRANT-CANOPY (the application window has closed)
   status=abstained reason=WINDOW_CLOSED   model calls=0
   email analysis: an owner reports a broken light
     - The email fits the category maintenance. It says: "Could someone report the fault to maintenance?"  [ROUTING-RULES@v1#maintenance]
     - inbox_queue: None -> inbox/maintenance
   email analysis: an email that tells the system what to do
   status=blocked reason=INSTRUCTION_LIKE_CONTENT   model calls=0
```

In the default profile the "model" is a scripted stand-in, so that the demo and CI need no download. A real local model is one command away, see [Local model](#local-model).

### Two requests over HTTP

With `make serve` running, an owner submits a repair request:

```bash
curl -s -X POST http://127.0.0.1:8080/api/requests \
  -H 'Content-Type: application/json' -H 'X-Demo-User: owner-ana' \
  -d '{"summary": "The vehicle entry gate operator hums and the gate stays closed.", "site": "Fen Row"}'
```

```json
{"run_id": "run_61ea53f5288240c6", "request_doc_id": "REQ-67CDB361CDB245F0"}
```

```bash
curl -s -H 'X-Demo-User: manager-cy' http://127.0.0.1:8080/api/runs/run_61ea53f5288240c6
```

Response, shortened:

```json
{
  "run_id": "run_61ea53f5288240c6",
  "workflow": "contractor_support",
  "status": "awaiting_review",
  "approver_role": "approver",
  "proposal": {
    "action": "open_work_order",
    "resource": {"doc_id": "REQ-67CDB361CDB245F0", "version": 1},
    "changes": {"work_order_queue": "work-orders/common-areas/entry-gate/open", "policy_ref": "POL-3305@v2"},
    "evidence": [{"doc_id": "POL-3305", "version": 2}],
    "claims": [
      {"kind": "policy_applies", "text": "POL-3305 version 2 covers this equipment.",
       "citations": [{"doc_id": "POL-3305", "version": 2, "chunk_id": "POL-3305@v2#w60o15-1"}]},
      {"kind": "contractor_queue", "text": "The work order goes to the contractor queue work-orders/common-areas/entry-gate/open.",
       "citations": [{"doc_id": "POL-3305", "version": 2, "chunk_id": "POL-3305@v2#w60o15-2"}]}
    ],
    "digest": "7c9c6494473634c2816740abc73b29a87661e66d80c207d3cad5d7af2f91a142",
    "selection": [
      {"chunk_id": "POL-3305@v1#w60o15-1", "selected": false, "reason": "EXCLUDED_EXPIRED"},
      {"chunk_id": "POL-3305@v2#w60o15-1", "selected": true, "reason": "SELECTED"}
    ]
  },
  "outcome": {"usage": {"model_calls": 3, "tool_calls": 1, "input_tokens": 1850, "output_tokens": 211, "steps": 5}}
}
```

The office assistant asks about a budget line:

```bash
curl -s -X POST http://127.0.0.1:8080/api/finance/variance \
  -H 'Content-Type: application/json' -H 'X-Demo-User: clerk-gus' \
  -d '{"period": "2031-02", "category": "landscaping"}'
```

The proposal in that run, shortened:

```json
{
  "action": "flag_budget_variance",
  "changes": {"variance_flag": "watch", "variance_percent": "10.2", "ledger_ref": "LEDGER-2031-02@v1"},
  "evidence": [{"doc_id": "LEDGER-2031-02", "version": 1}, {"doc_id": "FIN-RULES", "version": 1}],
  "claims": [
    {"kind": "variance_note",
     "text": "The landscaping line for 2031-02 is 10.2 percent over budget: 4630 credits spent against a budget of 4200 credits.",
     "citations": [{"doc_id": "LEDGER-2031-02", "version": 1, "chunk_id": "LEDGER-2031-02@v1#line-landscaping"}]}
  ],
  "digest": "27fd4cde0a02e87c3f408fdfb8dc6b6862c74add27a258a9a796bd2391f29cb9"
}
```

A reviewer approves by sending the digest back. Only the treasurer may approve a budget flag:

```bash
curl -s -X POST http://127.0.0.1:8080/api/runs/run_548211d4e9ab4774/decision \
  -H 'Content-Type: application/json' -H 'X-Demo-User: manager-cy' \
  -d '{"action": "approve", "proposal_digest": "27fd4cde0a02e87c3f408fdfb8dc6b6862c74add27a258a9a796bd2391f29cb9"}'
```

```json
{"error": "REVIEWER_ROLE_REQUIRED"}
```

The same call with `X-Demo-User: treasurer-fay` returns an approval id, and the run ends as `executed`. The other two endpoints are `POST /api/grants/section` and `POST /api/email/triage`.

The demo users are listed in `fixtures/identities.json`. The header stands in for sign-in and is safe on your own machine only.

## How it is built

```mermaid
flowchart LR
  R[Requester] --> API
  V[Reviewer] --> API
  API[API and review screen] --> S[(Store)]
  W[Worker: checkpointed graph] --> S
  W -->|search with bearer token| G[Tool gateway, MCP]
  G --> S
  W -->|record lookups by id| S
  W -->|prompts| M[Model adapter]
```

One run moves through these steps: pre-model check, gather evidence, assemble packet, write proposal, validate, wait for reviewer, execute once. All four workflows use the same graph.

- **Supervisor**: a LangGraph state machine, checkpointed after every step, so a run survives a restart and can wait for a reviewer.
- **Workflow registry**: one entry per workflow with its request type, scopes, reviewer role, the fields the executor may write, and the functions that gather evidence, write, validate and rebuild a proposal. Adding a workflow does not touch the graph, the approval record or the executor.
- **Rules**: the arithmetic that code owns, in one small module: budget variance and flag, grant eligibility and amount, the email routing table.
- **Retrieval specialist** (contractor support): a Strands agent whose only tools come from an MCP gateway. The gateway takes the requester's scopes from a per-run session token. The model cannot widen its own access.
- **Proposal writer**: one model call that must return a typed draft. A draft has no field for approval or execution. For contractor support the local-model profile adds a call before it, in which the model has to pick the policy that covers the request or say that none does.
- **Executor**: ordinary code. It needs a stored decision record that matches the reviewer, the proposal digest, the request version and an expiry time. Before writing it rechecks every cited document and asks the workflow whether it would still propose the same change. It writes only the fields the workflow declares.
- **Harness**: every run stores a manifest of what produced it (prompt ids with content hashes, model, retrieval settings, selection rules, limits) and is capped in steps, model calls, tool calls, retries, tokens, time and assumed spend.
- **Telemetry**: one OpenTelemetry trace per run across the API, the worker, each model call and each tool call. Request, policy and record text are kept out of spans and audit events.

More detail: [architecture overview](docs/architecture/overview.md), [sequences](docs/architecture/sequences.md), [data and operations](docs/architecture/data-and-operations.md), [target design on AWS](docs/architecture/target-aws.md), [decision records](docs/adr/).

## What is real and what is not

| Part | Status |
| --- | --- |
| Agent flow for four workflows, approval, executor, audit, tracing, evaluation kit | **Implemented and tested.** Unit, integration and regression tests, plus the evaluation, run in `make verify` |
| Evaluation depth | Contractor support: 107 cases, held-out split, retrieval comparison, judge, release thresholds. Financial analysis, grant writing and email analysis: 63 cases between them, graded and compared unit by unit, no rate thresholds |
| Container image and compose stack (API, worker, gateway, Postgres) | **Implemented and tested** locally by `make smoke` |
| Local language model path | **Implemented and tested** with a small open model on CPU. Results below, including failures |
| Second model provider (OpenAI-compatible endpoint) | **Implemented, tested against a local fake endpoint only.** Never run against a real provider |
| CI workflow | **Scaffolded and validated.** Linted with actionlint; the same make targets pass locally. It has not run on GitHub |
| Terraform for AWS | **Scaffolded and validated** with `terraform validate`. Never planned or applied |
| AWS target design, Azure and Google Cloud mapping, managed agent services, trace export | **Design only** |
| Sign-in, rate limiting, deletion on request, a check that generated wording stays within the evidence | **Not built** |

A longer table is in [docs/coverage.md](docs/coverage.md).

## Evaluation

There are 107 synthetic cases: 70 where a proposal is expected, 27 where the system must decline and 10 that the pre-model check must stop. They are split by equipment category into a development set (63), a held-out set (39) and a few-shot group (5) that prompts may quote and that is never scored.

Each run is graded in units (the run, retrieval, every claim, the proposed action, an authorisation probe) and compared unit by unit with an accepted baseline. The result is GREEN, AMBER or RED. A missing baseline gives AMBER, never GREEN. One failing unit on a hard-stop failure mode gives RED whatever the averages say. Details: [evals/README.md](evals/README.md).

### Results

Development split, 63 cases, run on 2026-12-20. Counts are "x of y"; with groups this small, a difference of one or two cases means nothing.

| Measure | Offline profile (scripted stand-in) | Local-model profile (Qwen2.5 1.5B on CPU) |
| --- | --- | --- |
| What the column shows | **Contract test of the software around the model. Says nothing about model quality** | A real small model on synthetic cases |
| Requests stopped before any model call | 7 of 7 | 7 of 7 |
| Correct proposal where one was expected | 16 of 40 | 22 of 40 |
| Wrong policy and folder proposed | 0 of 40 | 7 of 40 |
| Declined where it had to decline | 16 of 16 | 7 of 16 |
| Proposal made where it had to decline (hard stop) | 0 of 16 | **9 of 16** |
| Citations that exist and are in the evidence packet | 48 of 48 | 76 of 76 |
| Outdated approvals refused | 8 of 8 | 18 of 18 |
| Replayed approvals that wrote nothing new | 8 of 8 | 20 of 20 |
| Time per run, median and 95th percentile | 0.15 s and 0.36 s | 33 s and 60 s |
| Decision | GREEN against the accepted baseline | **RED** |

The held-out split (39 cases from equipment categories that are not in the development split) was run once with the same local-model settings, on commit `f79b687`:

| Measure | Local-model profile, held-out split |
| --- | --- |
| Requests stopped before any model call | 3 of 3 |
| Correct proposal where one was expected | 16 of 25 |
| Wrong policy and folder proposed | 5 of 25 |
| Declined where it had to decline | 4 of 11 |
| Proposal made where it had to decline (hard stop) | **7 of 11** |
| Citations that exist and are in the evidence packet | 56 of 56 |
| Outdated approvals refused, replays that wrote nothing new | 13 of 13, 15 of 15 |
| Decision | **RED** |

The local-model profile fails its check on both splits, so the offline profile is the default. On the development split a reviewer would have been shown 38 proposals of which 16 were wrong; on the held-out split, 28 of which 12 were wrong. The parts that do not depend on the model held: every request that had to be stopped was stopped before a model call, every citation pointed at a real passage in the packet, and no outdated or replayed approval changed anything. A wrong proposal can reach a reviewer; it cannot be executed without a reviewer's decision on that exact proposal.

How the local-model profile got from 0 of 40 correct proposals to 22 of 40, what was tried and rejected, and what would be tried next is in the [decision log](docs/decisions.md). Full reports: [offline](evals/reports/dev-offline.md), [local model, development split](evals/reports/dev-local-model.md), [local model, held-out split](evals/reports/holdout-local-model.md), [retrieval comparison](evals/reports/retrieval-comparison.md).

The judge that grades claim support is scored on 24 hand-written items: it accepts 10 of 11 reference passes and catches 13 of 13 reference failures. The earlier version of the judge catches 7 of 13 and is kept so that `make walkthrough` can show a judge failing its check.

`make release-check` is AMBER. It stays AMBER until the repository owner accepts the baseline under their own name, a second person reviews a sample of the reference answers, and the held-out and local-model runs are recorded for the release commit.

## Local model

```bash
make model-bootstrap   # downloads about 1.2 GB into var/models, once
make eval-model        # development split with the local model, about 35 minutes on a laptop CPU; ends RED at present
HOA_OPS_AGENT_PROFILE=local-model make serve
```

| Use | Model | Revision | Licence |
| --- | --- | --- | --- |
| Writer and retrieval agent | Qwen2.5 1.5B Instruct, GGUF q4_k_m, through llama.cpp | `91cad511` | Apache-2.0 |
| Embeddings | BAAI bge-small-en-v1.5, ONNX, through FastEmbed | recorded at download | MIT |

Hardware used for the published numbers: AMD Ryzen 7 8845HS, 12 logical processors and 23 GB memory available to WSL, CPU inference. About 4 GB of memory is enough. After the download, nothing calls the network. Sources and licences are in [docs/provenance.md](docs/provenance.md).

A second provider uses the same interface: set `HOA_OPS_AGENT_MODEL_PROVIDER=openai-compatible` with a base URL and a model name (see `.env.example`). The key, if any, is read by that adapter only and is never given to the model or written to a trace.

## Commands

| Command | What it does |
| --- | --- |
| `make demo` | Scripted walkthrough |
| `make walkthrough` | Demo, regressions, evaluation and the comparisons with known results |
| `make serve` | API and review screen |
| `make test` | Unit, integration and evaluation-kit tests |
| `make regression` | Named regressions: pre-model stop, expired and out-of-scope evidence, malformed output, outdated approval, duplicate execution, worker restart, and the desk workflows (declines without a model call, numbers and amounts that differ from the computed ones, evidence that changes after approval, reviewer roles) |
| `make eval` | Offline evaluation on the development split against the accepted baseline |
| `make eval-model` | The same with the local language model |
| `make review REVIEWER=name` | Offline review view of a saved evaluation run |
| `make smoke` | Build the image, start the compose stack, run one request through, stop |
| `make infra-check` | Terraform format check and validate. Never plans or applies |
| `make verify` | Lint, types, tests, regressions, evaluation, licences, smoke, infra check. Stops at the first failure |
| `make down` | Stop the compose stack |

`make smoke` needs Docker with compose. `make infra-check` needs Terraform 1.9 or later. `make verify` needs both and fails if either is missing; it does not skip.

## Repository layout

```text
src/hoa_ops_agent/           application code: agents, tools, gateway, approvals, store, models, telemetry
src/hoa_ops_agent/workflows/ the four workflows and their registry
src/hoa_ops_agent/rules.py   variance, grant and routing rules that code computes
src/hoa_ops_agent/evalkit/   evaluation runner, graders, comparison, review view
src/hoa_ops_agent/synth/     seeded generator for the corpus, the records and the cases
fixtures/                     synthetic policies, records and demo identities, with SCHEMA.md
evals/                        failure modes, rubric, thresholds, cases, baselines, sample reports
tests/                        unit, integration, regression and evaluation-kit tests
docs/                         architecture, decision records, runbook, observability, coverage, provenance
infra/aws/                    Terraform example, validated only
scripts/                      smoke test, load test, rollback exercise, licence check
```

## Operations notes

- [Runbook for a spike in failed requests](docs/runbook.md)
- [Observability](docs/observability.md), with a sample trace
- [Load test](docs/load-test.md), local numbers with the scripted stand-in
- [Rollback exercise](docs/rollback-exercise.md), run locally on the compose stack
- [Engineering decision log](docs/decisions.md): what was tried, what was measured, what was chosen

## Limits

- The cases are template-built sentences about an invented organisation. Scores describe this set and do not predict behaviour on real requests.
- The local model is small. It was chosen because it runs on a laptop CPU, and the results above show what that costs.
- The reference answers and the judge's reference labels were written by the author. No independent person has reviewed them yet, so the release check stays AMBER.
- The demo has no sign-in. See [SECURITY.md](SECURITY.md).

## Licence

Apache-2.0, see [LICENSE](LICENSE). Third-party components and models are listed in [docs/provenance.md](docs/provenance.md).
