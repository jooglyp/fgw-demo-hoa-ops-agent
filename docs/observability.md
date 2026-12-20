# Observability

All data is synthetic.

## What is implemented and tested

**Traces.** Every component creates OpenTelemetry spans. The trace context travels from the API request to the job row, from the job to the worker's graph nodes, and from the worker to the tool gateway in the `traceparent` HTTP header. One run is one trace.

| Span | Created by | Attributes |
| --- | --- | --- |
| `api.submit`, `api.decide` | API | none beyond the defaults |
| `run.submit`, `run.process` | Service | run id, job kind |
| `node.<name>` | Supervisor graph | run id |
| `model.call` | Model wrapper | model id, role, input tokens, output tokens, tool calls requested |
| `mcp.tool.<name>` | Tool gateway | tool name, hit count, error code |
| `approval.decide`, `executor.execute` | Approval code | run id, decision action |

Spans are written to JSON Lines files under `var/traces`, one file per process. `approval-agent trace` prints latency percentiles and error counts per span name, or one trace as a tree.

**Free text stays out.** Span attributes pass through `telemetry.safe_attrs`, which keeps numbers and short strings and replaces anything long or structured with a note of its length or type. Audit events store ids, counts and reason codes. `tests/integration/test_telemetry_and_api.py` runs a request and fails if any word sequence from the request or the policy appears in a span or an audit event. The evaluation counts the same thing as failure mode FM-TEL-01, a hard stop.

**Usage counters.** Each run stores model calls, tool calls, tokens, elapsed seconds and assumed spend. The limits in `harness.py` are checked against these counters, and the counters survive a restart because they are part of the checkpointed state.

**Audit trail.** An append-only table with one row per event: submission, pre-model check, retrieval, packet assembly, draft, validation, review request, decision, refusal, execution, duplicate execution.

**Health.** `/healthz` reports that the process is alive. `/readyz` checks the store, the search index and the job loop.

## A sample trace

Printed by `make demo` on 2026-12-20, on one laptop. The scripted stand-in replaces the model, so the `model.call` durations are not model latency. This is the run from step 6 of the demo: a reviewer approves a proposal after the policy it cites was replaced, and the executor refuses.

```text
trace e88c484bcae64ec084b0787253f1ab86
  - run.submit 0.685 ms
    - run.process 192.379 ms job.attempt=1 job.kind=start
      - node.eligibility 19.425 ms run.status=running
      - node.retrieve 70.464 ms
        - model.call 0.047 ms model.role=retrieval tokens.input=124 tokens.output=19 tool_calls.requested=1
        - mcp.tool.search_documents 1.064 ms hits.count=8
        - model.call 0.027 ms model.role=retrieval tokens.input=577 tokens.output=1 tool_calls.requested=0
      - node.assemble 19.447 ms
      - node.write 21.801 ms
        - model.call 0.082 ms model.role=proposal tokens.input=1128 tokens.output=182
      - node.validate 28.995 ms run.status=awaiting_review
    - approval.decide 1.349 ms decision.action=approve
    - run.process 57.132 ms job.attempt=1 job.kind=resume
      - node.execute 36.252 ms run.reason=EVIDENCE_CHANGED run.status=refused
        - executor.execute 35.418 ms ERROR error.code=EVIDENCE_CHANGED
```

The audit trail of the same run:

```text
request.submitted      tech-ana             {"request": {"doc_id": "REQ-87AE...", "version": 1}, "scopes": ["facilities"]}
eligibility.checked    policy               {"allowed": true, "codes": []}
retrieval.completed    retrieval_specialist {"chunk_ids": ["POL-7414@v1#w60o15-1", "POL-7414@v2#w60o15-1", ...]}
packet.assembled       supervisor           {"budget_tokens": 700, "packet_id": "pkt_a754...", "selection": [...]}
proposal.drafted       proposal_writer      {"attempts": 1, "outcome": "propose"}
proposal.validated     validator            {"issues": [], "ok": true}
review.requested       supervisor           {"proposal_digest": "d88f9643...", "proposal_id": "prop_d..."}
decision.recorded      steward-cy           {"action": "approve", "approval_id": "appr_cd93...", "expires_at": "2031-03-14T09:15:01Z"}
execution.refused      executor             {"approval_id": "appr_cd93...", "code": "EVIDENCE_CHANGED"}
run.finished           supervisor           {"reason": "EVIDENCE_CHANGED", "status": "refused"}
```

The recovery decision for this failure is a fresh review: a new run on the same request retrieves the policy version that is now in force, and the reviewer decides on that proposal. The demo shows it executing. Dates are in 2031 because the fixtures use a fixed fictional clock.

Print one yourself with `uv run approval-agent trace --dir var/demo/traces --trace-id <id>` after `make demo`.

## What is design only

None of the following is wired or tested. Each entry names the integration point in the code.

| Target | How it would connect | Integration point |
| --- | --- | --- |
| OpenTelemetry collector | Add an OTLP span exporter next to the JSONL exporter | `telemetry.init_tracing` |
| AWS X-Ray and CloudWatch | Run the AWS Distro for OpenTelemetry collector as a sidecar; export OTLP to it. Container logs already go to CloudWatch Logs in the Terraform example | `telemetry.init_tracing`, `infra/aws/main.tf` task definitions |
| Langfuse or a similar LLM trace viewer | Export the `model.call` spans over OTLP. Prompts and outputs are deliberately absent from spans, so a viewer would show timing, tokens and structure. Sending prompt text would be a separate decision with its own data review | `models/base.py` `MeteredModel` |
| Metrics and alerts | Derive from audit events: failed runs by reason code, refusals by reason code, time waiting for review, queue depth from the jobs table | `store.list_audit`, `store.job_counts` |
| Azure Monitor, Google Cloud Trace | Same OTLP exporter, different collector configuration | `telemetry.init_tracing` |

## Suggested alerts (design only)

| Signal | Condition | Why |
| --- | --- | --- |
| Failed runs | Share of runs ending `failed` above the recent baseline for 10 minutes | Model, prompt or gateway problem |
| `MALFORMED_OUTPUT_*` | Any sustained rise | Model or prompt changed |
| Jobs queued | Oldest queued job older than a few minutes | Workers are down or too few |
| Refusals with `RESOURCE_CHANGED` or `EVIDENCE_CHANGED` | Sustained rise | Reviews take longer than requests or policies stay stable |
| Blocked requests | Sudden rise | Abuse, or a pre-model rule that is too broad |
