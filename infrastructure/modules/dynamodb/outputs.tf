output "table_names" {
  description = "Map of logical table key => physical table name."
  value       = { for k, t in aws_dynamodb_table.this : k => t.name }
}

output "table_arns" {
  description = "Map of logical table key => table ARN."
  value       = { for k, t in aws_dynamodb_table.this : k => t.arn }
}

output "table_index_arns" {
  description = "Map of logical table key => ARN pattern covering all of the table's indexes (for IAM)."
  value       = { for k, t in aws_dynamodb_table.this : k => "${t.arn}/index/*" }
}
