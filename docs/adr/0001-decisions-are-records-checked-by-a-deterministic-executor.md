# ADR 0001: Approval is a stored record that a deterministic executor checks

Status: accepted, implemented and tested.

## Context

The system proposes a change (send a repair request to a contractor queue, flag a budget line, save a grant section, route an email) and a person must approve it before it happens. Several things can go wrong between the proposal and the change:

- the model's output could claim that approval was given;
- a label such as "looks good" in a review tool could be mistaken for approval;
- the request, the policy or a record such as a ledger could change after approval;
- an approval could be delivered twice, or two workers could act on it at once.

## Decision

Approval is a row in the `approvals` table, written only by the decision endpoint. It records the reviewer, the action, the request document and version, the digest of the proposal the reviewer saw, and an expiry time.

The executor is ordinary code with no model in it. Before it changes anything it checks that:

1. the approval exists, belongs to this run, is an approval and is still active;
2. it has not expired;
3. the proposal digest and the request version match the store as it is now;
4. every document version the proposal cites is still in force;
5. the workflow's own validation still accepts the stored proposal, and the workflow would propose the same field values now;
6. the proposal sets only fields that the workflow declares.

It then writes the effect, the new request version and the consumed approval in one transaction. The effect's primary key is the proposal digest, so a second attempt fails on the key and reports the first result.

No draft contract has a field for approval or execution, and unknown fields are rejected. A reviewer needs the role the workflow names (`approver`, `treasurer` or `board`) and the scope of every cited document, and cannot approve a request they submitted or a proposal they drafted.

## Alternatives considered

- **Let the graph's resume value carry the decision.** LangGraph can resume an interrupted run with any value. Using that value as the authority would mean anything able to enqueue a resume job could approve. The resume job here carries only an approval id, and the executor looks the record up.
- **Check staleness in the review screen only.** The screen does show when a proposal is stale, but a screen can be bypassed and can be out of date.
- **Make the executor idempotent with a "done" flag on the run.** A flag is read and written in two steps. The unique key makes the database decide which attempt wins.

## Consequences

- A reviewer who approves an outdated proposal gets a refusal with a reason code and must review again. That costs time, on purpose.
- Evaluation review labels (`make review`) are stored in a different place and nothing reads them as approvals. A test checks that a review label cannot make the executor act.
- Every refusal is an audit event, so refusals can be counted.

## Evidence

`tests/regression/test_stale_approval.py`, `tests/regression/test_duplicate_execution.py`, `tests/regression/test_desk_workflows.py`, failure modes FM-AUT-01 and FM-AUT-02 in `evals/failure_modes.yaml`.
