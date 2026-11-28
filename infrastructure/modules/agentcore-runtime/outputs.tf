output "agent_runtime_arn" {
  description = "Agent runtime ARN (target of InvokeAgentRuntime)."
  value       = aws_bedrockagentcore_agent_runtime.this.agent_runtime_arn
}

output "agent_runtime_id" {
  description = "Agent runtime ID (log group: /aws/bedrock-agentcore/runtimes/<id>-DEFAULT)."
  value       = aws_bedrockagentcore_agent_runtime.this.agent_runtime_id
}

output "agent_runtime_version" {
  description = "Current runtime version (increments on every update)."
  value       = aws_bedrockagentcore_agent_runtime.this.agent_runtime_version
}

output "log_group_name" {
  description = "Runtime log group (DEFAULT endpoint)."
  value       = aws_cloudwatch_log_group.runtime.name
}
