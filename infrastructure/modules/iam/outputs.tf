output "agentcore_runtime_role_arn" {
  description = "ARN of the AgentCore Runtime execution role (waits for its inline policies)."
  value       = aws_iam_role.agentcore_runtime.arn
  depends_on  = [aws_iam_role_policy.agentcore_runtime, aws_iam_role_policy.agentcore_runtime_phase3]
}

output "agentcore_runtime_role_name" {
  description = "Name of the AgentCore Runtime execution role (later phases attach extra inline policies to it)."
  value       = aws_iam_role.agentcore_runtime.name
}

output "lambda_role_arns" {
  description = "Map of Lambda role key => role ARN."
  value       = { for k, r in aws_iam_role.lambda : k => r.arn }
}

output "lambda_role_names" {
  description = "Map of Lambda role key => role name."
  value       = { for k, r in aws_iam_role.lambda : k => r.name }
}

output "knowledge_base_role_arn" {
  description = "Bedrock Knowledge Base service role ARN (null when not created). Waits for the policy so the KB can validate access at create time."
  value       = local.kb == null ? null : aws_iam_role.knowledge_base[0].arn
  depends_on  = [aws_iam_role_policy.knowledge_base]
}

output "gateway_role_arn" {
  description = "AgentCore Gateway execution role ARN (null when not created)."
  value       = length(aws_iam_role.gateway) == 0 ? null : aws_iam_role.gateway[0].arn
  depends_on  = [aws_iam_role_policy.gateway]
}
