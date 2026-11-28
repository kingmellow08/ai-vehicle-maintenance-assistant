output "function_arns" {
  description = "Map of logical name => function ARN."
  value       = { for k, f in aws_lambda_function.this : k => f.arn }
}

output "function_names" {
  description = "Map of logical name => function name."
  value       = { for k, f in aws_lambda_function.this : k => f.function_name }
}
