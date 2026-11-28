output "log_group_names" {
  description = "Map of logical name => log group name."
  value       = { for k, g in aws_cloudwatch_log_group.this : k => g.name }
}

output "log_group_arns" {
  description = "Map of logical name => log group ARN (without the trailing :*)."
  value       = { for k, g in aws_cloudwatch_log_group.this : k => g.arn }
}
