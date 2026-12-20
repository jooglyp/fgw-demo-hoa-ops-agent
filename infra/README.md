# Infrastructure example

Status: **scaffolded and validated**. The Terraform under `infra/aws` passes `terraform fmt -check` and `terraform validate`. It has never been planned or applied. No state file, account id or credential exists for it, and nothing in this repository runs in a cloud account.

```bash
make infra-check    # format check, init without a backend, validate
```

## What the AWS example describes

| Resource | File | Notes |
| --- | --- | --- |
| ECR repository | `main.tf` | Immutable tags, scan on push, keeps the last 20 images |
| ECS cluster, three task definitions, three services | `main.tf` | Fargate. API, worker and tool gateway from one image. Non-root user, read-only root file system, all Linux capabilities dropped, container health checks, 30 second stop timeout |
| Deployment safety | `main.tf` | 100 percent minimum healthy, circuit breaker with rollback |
| Private DNS name for the gateway | `main.tf` | Cloud Map namespace. The gateway is not behind the load balancer |
| Internal load balancer | `network.tf` | HTTPS listener, target health on `/readyz` |
| Security groups | `network.tf` | Load balancer to API on 8080; tasks to gateway on 8081; tasks to Postgres on 5432; HTTPS out for image pulls, logs and secrets |
| IAM roles | `iam.tf` | Execution role: pull this image, write these log groups, read one secret. Task role: no permissions, because the application calls no AWS API |
| Log groups | `main.tf` | One per service, retention set by a variable |

Inputs are in `variables.tf`. `example.tfvars` shows their shape with placeholder identifiers that do not exist.

## What it leaves out

- **Network.** It expects an existing VPC and private subnets.
- **Database.** It expects an existing Postgres instance, its security group and a Secrets Manager secret holding the connection URL.
- **Certificate and sign-in.** It expects an ACM certificate. The demo has no sign-in; a real deployment needs one in front of the review screen.
- **Remote state and a deployment pipeline.** There is no backend block and no job that plans or applies.
- **Language model.** The image carries the offline profile. A hosted or self-hosted model endpoint would be configured through the model adapter settings.

## Deploy, roll back and tear down

These steps are written for a reader who wants to try the example in their own account. They were not run for this repository. Applying creates resources that cost money.

Prerequisites: an AWS account and credentials outside this repository, a VPC with two private subnets that can reach ECR, CloudWatch Logs and Secrets Manager, a Postgres instance with its security group, a secret holding `postgresql+psycopg://...`, and an ACM certificate.

```bash
cd infra/aws
cp example.tfvars my.tfvars            # replace every placeholder; my.tfvars is not committed
terraform init                         # add a backend block first if state should be remote

# 1. Registry first, so there is somewhere to push the image.
terraform apply -var-file=my.tfvars -target=aws_ecr_repository.app
docker build -t <repository_url>:<commit-id> ../..
docker push <repository_url>:<commit-id>

# 2. Everything else, from a saved plan.
terraform plan -var-file=my.tfvars -var image_tag=<commit-id> -out=change.tfplan
#    Manual approval boundary: a person reads the plan before it is applied.
terraform apply change.tfplan
```

Roll back: apply again with the previous commit id as `image_tag`. Tags are immutable and the registry keeps the last 20 images. A deployment whose tasks fail their health checks is stopped by the circuit breaker without anyone acting.

Tear down: `terraform destroy -var-file=my.tfvars`. The ECR repository must be emptied first. The database, the secret, the certificate and the network were not created here and are not removed.

Cost drivers, without amounts: five always-on Fargate tasks at the default counts, the load balancer, NAT or VPC endpoints for outbound HTTPS, log ingestion, and the database that is out of scope here.

## The same design on other clouds

This mapping is **design only**. Nothing here was built or run on Azure or Google Cloud.

| Concern | AWS (this example) | Azure | Google Cloud |
| --- | --- | --- | --- |
| Image registry | ECR | Container Registry | Artifact Registry |
| Run containers without managing servers | ECS on Fargate | Container Apps | Cloud Run (API, gateway); Cloud Run worker pools or GKE Autopilot for the worker loop |
| Private service-to-service name | Cloud Map | Container Apps internal ingress | Cloud Run internal ingress with a private DNS zone |
| HTTPS entry point | Application Load Balancer, internal | Application Gateway or Container Apps ingress | Internal Application Load Balancer |
| Postgres | RDS for PostgreSQL | Azure Database for PostgreSQL flexible server | Cloud SQL for PostgreSQL |
| Secret for the database URL | Secrets Manager | Key Vault | Secret Manager |
| Identity of the running container | Task role and execution role | Managed identity | Service account |
| Logs | CloudWatch Logs | Log Analytics | Cloud Logging |
| Traces | X-Ray through an OpenTelemetry collector | Application Insights through an OpenTelemetry collector | Cloud Trace through an OpenTelemetry collector |
| Health-based rollout | ECS deployment circuit breaker | Container Apps revisions with traffic split | Cloud Run revisions with traffic split |

Two parts of the application need care on any platform:

1. **The worker is a polling loop, not a request handler.** Platforms that scale to zero on HTTP traffic will stop it. It needs an always-on instance, or the job hand-off needs to become a push from a queue.
2. **The gateway rejects unknown host names.** Its allowed-hosts setting must contain the private name the worker uses to reach it.
