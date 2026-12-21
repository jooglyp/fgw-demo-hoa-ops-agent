# Runbook: a spike in failed requests

All data is synthetic. This runbook is written against the local stack and uses commands that exist in this repository. The AWS equivalents at the end are a design and have not been run.

## What "failed" means

A run ends in one of these states. Only two of them are failures.

| Status | Meaning | Is it a failure |
| --- | --- | --- |
| `executed` | Approved and applied | No |
| `rejected` | Reviewer said no | No |
| `blocked` | Pre-model check stopped the request | No, unless the share of blocked requests jumps |
| `abstained` | No policy covered the request, a budget line or grant project could not be proposed, or an email fitted no category | No, unless the share jumps. The reason code says which rule or step declined |
| `refused` | Executor refused an outdated or invalid approval | Working as intended; a jump means requests, policies or records such as ledgers are changing during review |
| `failed` | Output contract, validation, budget or retry failure | Yes |
| stuck in `queued` or `running` | No worker is taking jobs | Yes |

## Step 1: is the service up

```bash
curl -s http://127.0.0.1:8080/readyz
```

`ready: false` with `store: false` means the API cannot reach the database. `worker: false` means the embedded job loop has stopped. In compose, also run `docker compose ps`: the worker has its own health check based on a heartbeat file.

## Step 2: what are the runs failing with

Every failed run stores a reason code. Count them:

```bash
curl -s -H "X-Demo-User: board-dee" http://127.0.0.1:8080/api/runs \
  | python -c "import sys,json,collections; print(collections.Counter((r['status'], (r.get('outcome') or {}).get('reason')) for r in json.load(sys.stdin)).most_common())"
```

| Reason code | Likely cause | What to check |
| --- | --- | --- |
| `RETRIES_EXHAUSTED:GATEWAY_UNREACHABLE` | Tool gateway is down or its address is wrong | Gateway health, `HOA_OPS_AGENT_GATEWAY_URL`, allowed hosts setting |
| `RETRIES_EXHAUSTED:RETRIEVAL_AGENT_ERROR` | Error inside the retrieval agent loop | Worker log for the error class; model endpoint health |
| `RETRIES_EXHAUSTED:UNEXPECTED_ERROR:<class>` | A defect: an exception no code path expected, three times in a row | The class name in the code, the `run.failed` audit event, the worker log. The message is not stored because it can quote a prompt |
| `MALFORMED_OUTPUT_NOT_JSON`, `MALFORMED_OUTPUT_SCHEMA_MISMATCH` | The model stopped following the output contract | Was the model or the prompt changed? Compare the harness manifest of a failing run with a good run |
| `VALIDATION_FAILED:<code>` | Draft was well formed and not supported by the evidence | Which code dominates, and in which workflow (`/api/runs` lists the workflow of each run). `MISSING_REQUIRED_CLAIM`, `CITATION_NOT_IN_PACKET`, `NUMBER_NOT_IN_EVIDENCE` and `AMOUNT_DIFFERS_FROM_COMPUTED` point at the prompt or the model; `POLICY_NOT_IN_FORCE` points at the corpus |
| `BUDGET_TOKENS`, `BUDGET_CONTEXT_WINDOW` | Prompts grew | Evidence budget, chunk size, number of retrieval turns |
| `BUDGET_TIME` | Model is slow | `model.call` latency in the trace summary |
| `BUDGET_MODEL_CALLS`, `BUDGET_TOOL_CALLS` | Model is looping | Tool call count per run in the trace summary |

Each run view (`GET /api/runs/{id}`) includes the harness manifest: prompt ids with content hashes, model adapter, retrieval settings and limits. Two runs with different manifests were produced by different configurations.

## Step 3: where is the time or the error

```bash
uv run hoa-ops-agent trace                      # latency and error count per span name
uv run hoa-ops-agent trace --trace-id <id>      # one run as a tree
```

The trace id is in the run view. One trace covers the API request, the worker's graph nodes, each model call and each tool call in the gateway. Look for the span with the error status or the large duration.

Spans and audit events carry identifiers, counts and reason codes. They do not carry request text or policy text, so they are safe to paste into a ticket.

## Step 4: contain

| Situation | Action |
| --- | --- |
| A deployment caused it | Roll back to the previous image tag (see below). Runs waiting for review are unaffected: their state is in the store. |
| The model endpoint is failing | Leave the queue alone. Jobs are retried three times and runs then fail closed; no proposal is created from a failed run. Resubmit after the endpoint recovers. |
| The gateway is down | Restart it. Queued jobs are retried. |
| Workers are down | Start a worker. Leases expire after 60 seconds and another worker continues from the checkpoint. |
| Failures come from one kind of request | That is a quality problem. Add the request to the evaluation cases, then change the prompt or retrieval and compare with the baseline. |

What not to do: do not edit run or approval rows by hand to "unstick" a run, and do not re-enqueue a resume job for an approval that was refused. Start a fresh review instead (`POST /api/runs/{id}/fresh-review`).

## Step 5: confirm recovery

- `/readyz` returns 200.
- New runs reach `awaiting_review`, `abstained` or `blocked`.
- `make regression` passes against the build that is now running.
- The count of `failed` runs stops growing.

## Rollback

Local compose stack:

```bash
git checkout <previous-commit>
docker compose up --build --detach --wait
python scripts/smoke.py http://127.0.0.1:8080
```

A recorded local exercise is in [rollback-exercise.md](rollback-exercise.md).

AWS (design only): deploy the previous image tag by setting `image_tag` to the earlier commit id. The ECS deployment circuit breaker is configured to stop a deployment whose tasks do not become healthy and to keep the previous tasks running.

## After the incident

Write down the reason codes and counts, the manifest difference between good and bad runs, and the trace id of one example. If the cause was a change to a prompt, a model or retrieval, add a regression case for it under `evals/` before making the next change.
