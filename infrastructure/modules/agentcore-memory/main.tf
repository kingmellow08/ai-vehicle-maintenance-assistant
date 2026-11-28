# AgentCore Memory: short-term (conversation events per actor+session) + long-term records extracted by
# built-in strategies into actor-scoped namespaces. Deliberately NO semantic "facts" strategy: vehicle data lives in
# DynamoDB, which stays authoritative (ADR-0017).
resource "aws_bedrockagentcore_memory" "this" {
  name                  = var.name
  description           = var.description
  event_expiry_duration = var.event_expiry_days
  encryption_key_arn    = var.kms_key_arn

  tags = var.tags
}

resource "aws_bedrockagentcore_memory_strategy" "this" {
  for_each = var.strategies

  memory_id           = aws_bedrockagentcore_memory.this.id
  name                = each.key
  type                = each.value.type
  description         = each.value.description
  namespace_templates = [each.value.namespace_template]
}
