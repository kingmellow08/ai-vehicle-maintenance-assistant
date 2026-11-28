output "memory_id" {
  description = "Memory ID (MEMORY_ID for the agent)."
  value       = aws_bedrockagentcore_memory.this.id
}

output "memory_arn" {
  description = "Memory ARN (scope for the runtime's memory permissions)."
  value       = aws_bedrockagentcore_memory.this.arn
}

output "strategy_ids" {
  description = "Map of strategy name => strategy ID."
  value       = { for k, s in aws_bedrockagentcore_memory_strategy.this : k => s.memory_strategy_id }
}

output "namespace_templates" {
  description = "Map of strategy name => namespace template (the agent's retrieval config uses the same strings)."
  value       = { for k, s in var.strategies : k => s.namespace_template }
}
