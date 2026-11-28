output "docs_bucket_name" {
  description = "S3 bucket for vehicle documentation."
  value       = module.docs_bucket.bucket_name
}

output "dynamodb_table_names" {
  description = "Application table names."
  value       = module.dynamodb.table_names
}

output "ecr_repository_url" {
  description = "Agent image repository URL."
  value       = module.ecr.repository_url
}

output "log_group_names" {
  description = "Pre-created log groups."
  value       = module.cloudwatch.log_group_names
}

output "agentcore_runtime_role_arn" {
  description = "Execution role for AgentCore Runtime (Phase 3)."
  value       = module.iam.agentcore_runtime_role_arn
}

output "lambda_role_arns" {
  description = "Lambda execution roles (Phase 5)."
  value       = module.iam.lambda_role_arns
}

output "lambda_function_names" {
  description = "Reserved Lambda function names (log groups already exist)."
  value       = local.lambda_functions
}

output "budget_name" {
  description = "Monthly cost budget."
  value       = module.budgets.budget_name
}

output "rag_lab_vector_bucket_name" {
  description = "S3 Vectors bucket for the Phase 2a RAG lab."
  value       = module.rag_lab_vectors.vector_bucket_name
}

output "rag_lab_index_arns" {
  description = "Lab vector indexes (one per chunking config)."
  value       = module.rag_lab_vectors.index_arns
}

output "knowledge_base_id" {
  description = "Bedrock Knowledge Base ID."
  value       = module.knowledge_base.knowledge_base_id
}

output "knowledge_base_data_source_id" {
  description = "KB S3 data source ID."
  value       = module.knowledge_base.data_source_id
}

output "kb_vector_bucket_name" {
  description = "S3 Vectors bucket backing the Knowledge Base."
  value       = module.kb_vectors.vector_bucket_name
}

output "agent_runtime_arn" {
  description = "AgentCore Runtime ARN (null until agent_image_tag is set)."
  value       = try(module.agent_runtime[0].agent_runtime_arn, null)
}

output "agent_runtime_log_group" {
  description = "Runtime log group."
  value       = try(module.agent_runtime[0].log_group_name, null)
}

output "gateway_url" {
  description = "AgentCore Gateway MCP endpoint (SigV4)."
  value       = module.gateway.gateway_url
}

output "gateway_arn" {
  description = "AgentCore Gateway ARN."
  value       = module.gateway.gateway_arn
}

output "tool_lambda_names" {
  description = "Tool Lambda function names."
  value       = module.tool_lambdas.function_names
}

output "memory_id" {
  description = "AgentCore Memory ID."
  value       = module.memory.memory_id
}

output "memory_namespace_templates" {
  description = "Long-term memory namespace templates."
  value       = module.memory.namespace_templates
}

output "dashboard_name" {
  description = "CloudWatch dashboard for the assistant."
  value       = module.monitoring.dashboard_name
}

output "alarm_names" {
  description = "Phase 8 alarms."
  value       = module.monitoring.alarm_names
}
