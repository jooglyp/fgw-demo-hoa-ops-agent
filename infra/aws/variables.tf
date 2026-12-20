variable "name" {
  description = "Prefix for every resource name."
  type        = string
  default     = "fgw-demo-approval-agent"
}

variable "region" {
  description = "AWS region."
  type        = string
}

variable "vpc_id" {
  description = "Existing VPC. This example does not create a network."
  type        = string
}

variable "private_subnet_ids" {
  description = "Private subnets for the tasks and the load balancer. At least two."
  type        = list(string)

  validation {
    condition     = length(var.private_subnet_ids) >= 2
    error_message = "Give at least two private subnets in different availability zones."
  }
}

variable "client_cidr_blocks" {
  description = "Networks allowed to reach the internal load balancer."
  type        = list(string)
}

variable "certificate_arn" {
  description = "ACM certificate for the load balancer's HTTPS listener."
  type        = string
}

variable "image_tag" {
  description = "Immutable image tag to deploy, for example a git commit id."
  type        = string
}

variable "database_url_secret_arn" {
  description = "Secrets Manager secret that holds the Postgres connection URL. The database is out of scope here."
  type        = string
}

variable "database_security_group_id" {
  description = "Security group of the Postgres instance. A rule is added that lets the tasks connect."
  type        = string
}

variable "api_desired_count" {
  description = "Number of API tasks."
  type        = number
  default     = 2
}

variable "worker_desired_count" {
  description = "Number of worker tasks. Workers lease jobs from the database, so several can run."
  type        = number
  default     = 1
}

variable "gateway_desired_count" {
  description = "Number of tool gateway tasks."
  type        = number
  default     = 2
}

variable "task_cpu" {
  description = "CPU units per task."
  type        = number
  default     = 512
}

variable "task_memory" {
  description = "Memory per task in MiB."
  type        = number
  default     = 1024
}

variable "log_retention_days" {
  description = "CloudWatch log retention. Logs hold event names and identifiers, not document bodies."
  type        = number
  default     = 30
}

variable "tags" {
  description = "Extra tags for every resource."
  type        = map(string)
  default     = {}
}
