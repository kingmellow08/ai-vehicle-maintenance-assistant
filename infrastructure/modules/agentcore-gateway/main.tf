# MCP gateway with IAM (SigV4) inbound auth: only principals allowed bedrock-agentcore:InvokeGateway
# (the Runtime execution role) can list or call tools (ADR-0007).
resource "aws_bedrockagentcore_gateway" "this" {
  name            = var.name
  description     = var.description
  role_arn        = var.role_arn
  authorizer_type = "AWS_IAM"
  protocol_type   = "MCP"

  tags = var.tags
}

# One target per Lambda (= per privilege level). Tool schemas come from tool_schemas.json, which is generated from
# application/tools/catalog.py, so the schemas the model sees always match what the Lambda dispatches.
resource "aws_bedrockagentcore_gateway_target" "this" {
  for_each = var.targets

  gateway_identifier = aws_bedrockagentcore_gateway.this.gateway_id
  name               = each.key
  description        = each.value.description

  credential_provider_configuration {
    gateway_iam_role {}
  }

  target_configuration {
    mcp {
      lambda {
        lambda_arn = each.value.lambda_arn

        tool_schema {
          dynamic "inline_payload" {
            for_each = each.value.tools
            iterator = tool
            content {
              name        = tool.value.name
              description = tool.value.description

              input_schema {
                type = "object"

                dynamic "property" {
                  for_each = tool.value.inputSchema.properties
                  iterator = prop
                  content {
                    name        = prop.key
                    type        = prop.value.type
                    description = prop.value.description
                    required    = contains(tool.value.inputSchema.required, prop.key)
                  }
                }
              }
            }
          }
        }
      }
    }
  }
}
