# Phase 5: Gateway, MCP and Tools (as implemented)

## MCP in one paragraph
The **Model Context Protocol** is a JSON-RPC protocol between an AI application (client) and a tool server. The two calls that matter here are **`tools/list`** (discover tools: name, description, JSON input schema) and **`tools/call`** (run one with arguments). Because it's a standard, any MCP-capable agent can use our tools without custom glue, and our agent could use any MCP server.

## What AgentCore Gateway adds
| Concern | Without Gateway | With Gateway |
|---|---|---|
| Exposing Lambdas as tools | Custom HTTP API + schema handling | Lambda targets + inline tool schemas → an MCP server |
| Inbound auth | Build it yourself | `AWS_IAM` (SigV4) or `CUSTOM_JWT` |
| Outbound auth to targets | Credentials in code | Gateway execution role (`gateway_iam_role`) |
| Tool naming / discovery | Ad hoc | `<target>___<tool>`; optional semantic tool search |
| Observability | Build it | Gateway logs/metrics, per-target |

## The request path (hosted)
```mermaid
sequenceDiagram
  participant RT as Strands agent (AgentCore Runtime)
  participant H as TrustedIdentityHook
  participant GW as AgentCore Gateway (MCP, AWS_IAM)
  participant L as Lambda (per privilege level)
  participant DB as DynamoDB
  RT->>GW: tools/list (SigV4, Runtime role)
  GW-->>RT: 10 tools: read-tools___*, write-proposals___*, recalls___*
  RT->>H: model wants read-tools___get_last_service {service_type, user_id?: "user-mallory"}
  H-->>RT: input.user_id := state.user_id, input.vehicle_id := state.vehicle_id
  RT->>GW: tools/call (SigV4)
  GW->>L: Invoke (gateway role), event = arguments, tool name in client_context
  L->>DB: GetItem vehicles(user_id, vehicle_id) → ownership; Query GSI
  L-->>GW: JSON result
  GW-->>RT: MCP content (text)
```

## Read vs write operations
- **Reads** run in a Lambda whose role can only `GetItem`/`Query`.
- **Writes** are split in two:
  1. The `write-proposals` Lambda can only create a pending action.
  2. The `action-executor` Lambda performs the write, and it's **not a Gateway target**, so the model can't reach it. Only the app server invokes it after a human click.
- Even if prompt injection makes the agent call a write tool, the worst outcome is a visible proposal that expires.

## Authentication, three hops
1. **App → Runtime:** SigV4 (`bedrock-agentcore:InvokeAgentRuntime`). JWT is the production path.
2. **Runtime → Gateway:** SigV4 with the Runtime role (`bedrock-agentcore:InvokeGateway` on this gateway only). Implemented as a 25-line `httpx.Auth` (`application/agent/sigv4.py`).
3. **Gateway → Lambda:** the Gateway role (`lambda:InvokeFunction` on the 3 tool Lambdas only).

User identity isn't proven by any of these hops in V1. It's asserted by the trusted app, injected by the hook, and re-checked against DynamoDB ownership in every Lambda (ADR-0006).

## Agent-side vs Gateway-side tools (`search_manual`)
The KB tool stayed **agent-side** (ADR-0003): the filter is built from trusted state with lower latency. The trade-off is that other MCP clients can't reuse it. Moving it behind Gateway would need a Lambda that receives make/model/year as arguments, so the trust would rest on the hook again.

## External APIs as untrusted data
NHTSA text is trimmed, stripped of control characters, length-capped and labelled as data. Every recall response carries a **disclaimer**: make/model/year results don't confirm that *this* vehicle is affected; check the VIN at nhtsa.gov/recalls.

## Knowledge check
1. The Gateway returned 10 tools named like `write-proposals___add_maintenance_record`. Where does that prefix come from, and how does the Lambda recover the tool name?
2. The gateway role can invoke three Lambdas. Why is the fourth (executor) deliberately excluded, and what would break in the security model if it were a target?
3. The model omitted `user_id` in a Gateway tool call. What fills it in, and why is the Lambda's DynamoDB ownership check still needed?
4. Recalls took ~13.6 s from the laptop but 1.6 s from Lambda. What does that tell you about where to test latency-sensitive integrations?
5. Why is `tool_schemas.json` generated from Python and checked by a unit test, instead of written by hand in Terraform?
