output "repository_name" {
  description = "Repository name."
  value       = aws_ecr_repository.this.name
}

output "repository_arn" {
  description = "Repository ARN (used to scope the AgentCore Runtime pull permissions)."
  value       = aws_ecr_repository.this.arn
}

output "repository_url" {
  description = "Repository URL for docker push/pull (<account>.dkr.ecr.<region>.amazonaws.com/<name>)."
  value       = aws_ecr_repository.this.repository_url
}
