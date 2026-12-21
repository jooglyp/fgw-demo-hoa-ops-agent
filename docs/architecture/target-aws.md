# Target design on AWS

Status: **design only**, except where a row says the Terraform example covers it. The Terraform example is validated and has never been applied. Nothing on this page has run in a cloud account, and no number on this page was measured in one.

The container diagram for this design is in the [overview](overview.md#containers-target-on-aws-design-only).

## From local to cloud

| Concern | Local, tested | Target on AWS | In the Terraform example |
| --- | --- | --- | --- |
| Entry point | Browser to `127.0.0.1:8080` | Internal Application Load Balancer with HTTPS in front of the FastAPI service | Yes |
| Sign-in | Demo header | OIDC sign-in at the load balancer (for example IAM Identity Center or Cognito), user and groups passed to the API as verified claims | No |
| API, worker, gateway | One process, or three containers under compose | Three ECS Fargate services from one image | Yes |
| Shared state | SQLite, or Postgres under compose | RDS for PostgreSQL in private subnets, encrypted, with automated backups | No. The example takes a secret with the connection URL |
| Search index | In memory per process | Postgres with the pgvector extension, so every task reads one index | No |
| Evaluation artifacts and baselines | `var/runs`, `evals/baselines` | S3 bucket with versioning, written by the pipeline's role | No |
| Secrets | None needed | Secrets Manager, read by the ECS execution role only | Role and policy: yes. Secret: no |
| Logs | Console | CloudWatch Logs, one group per service, 30 day retention | Yes |
| Traces | JSONL files | OpenTelemetry collector sidecar exporting to X-Ray | No |
| Language model | Local llama.cpp model | A hosted model endpoint behind the model adapter. Which one is an open question | No |

## How the parts behave under load and failure

**Ingress and load balancing.** The load balancer is internal, terminates TLS and forwards to API tasks in at least two availability zones. Target health uses `/readyz`, which checks the store and the search index, so a task that cannot reach the database receives no traffic. The tool gateway is not behind the load balancer; workers reach it by a private DNS name.

**Worker scaling.** Workers pull jobs; nothing pushes to them. The scaling signal is the age of the oldest queued job and the number of queued jobs, both readable from the jobs table and publishable as a CloudWatch metric. Worker count has an upper limit set by the model endpoint's concurrency, because every active job holds one model request at a time.

**Backpressure.** The API accepts a request by writing a job and returns 202. If workers fall behind, the queue grows and requests wait; nothing is dropped. Two limits would be added before real use: a maximum queue depth above which the API answers 429, and a per-requester submission rate limit. Neither exists today. Per-run caps on steps, calls, tokens and time already stop a single run from holding a worker indefinitely.

**Isolation.** Each run gets its own session token with the requester's scopes, valid for minutes and revoked after retrieval. Tasks run as a non-root user with a read-only root file system and no Linux capabilities. The API, the worker and the gateway share one security group in the example; splitting it into three would let the network enforce that only workers reach the gateway and only the load balancer reaches the API.

**Encryption.** In transit: HTTPS at the load balancer, TLS to RDS (to be required in the connection URL). Traffic between the load balancer and tasks and between workers and the gateway is plain HTTP inside the VPC in the example; service-to-service TLS is a known gap. At rest: ECR encryption is set in the example; RDS, S3 and log group encryption with a customer-managed key are assumed and not written.

**Least privilege.** The execution role may pull one image, write to three log groups and read one secret. The task role has no permissions because the application calls no AWS API. If a hosted model on Bedrock were used, the worker's task role would gain permission to invoke one model id, and the API and gateway roles would stay empty. That is a reason to give each service its own task role.

**Recovery.** A task that dies is replaced by ECS. A job whose worker died becomes runnable when its lease ends and continues from the last checkpoint. The executor's effect is keyed, so a repeat cannot apply twice. Database recovery relies on RDS backups; the recovery point and time objectives are not decided.

## Delivery (design only)

1. A pull request runs the CI workflow in this repository. It needs no credentials.
2. On merge, a build job would assume an AWS role through GitHub's OIDC provider, with the role's trust policy limited to this repository and the main branch. No long-lived keys are stored in GitHub. The job pushes an image tagged with the commit id.
3. A person approves the deployment in a protected GitHub environment. This is the manual approval boundary.
4. The deploy job runs `terraform plan` and `apply` with the new image tag. ECS starts new tasks, waits for health checks and stops the old ones. The circuit breaker rolls back if the new tasks do not become healthy.

Before the first real deployment this needs remote Terraform state with locking, and a separate role for plan (read-only) and apply.

## Rollout of a model or prompt change (design only)

A change to the model, a prompt or a retrieval setting changes behaviour without changing the code path, so health checks will not catch a bad one.

1. **Offline first.** The change must pass the development comparison against the accepted baseline, and the held-out run for the candidate. This exists today.
2. **Shadow.** Run the candidate configuration on a copy of incoming requests with execution disabled, and compare its proposals with the current configuration's: same policy, same proposed change, abstention agreement. Proposals from the shadow are never shown to reviewers.
3. **Canary.** Send a small share of requests to the candidate. Reviewers see its proposals like any other.
4. **Signals to watch.** Share of runs ending `failed`, by reason code. Share of proposals rejected by reviewers. Share of abstentions. Share of executions refused as outdated. Tokens and model latency per run. Share of blocked requests.
5. **Rollback triggers.** Any hard-stop failure mode observed in production. A rise in validation failures or reviewer rejections beyond an agreed margin over the previous week. Rolling back is redeploying the previous configuration; runs waiting for review keep their proposals, and the executor's checks still apply.

**Drift.** The synthetic cases do not drift; real requests would. Useful signals are the share of requests for which retrieval finds no policy in scope, and a periodic human-reviewed sample of proposals graded with the same rubric as `evals/RUBRIC.md`. Reviewed production cases would be added to the evaluation set after removing anything sensitive.

## Managed agent services (design only)

The local adapters in this repository could be replaced by managed services. This table is a mapping of responsibilities, written from public documentation. None of it was built or tested, and service features change.

| Responsibility | Local, tested | Managed counterpart on AWS |
| --- | --- | --- |
| Run the agent loop | Worker process with LangGraph and a Strands agent | Amazon Bedrock AgentCore Runtime hosting the same graph |
| Tool endpoint with per-caller scope | MCP gateway with per-run session tokens | AgentCore Gateway exposing the search tool over MCP, with inbound authorisation |
| Caller identity for tools | Session token resolved to scopes in the store | AgentCore Identity for workload identity and delegated access |
| Run state | LangGraph checkpoints in Postgres | Keep in Postgres. AgentCore Memory fits conversation memory, which this system does not have |
| Input screening before the model | `policy.py` pre-model check | Amazon Bedrock Guardrails for content and prompt-attack filters, in addition to the deterministic check |
| Tool-call authorisation rules | Role and scope checks in the tool registry | Policy controls in AgentCore, if available in the chosen region |
| Model | llama.cpp or an OpenAI-compatible endpoint | A model on Amazon Bedrock behind a third adapter |

What would stay as application code in any case: the decision record, the executor and its checks, the evidence packet rules and the evaluation kit. Those are the parts that make an approval mean something, and they should not depend on a provider.

## Components considered and left out

| Component | Why it is not in the design |
| --- | --- |
| API Gateway | The users are inside one organisation's network. An internal load balancer with OIDC sign-in is enough. API Gateway would matter for public clients, usage plans or per-client throttling |
| SQS between API and workers | The jobs table gives leases, retries and an audit of attempts in the same transaction as the run row. A queue becomes worth it when polling load or worker count grows (see scaling notes) |
| DynamoDB for session tokens | Tokens are few and short-lived, and the gateway already reads Postgres. A second store would add a consistency question for no gain at this size |
| A dedicated vector database | The corpus is small and versioned in Postgres. pgvector keeps documents, versions and vectors in one place |
| Step Functions for the run | The graph already checkpoints and resumes. Step Functions would duplicate the state machine and split the trace |
| Kubernetes | Three small services with no node-level needs |
| A reranker | Measured on the development split with no gain (see the retrieval comparison report) |

## Cost drivers (not estimates)

No cloud cost was measured. The items that would dominate, in likely order: model tokens per run (about 3,000 with the local configuration, mostly input), the always-on tasks (five in the example's defaults), the load balancer, the database instance, and log volume. The evidence budget and the number of retrieval turns are the settings that move the first item.
