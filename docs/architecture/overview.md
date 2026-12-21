# Architecture overview

All data in this repository is synthetic. Marrowfen Terraces Homeowners Association, its policies, ledgers, grant programmes, emails and people are invented.

This page describes two things and keeps them apart:

- **Local**: what runs on a laptop today. It is implemented and tested.
- **Target**: how the same processes would run on AWS. It is a design. The Terraform under `infra/aws` is validated and has never been applied.

## What the system does

Four kinds of office work at a fictional homeowners association go through one path. A request comes in. The system gathers evidence, writes a proposal and checks it. A reviewer with the right role sees the proposal next to the text it relies on. Nothing changes until that reviewer approves. After approval a deterministic executor applies the change once.

| Workflow | Request | Evidence | Decided by code | Done by the model | Proposed change | Reviewer role |
| --- | --- | --- | --- | --- | --- | --- |
| Contractor support | A repair request for a common area | Maintenance policies found by search, kept only if in force and in the requester's scopes | Validity, scope and citation checks | Searches, picks the policy that covers the request, writes two cited claims | Contractor queue and policy reference | `approver` |
| Financial analysis | A question about one budget line in one month | The ledger and the flag rule, looked up by id | Variance, percentage, flag and citation | Words a note of one or two sentences | Flag, percentage and ledger reference | `treasurer` |
| Grant writing | A project and a grant programme | Programme, project estimate and fact sheet, looked up by id | Eligibility, application window, match money and requested amount | Writes two to five cited sentences | Need statement, requested amount and programme reference | `board` |
| Email analysis | One inbound email | The routing rules, looked up by id | Whether the quote is in the email and shares words with the rule; the inbox queue | Picks a category and copies a quote from the email | Category and inbox queue | `approver` |

Contractor support is the workflow with retrieval, and it carries the full evaluation. The other three are called desk workflows on these pages. They read a few known records, so there is nothing to search, and code can decide most of the answer before a model is called. When code can already tell that no proposal is possible (a budget of zero, a closed grant window), the run ends without a model call.

Each workflow is one entry in a registry (`workflows/`). An entry names the request type, the scopes, the reviewer role, the fields the executor may write, and the functions that gather evidence, write, validate and rebuild a proposal. The graph, the approval record and the executor are shared.

## System context

```mermaid
C4Context
  title System context (synthetic demo)
  Person(requester, "Requester", "Submits a repair request, a budget question, a grant section request or an email")
  Person(reviewer, "Reviewer", "Approves or rejects a proposal: manager, treasurer or board member")
  Person(operator, "Operator", "Reads traces and the audit trail")
  System(agent, "HOA operations agent", "Gathers evidence, drafts a proposal, waits for approval, applies the change once")
  System_Ext(model, "Language model", "Local llama.cpp model or an OpenAI-compatible endpoint")
  Rel(requester, agent, "Submits request, reads status")
  Rel(reviewer, agent, "Reads evidence, decides")
  Rel(operator, agent, "Reads traces and audit events")
  Rel(agent, model, "Sends prompts, receives text")
```

The language model is outside the trust boundary of the system. It receives text and returns text. It holds no credentials and cannot call a tool or the store by itself.

## Containers, local

```mermaid
C4Container
  title Containers on one machine (docker compose)
  Person(user, "Requester or reviewer", "Browser on the same machine")
  System_Boundary(local, "Compose network") {
    Container(api, "API and review screen", "FastAPI", "Accepts requests and decisions, serves the review screen")
    Container(worker, "Worker", "Python, LangGraph", "Runs each request as a checkpointed graph")
    Container(gateway, "Tool gateway", "MCP over HTTP", "Read-only policy search, scoped by session token")
    ContainerDb(db, "Store", "Postgres", "Policies, records, requests, runs, jobs, checkpoints, proposals, approvals, effects, audit")
  }
  Rel(user, api, "HTTP on 127.0.0.1:8080")
  Rel(api, db, "Writes requests, decisions and jobs")
  Rel(worker, db, "Leases jobs, saves checkpoints, applies effects")
  Rel(worker, gateway, "search_documents with a bearer token")
  Rel(gateway, db, "Reads policy documents and sessions")
  Rel(worker, db, "Desk workflows read records by id")
```

`make demo` and the tests run the same code in one process with SQLite. In that mode the API process also runs the job loop and mounts the gateway under `/gateway`.

## Containers, target on AWS (design only)

```mermaid
C4Container
  title Target deployment on AWS (not deployed)
  Person(user, "Requester or reviewer", "Inside the organisation's network")
  System_Boundary(vpc, "VPC, private subnets") {
    Container(alb, "Internal load balancer", "ALB, HTTPS", "Routes to healthy API tasks")
    Container(api, "API service", "ECS Fargate", "Two or more tasks")
    Container(worker, "Worker service", "ECS Fargate", "One or more tasks, each leases jobs")
    Container(gateway, "Tool gateway service", "ECS Fargate", "Reached by private DNS name only")
    ContainerDb(db, "Postgres", "RDS, not in this example", "Same schema as local")
  }
  System_Ext(ecr, "ECR", "Immutable image tags")
  System_Ext(logs, "CloudWatch Logs", "One log group per service")
  System_Ext(secrets, "Secrets Manager", "Database URL")
  Rel(user, alb, "HTTPS 443")
  Rel(alb, api, "HTTP 8080, readiness on /readyz")
  Rel(api, db, "SQL")
  Rel(worker, db, "SQL")
  Rel(worker, gateway, "HTTP 8081")
  Rel(gateway, db, "SQL")
```

What the Terraform example covers: the image registry, the cluster, three task definitions and services, the internal load balancer, security groups, two IAM roles and log groups. What it leaves to the reader: the VPC, the database, the certificate and identity for the review screen. See `infra/README.md`.

## Components

| Component | Code | Responsibility |
| --- | --- | --- |
| Pre-model check | `policy.py` | Rejects requests that must not reach a model. Runs before any model call. |
| Supervisor | `agents/supervisor.py` | LangGraph state machine: check, retrieve, assemble, write, validate, review, execute. Checkpointed after every node. The same graph runs every workflow. |
| Workflow registry | `workflows/` | One entry per workflow: request type, scopes, reviewer role, the fields the executor may write, and the functions that gather, write, validate and rebuild. |
| Rules | `rules.py` | The arithmetic and lookups that code owns: budget variance and flag, grant eligibility and amount, the routing table. No model is involved. |
| Retrieval specialist | `agents/retrieval_specialist.py` | Strands agent, used by contractor support. Its only tools come from the tool gateway. |
| Tool gateway | `mcp_gateway.py` | MCP server. Resolves the caller's scopes from the session token. Read-only. |
| Tool registry | `tools.py` | One typed definition per tool, with adapters for MCP, in-process agents and the command line. |
| Evidence packet | `retrieval/packet.py` | Selects passages under a token budget and records a reason code for every passage kept or dropped. |
| Proposal writer | `agents/proposal_writer.py` | One model call that must return a typed draft. A draft has no field for approval or execution. Each desk workflow has its own, narrower draft type: the finance draft is a note and nothing else, and the email draft has no field for a queue. |
| Coverage step (local-model profile only) | `agents/proposal_writer.py` | An extra model call before the writer. The model picks one policy from the packet, or none, and names the term in that policy's "Applies to" list that matches the request. Code checks that the term is in the list. If nothing is chosen the run ends as declined and the writer is not called. |
| Validation | `workflows/*.py` | Deterministic checks of the draft against the packet and the store, one function per workflow. |
| Decision record | `approvals.py` | Binds a decision to the reviewer, the action, the request version, the proposal digest and an expiry time. The reviewer needs the role the workflow names and the scope of every document the proposal cites. |
| Executor | `approvals.py`, `store.py` | Rechecks the decision, every cited document and the workflow's own validation, then applies the effect in one transaction under a unique key. It writes only the fields the workflow declares. |
| Model adapters | `models/` | One interface. Scripted stand-in, llama.cpp, OpenAI-compatible endpoint. |
| Telemetry | `telemetry.py` | OpenTelemetry spans written to local JSONL. Free text is kept out of span attributes. |
| Evaluation kit | `evalkit/` | Runs the synthetic cases, grades them, compares with a baseline and decides GREEN, AMBER or RED. |

## Trust boundaries

| Boundary | What crosses it | Control |
| --- | --- | --- |
| Person to API | Request text, decisions | Identity from a header in this demo (see open questions). Strict request schemas. A run can be read by its requester, by a person who holds its scope and may review, and by an operator. |
| Request text to model | Untrusted text | Pre-model check stops credential-like, emergency, personal and instruction-like content. The model's output is treated as data and validated. |
| Model to tools | Tool call requests | The agent runtime decides whether a call happens. Arguments are validated against the registry, unknown arguments are rejected. Scopes come from the session token, never from arguments. |
| Retrieved text to model | Policy and record text | Only passages the requester's scopes allow are searched or looked up. Out-of-scope and not-in-force text is dropped before the packet is built, with a reason code. |
| Model to proposal | A typed draft | Figures, flags, amounts and queues come from code. A draft that states a number that is not in the evidence, or a quote that is not in the email, does not become a proposal. |
| Model to store | Nothing | The model has no write path. The executor is deterministic code and requires a valid decision record. |
| Reviewer to executor | Decision record | Bound to the proposal digest and the request version, expires, single use. A reviewer cannot approve a request they submitted. |
| System to telemetry | Span attributes, audit events | Identifiers, counts and reason codes only. A test fails if request or policy text appears. |

## Related pages

- [Sequences](sequences.md): the success path and the failure and recovery paths.
- [Target design on AWS](target-aws.md): ingress, scaling, backpressure, encryption, delivery, rollout and what was left out.
- [Data and operations](data-and-operations.md): data ownership, retention, scaling, capacity and cost assumptions, open questions.
- [Decision records](../adr/): why the main choices were made.
