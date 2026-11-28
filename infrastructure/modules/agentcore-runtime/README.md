# Module: agentcore-runtime

Hosts the Strands agent container on **Amazon Bedrock AgentCore Runtime**.

- Container contract: **linux/arm64**, listens on `0.0.0.0:8080`, `POST /invocations`, `GET /ping` (implemented by `BedrockAgentCoreApp`).
- `PUBLIC` network mode (calls Bedrock, the Knowledge Base, and later Gateway over AWS endpoints). A VPC is a production option.
- Inbound auth: SigV4 (IAM) only; callers need `bedrock-agentcore:InvokeAgentRuntime` on this ARN. JWT/Cognito is the production path (ADR-0006).
- AgentCore creates a `DEFAULT` endpoint automatically; invoke with `qualifier = "DEFAULT"`.
- Each session runs in an isolated microVM. Idle sessions end after `idle_session_timeout_seconds` (default 300).
- Every change to the image URI or environment creates a new **runtime version**.

The image is built and pushed by `scripts/build_push_agent.sh`, not Terraform. Deploy order: push image → set `agent_image_tag` → apply.

**Log group adoption (one-time):** AgentCore creates `/aws/bedrock-agentcore/runtimes/<id>-DEFAULT` itself when the runtime is created, with no retention. The first apply therefore fails on `aws_cloudwatch_log_group.runtime` (already exists). Import it once, then apply sets the retention:
```bash
terraform import 'module.agent_runtime[0].aws_cloudwatch_log_group.runtime' /aws/bedrock-agentcore/runtimes/<runtime_id>-DEFAULT
```
Streams in that group: `<date>/[runtime-logs]<id>` (app logs), `otel-rt-logs`, `spans` (traces, when the unified destination is active; needs `logs:PutResourcePolicy` on the role).

## Inputs
`name`, `description`, `role_arn`, `container_uri`, `environment_variables`, `idle_session_timeout_seconds`, `max_lifetime_seconds`, `tags`

## Outputs
`agent_runtime_arn`, `agent_runtime_id`, `agent_runtime_version`
