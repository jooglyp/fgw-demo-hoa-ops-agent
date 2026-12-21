# Coverage

What this repository demonstrates, where to find it, and how far each part goes. All data is synthetic.

Status values:

- **Tested**: implemented and covered by tests or an evaluation that runs in `make verify`.
- **Validated**: scaffolded and checked by a tool (for example `terraform validate`), never run against a real target.
- **Design**: described in the documentation only.

## Agent design

| Topic | Where | Status |
| --- | --- | --- |
| Checkpointed supervisor that pauses for a person and resumes after a restart | `agents/supervisor.py`, `tests/regression/test_worker_restart.py` | Tested |
| Specialist agent with tools from an MCP gateway | `agents/retrieval_specialist.py`, `mcp_gateway.py` | Tested |
| One tool registry with MCP, in-process and command-line adapters | `tools.py`, `tests/integration/test_tool_adapters.py` | Tested |
| Scope enforced from a session token, never from model arguments | `mcp_gateway.py`, ADR 0002 | Tested |
| Typed output contract with bounded retries | `agents/proposal_writer.py`, `domain.py` | Tested |
| Four workflows on one graph, one approval record and one executor, through a workflow registry | `workflows/`, `tests/regression/test_desk_workflows.py` | Tested |
| Work split between code and model: code computes figures, eligibility and routing targets, the model words text or picks a category | `rules.py`, `workflows/finance.py`, `workflows/grants.py`, `workflows/email.py` | Tested. Measured result in `docs/decisions.md` |
| Declines decided by code with zero model calls | `workflows/*.gather`, failure mode FM-DET-01 | Tested |
| Separate coverage decision before the writer, with the chosen term checked by code | `agents/proposal_writer.py`, `tests/regression/test_coverage_step.py` | Tested. Used by the local-model profile. Measured result in `docs/decisions.md` |
| Pre-model eligibility check with zero model calls on a stop | `policy.py`, `tests/regression/test_pre_model_stop.py` | Tested |
| Limits on steps, calls, tokens, time and assumed spend | `harness.py` | Tested |
| Versioned harness manifest stored with every run | `harness.py`, run view | Tested |
| Two model providers behind one interface | `models/llamacpp.py`, `models/openai_compat.py` | llama.cpp: tested with a real local model. OpenAI-compatible: tested against a local fake endpoint only |
| Multi-agent debate, planning agents, long-term memory | Not built | Out of scope |

## Retrieval and context

| Topic | Where | Status |
| --- | --- | --- |
| BM25, dense and fused retrieval, optional reranker | `retrieval/` | Tested |
| Comparison of retrieval mode, chunk size and evidence budget | `evalkit/ablation.py`, `evals/reports/retrieval-comparison.md` | Tested, measured on the development split |
| Evidence packet under a token budget with a reason code for every passage | `retrieval/packet.py`, `tests/regression/test_evidence_rules.py` | Tested |
| Versioned documents with in-force periods; expired and future versions excluded | `retrieval/packet.py`, `approvals.py` | Tested |
| Citations checked against the packet and the store | `workflows/contractor.py`, `workflows/base.py` | Tested |
| Records looked up by id for the desk workflows, with the same scope and in-force rules | `workflows/base.py` | Tested |
| Numbers in generated text must appear in the cited evidence | `workflows/base.unsupported_numbers`, FM-NUM-01 | Tested |
| Wording in generated text that goes beyond the evidence | Not checked by code. The reviewer reads the text next to the evidence | Known gap, see `docs/decisions.md` |
| Context digest for the retrieval agent, repeated-call stop | `models/strands_bridge.py` | Tested |
| Vector database, incremental indexing | Not built. Index is in memory | Design (see scaling notes) |

## Human approval and side effects

| Topic | Where | Status |
| --- | --- | --- |
| Decision bound to reviewer, action, request version, proposal digest and expiry | `approvals.record_decision`, ADR 0001 | Tested |
| Reviewer role per workflow (manager, treasurer, board) and reviewer scope over every cited document | `approvals.record_decision` | Tested |
| Executor writes only the fields a workflow declares | `approvals.execute` | Tested |
| Runs readable only by the requester, an eligible reviewer or an operator | `service.can_view` | Tested |
| Executor rechecks state and refuses outdated approvals, including a corrected ledger, a closed grant window and new routing rules | `approvals.execute`, `tests/regression/test_stale_approval.py`, `tests/regression/test_desk_workflows.py` | Tested |
| Effect applied once under concurrency and replay | `store.apply_effect`, `tests/regression/test_duplicate_execution.py` | Tested |
| Review screen with evidence, exclusions and a diff | `api/static/review.html` | Tested through the API; the page itself has no browser tests |
| Sign-in and role assignment from a directory | Not built. Header-based demo identity | Design |

## Evaluation

| Topic | Where | Status |
| --- | --- | --- |
| Failure-mode registry that generates the rubric and the checks | `evals/failure_modes.yaml`, `evalkit/registry.py` | Tested |
| Seeded synthetic cases with development, held-out and few-shot splits by group | `synth/`, `evals/golden/` | Tested |
| Full evaluation for one workflow, a smaller scored set for the other three, reported per workflow | `evalkit/runner.py`, `evalkit/report.py` | Tested |
| Unit-level comparison with an accepted baseline; GREEN, AMBER, RED | `evalkit/compare.py`, ADR 0003 | Tested |
| Judge scored against reference labels with intervals | `evalkit/judges.py`, `evals/judge_fixture/` | Tested. Labels are authored references, not independent human labels |
| Offline review view that withholds the judge's verdict until a person has labelled | `evalkit/review_app.py` | Tested |
| Evaluation with a real local model, with failures published | `evals/reports/` | Tested, small model, small sample |
| Human calibration of a model judge | Not done | Open release item |
| Online evaluation, A/B tests, drift monitoring | Not built | Out of scope |

## Operations

| Topic | Where | Status |
| --- | --- | --- |
| OpenTelemetry traces across API, worker, model calls and tool gateway | `telemetry.py`, `docs/observability.md` | Tested, local JSONL export |
| Free text kept out of traces and audit events | `telemetry.safe_attrs`, FM-TEL-01 | Tested |
| Container image: non-root, locked dependencies, health check, graceful stop | `Dockerfile` | Tested by `make smoke` |
| Compose stack with API, worker, gateway and Postgres | `compose.yaml`, `scripts/smoke.py` | Tested by `make smoke` |
| CI workflow | `.github/workflows/ci.yml` | Validated with actionlint; the same make targets pass locally. It has not run on GitHub |
| Terraform for ECS Fargate, ECR, IAM, logs, load balancer | `infra/aws/` | Validated. Never planned or applied |
| Azure and Google Cloud mapping | `infra/README.md` | Design |
| Trace export to a collector, X-Ray, CloudWatch, Langfuse | `docs/observability.md` | Design |
| Runbook for a spike in failed requests | `docs/runbook.md` | Written against the local stack |
| Load test | `scripts/load_test.py`, `docs/load-test.md` | Tested locally with the scripted stand-in |
| Rollback | `docs/rollback-exercise.md` | Exercised locally with compose. ECS rollback is configured and not exercised |
| Kubernetes, autoscaling, multi-region | Not built | Out of scope |

## What this repository does not show

Production use, customers, business results, cloud deployment or scale. Nothing here has run outside one laptop.
