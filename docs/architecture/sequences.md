# Sequences

All data is synthetic. Every path on this page is covered by a test under `tests/regression` or by `make demo`.

## Success path, contractor support

```mermaid
sequenceDiagram
  autonumber
  actor Requester
  actor Reviewer
  participant API
  participant Store
  participant Worker
  participant Gateway as Tool gateway
  participant Model

  Requester->>API: POST /api/requests
  API->>Store: save request v1, run, job
  API-->>Requester: 202 run id
  Worker->>Store: lease job
  Worker->>Worker: pre-model check (no model call)
  Worker->>Store: create session token for this run
  Worker->>Model: retrieval turn (tools offered)
  Model-->>Worker: call search_documents
  Worker->>Gateway: search_documents + bearer token
  Gateway->>Store: resolve token to scopes, read policies
  Gateway-->>Worker: passages inside the requester's scopes
  Worker->>Store: revoke session token
  Worker->>Worker: build evidence packet under the token budget
  opt local-model profile
    Worker->>Model: coverage step, pick one policy or none
    Model-->>Worker: choice and matching term, checked by code
  end
  Worker->>Model: write proposal from the packet
  Model-->>Worker: typed draft
  Worker->>Worker: validate draft against packet and store
  Worker->>Store: save proposal, checkpoint, status awaiting_review
  Reviewer->>API: GET run (proposal, passages, diff)
  Reviewer->>API: POST decision (approve, proposal digest)
  API->>Store: save decision record, enqueue resume job
  Worker->>Store: lease job, load checkpoint
  Worker->>Store: executor rechecks, applies effect once
  Worker->>Store: status executed, audit event
```

The run stops between steps 17 and 20 for as long as the reviewer needs. The worker holds nothing in memory during that time. Any worker can pick the run up again from the checkpoint.

## Success path, desk workflows

Financial analysis, grant writing and email analysis use the same graph. The retrieve step reads records by id, and no tool gateway or session token is involved.

```mermaid
sequenceDiagram
  autonumber
  actor Requester
  actor Reviewer
  participant API
  participant Store
  participant Worker
  participant Model

  Requester->>API: POST /api/finance/variance, /api/grants/section or /api/email/triage
  API->>Store: save request v1, run, job
  API-->>Requester: 202 run id
  Worker->>Store: lease job
  Worker->>Worker: pre-model check (no model call)
  Worker->>Store: read the records in force (ledger and rule, programme and estimate, routing rules)
  Worker->>Worker: compute what code owns (variance and flag, eligibility and amount)
  alt code cannot propose (zero budget, closed window, unknown id)
    Worker->>Store: status abstained with a reason code, no model call
  else
    Worker->>Model: one call with the evidence, typed draft back
    Worker->>Worker: decline or validate (numbers in evidence, quote in email, amount equals computed)
    Worker->>Store: save proposal, checkpoint, status awaiting_review
    Reviewer->>API: POST decision (treasurer, board or approver)
    Worker->>Store: executor rechecks every cited record, applies effect once
  end
```

Test: `tests/regression/test_desk_workflows.py`.

## Failure and recovery paths

### Worker stops in the middle of a run

```mermaid
sequenceDiagram
  participant W1 as Worker A
  participant Store
  participant W2 as Worker B
  W1->>Store: lease job (lease lasts 60 s)
  W1->>Store: checkpoint after each finished node
  Note over W1: process is killed
  W2->>Store: lease job after the lease expires
  W2->>Store: load latest checkpoint
  W2->>W2: continue at the first unfinished node
  W2->>Store: finish run
```

Finished nodes are not run again. A node that was interrupted is run again from its start, so every node is written to be safe to repeat. The one node with a side effect is the executor, and its effect has a unique key (see below). Test: `tests/regression/test_worker_restart.py`.

### Approval arrives twice, or two workers execute at once

```mermaid
sequenceDiagram
  participant W1 as Worker A
  participant W2 as Worker B
  participant Store
  W1->>Store: begin, insert effect (key = proposal digest)
  W2->>Store: begin, insert effect with the same key
  Store-->>W1: committed, change applied
  Store-->>W2: unique key violation
  W2->>Store: read the existing effect, report duplicate
```

The key is the proposal digest, a hash of the workflow, the action, the request version, the proposed field values, the cited document versions and the claims. The effect row, the new request version and the consumed approval are written in one transaction. The second attempt changes nothing and reports the first result. Test: `tests/regression/test_duplicate_execution.py`.

### Request or evidence changes after approval

```mermaid
sequenceDiagram
  actor Reviewer
  actor Requester
  participant API
  participant Store
  participant Worker
  Reviewer->>API: approve proposal for request v1
  Requester->>API: edit request (v2)
  API->>Store: save v2, invalidate approvals for the request
  Worker->>Store: executor rechecks
  Store-->>Worker: approval invalidated, resource changed
  Worker->>Store: status refused, audit event with reason code
  Reviewer->>API: fresh review
  API->>Store: new run on request v2
```

The executor compares the approved request version and proposal digest with the store, and checks that every cited document version is still in force: the policy for contractor support, the ledger and the rule for a budget flag, the programme, estimate and fact sheet for a grant section, the routing rules for an email. It then asks the workflow to validate the stored proposal again and to state what it would propose now. If anything differs, the run ends as `refused` and a new run is needed. A corrected ledger, a grant window that closed and new routing rules are each covered. Tests: `tests/regression/test_stale_approval.py`, `tests/regression/test_desk_workflows.py`.

### Model output is malformed or unsupported

| What happens | Response | Result |
| --- | --- | --- |
| Reply is not JSON or does not match the draft contract | Retry with the rejection reason, at most two retries | After that the run fails with `MALFORMED_OUTPUT_*`. No proposal exists. |
| Draft cites a passage that is not in the packet, or omits a citation | No retry | Run fails with `VALIDATION_FAILED:<code>`. No proposal exists. |
| Draft includes an approval or execution field, a budget flag or an inbox queue | Contract rejects unknown fields | Handled as malformed output. |
| Note or grant sentence states a number that is not in the cited evidence, or a grant amount differs from the computed one | No retry | Run fails with `VALIDATION_FAILED:<code>`. No proposal exists. |
| Email quote is not in the email, or shares fewer than two words with the rule of the chosen category | No retry | Run ends as `abstained` with the reason code. The email stays with a person. |
| Model keeps calling tools | Tool turn cap, repeated-call stop, token and time caps | Retrieval ends with what was found, or the run fails with `BUDGET_*`. |

Test: `tests/regression/test_malformed_output.py`.

### Tool gateway or database is unreachable

A transient failure returns the job to the queue. A job is attempted at most three times, then the run fails with `RETRIES_EXHAUSTED:<code>`. The API's readiness endpoint reports the store and the worker, so a load balancer stops sending traffic to a task that cannot reach the database. The runbook covers what to check: [runbook](../runbook.md).
