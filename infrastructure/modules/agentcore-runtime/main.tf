# AgentCore Runtime hosting the Strands agent container (ARM64, HTTP protocol on :8080).
# Inbound auth: no JWT authorizer => IAM SigV4 (bedrock-agentcore:InvokeAgentRuntime) only (ADR-0006).
resource "aws_bedrockagentcore_agent_runtime" "this" {
  agent_runtime_name = var.name
  description        = var.description
  role_arn           = var.role_arn

  agent_runtime_artifact {
    container_configuration {
      container_uri = var.container_uri
    }
  }

  network_configuration {
    network_mode = "PUBLIC"
  }

  protocol_configuration {
    server_protocol = "HTTP"
  }

  lifecycle_configuration {
    idle_runtime_session_timeout = var.idle_session_timeout_seconds
    max_lifetime                 = var.max_lifetime_seconds
  }

  environment_variables = var.environment_variables

  tags = var.tags
}

# The service writes logs, OTel logs and spans to /aws/bedrock-agentcore/runtimes/<id>-DEFAULT.
# NOTE (observed 2026-11-26): AgentCore creates this log group itself *when the runtime is created* (with no
# retention), so the first apply fails with ResourceAlreadyExistsException. Adopt it once with:
#   terraform import 'module.agent_runtime[0].aws_cloudwatch_log_group.runtime' /aws/bedrock-agentcore/runtimes/<id>-DEFAULT
# after which Terraform owns retention. (Kept here, not in the cloudwatch module, to avoid an IAM dependency cycle.)
resource "aws_cloudwatch_log_group" "runtime" {
  name              = "/aws/bedrock-agentcore/runtimes/${aws_bedrockagentcore_agent_runtime.this.agent_runtime_id}-DEFAULT"
  retention_in_days = var.log_retention_in_days

  tags = var.tags
}
