# Data and operations

All data is synthetic. This page states what is stored, who owns it, how long it would be kept, and how the system would grow. Where a statement is a design assumption and has not been measured, it says so.

## Data ownership

| Data | Table | Written by | Owner in a real deployment | Contains free text |
| --- | --- | --- | --- | --- |
| Policy documents, versioned | `documents` | Corpus loader, policy editor | The board committee that issues policies | Yes |
| Records, versioned: ledgers, flag rule, grant programmes, project estimates, fact sheet, routing rules | `documents` | Corpus loader | Treasurer, grants volunteer, office | Yes |
| Requests, versioned: repair requests, budget questions, grant section requests, inbound emails | `documents` | API | The requester, or the office for emails | Yes. Emails can name people |
| Runs and their state | `runs`, graph checkpoints | Worker | Operations | Request reference only; checkpoints hold retrieved passages |
| Jobs | `jobs` | API, worker | Operations | No |
| Session tokens (hashed) | `sessions` | Worker | Operations | No |
| Proposals and evidence packets | `proposals` | Worker | The reviewer's team | Yes: claims and the passages shown to the reviewer |
| Decision records | `approvals` | API | The reviewer's team | No |
| Effects | `effects` | Executor | The team that owns the changed records | No |
| Audit events | `audit` | Every component | Compliance | No. Identifiers, counts and reason codes only |
| Traces | JSONL files locally | Every component | Operations | No. A test fails if request or policy text appears |
| Evaluation runs | `var/runs`, not in Git | Evaluation kit | The engineer who ran them | Yes: synthetic cases and model outputs |

## Retention

These are proposed values for a real deployment. The demo keeps everything until `make clean`.

| Data | Proposed retention | Reason |
| --- | --- | --- |
| Documents and their versions | As long as the record they govern | A decision must stay explainable against the version it cited |
| Proposals, evidence packets, decision records, effects | Same as the record that was changed | They are the explanation of the change |
| Audit events | Longest of the above | Append-only, small |
| Graph checkpoints | 30 days after a run ends | Needed only to resume or investigate |
| Session tokens | Minutes: revoked when retrieval ends, expire if not revoked | Limits what a leaked token can read |
| Traces and logs | 30 days | Operational use only; the Terraform example sets this on the log groups |
| Evaluation run folders | Until the next accepted baseline | Baseline summaries without outputs are committed |

Deleting a request on demand is not implemented. It would need a delete path that covers documents, proposals, packets and checkpoints. Inbound email is the request type most likely to need it.

## Scaling

What exists today:

- The API holds no run state, so several API processes can serve the same store.
- Workers lease jobs from the store with a 60 second lease. Several workers can run. Ordering between runs is not guaranteed and is not needed.
- The lease is not renewed while a job runs. A job that takes longer than 60 seconds can be leased by a second worker. The graph checkpoint and the unique effect key keep the outcome correct, and the model calls of the overlap are paid twice. The local-model profile runs one worker for that reason. A lease heartbeat is the fix and is not built.
- A job is attempted at most three times, whatever the error. The usage counters live in the run state and are saved with a checkpoint, so an attempt that dies between checkpoints does not count against the run budget. The worst case is three times the budget.
- A run that waits for review uses no worker and no memory.
- The search index is built in memory in each gateway process from the policy table, and rebuilt when the corpus revision changes.

What would have to change, in the order the limits would be reached (assumptions, not measurements):

1. **Search index.** An in-memory index per process is fine for hundreds of policy versions. For a large corpus it should move to a search service or to Postgres with a vector extension, so that processes share one index and updates do not need a rebuild.
2. **Model capacity.** The model call dominates run time (see below). Worker count should follow the model endpoint's concurrency limit, with the job queue absorbing bursts.
3. **Job queue.** Polling the jobs table every 250 ms is simple and puts a constant small load on the database. Past a few dozen workers a notification or a queue service would be cheaper.
4. **Checkpoint size.** Checkpoints hold retrieved passages. With long documents they should hold references and the packet should be stored once.

## Capacity and cost assumptions

Measured on one laptop (AMD Ryzen 7 8845HS, 12 logical processors available to WSL, CPU inference). These are not production measurements.

| Quantity | Value | Source |
| --- | --- | --- |
| Harness time per run without a language model | See `docs/load-test.md` | `make load-test`, scripted stand-in |
| Run time with the local 1.5B model on CPU | See `evals/reports/dev-local-model.md` | `make eval-model` |
| Model calls per contractor-support run | 2 to 3 in the offline profile (one or two retrieval turns, one write). Up to 4 in the local-model profile, which adds the coverage step | Run usage counters |
| Model calls per desk run | 1, or 0 when code declines | Run usage counters |
| Tokens per run | See the usage table in each evaluation report | Run usage counters |

Spend limits use illustrative prices set in `harness.py`. They are there to exercise the budget code and do not reflect any provider's price list. For a hosted model the per-run cost is roughly `(input tokens x input price) + (output tokens x output price)`; with the token counts above the input side dominates, so the evidence budget is the main cost control.

Target deployment sizing in `infra/aws/variables.tf` (0.5 vCPU and 1 GiB per task, two API tasks, two gateway tasks, one worker) is a starting assumption for the offline profile. It has not been load tested on AWS.

## Deployment and rollback

- Images are tagged with a commit id and the registry rejects tag reuse.
- A deployment replaces tasks only when new tasks pass their health checks. The ECS deployment circuit breaker stops a failing deployment and keeps the previous task set (configured, not exercised).
- Rolling back is deploying the previous image tag. The schema is created by the application at start and has had one version, so no migration tooling exists yet. Before a second schema version, migrations need to be explicit and backward compatible for one release.
- Local rollback exercise: [docs/rollback-exercise.md](../rollback-exercise.md).

## Open questions

1. **Identity.** The demo trusts an `X-Demo-User` header. A real deployment needs sign-in at the load balancer or in the API, and role assignment from a directory.
2. **Database ownership.** The Terraform example expects an existing Postgres instance and a secret with its URL. Whether the application gets its own instance is a cost and isolation decision.
3. **Model hosting.** The local model is small and often wrong on hard cases (see the evaluation report). Which hosted or self-hosted model to use, and what data may be sent to it, is undecided. The adapter interface is the place it would plug in.
4. **Reviewer workload.** There is no assignment, queueing or escalation for reviews. Expiry is fixed at 15 minutes for the demo.
5. **Policy and record authoring.** Policies, ledgers and rules arrive from a generator. A real system needs an editing and publishing flow with its own review, and a feed from the accounting system for ledgers.
6. **Trace export.** Spans go to local files. Export to a collector is described in [observability](../observability.md) and not wired.
