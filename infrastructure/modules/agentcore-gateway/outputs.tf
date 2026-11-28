output "gateway_id" {
  description = "Gateway ID."
  value       = aws_bedrockagentcore_gateway.this.gateway_id
}

output "gateway_arn" {
  description = "Gateway ARN (for bedrock-agentcore:InvokeGateway grants)."
  value       = aws_bedrockagentcore_gateway.this.gateway_arn
}

output "gateway_url" {
  description = "MCP endpoint URL (the agent's MCPClient connects here, SigV4-signed)."
  value       = aws_bedrockagentcore_gateway.this.gateway_url
}

output "target_ids" {
  description = "Map of target name => target ID."
  value       = { for k, t in aws_bedrockagentcore_gateway_target.this : k => t.target_id }
}
