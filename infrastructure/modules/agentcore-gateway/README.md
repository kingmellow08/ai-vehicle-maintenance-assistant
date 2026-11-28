# Module: agentcore-gateway

An **MCP** gateway on AgentCore Gateway with **AWS_IAM** inbound authorization, plus one **Lambda target per privilege level**:

| Target | Lambda | Tools |
|---|---|---|
| `read-tools` | vehicle-read-tools | get_vehicle_profile, get_maintenance_history, get_last_service, calculate_maintenance_expenses, calculate_upcoming_maintenance |
| `write-proposals` | vehicle-write-proposals | register_vehicle, update_vehicle_mileage, add_maintenance_record, create_maintenance_reminder (proposals only) |
| `recalls` | recall-tool | get_vehicle_recalls (NHTSA) |

The **action executor is deliberately not a target**: the model can't reach it (ADR-0005).

- Outbound auth: the gateway's own role (`gateway_iam_role {}`), which may invoke only these three functions.
- The Lambda receives the tool arguments as `event` and the tool name as `context.client_context.custom["bedrockAgentCoreToolName"]` = `"<target>___<tool>"`.
- Tool schemas are generated (`scripts/generate_tool_schemas.py` → `tool_schemas.json`); a unit test fails if they drift from the code.

## Inputs
`name`, `description`, `role_arn`, `targets` (map of `{description, lambda_arn, tools}`), `tags`

## Outputs
`gateway_id`, `gateway_arn`, `gateway_url`, `target_ids`
