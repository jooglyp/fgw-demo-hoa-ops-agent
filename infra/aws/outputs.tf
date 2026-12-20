output "repository_url" {
  description = "Push the image here."
  value       = aws_ecr_repository.app.repository_url
}

output "api_dns_name" {
  description = "Internal DNS name of the load balancer."
  value       = aws_lb.api.dns_name
}

output "cluster_name" {
  description = "ECS cluster name."
  value       = aws_ecs_cluster.this.name
}

output "log_groups" {
  description = "CloudWatch log group per service."
  value       = { for key, group in aws_cloudwatch_log_group.app : key => group.name }
}
