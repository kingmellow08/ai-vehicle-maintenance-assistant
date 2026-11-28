# 0007 — Gateway inbound authorization: AWS_IAM

- Status: Accepted (2026-11-25)
- Date: 2026-11-25

## Decision
`authorizer_type = "AWS_IAM"`. Only the Runtime execution role holds `bedrock-agentcore:InvokeGateway` on this gateway. Outbound auth to Lambda targets uses the Gateway service role (`credential_provider_configuration` → `GATEWAY_IAM_ROLE`). The role can invoke only the three tool Lambdas.

## Alternatives considered
- **CUSTOM_JWT (Cognito):** needed for end-user identity propagation and the production path (ADR-0006), but it adds a Cognito pool and token plumbing in Phase 5 before it's needed.
- **NONE:** never acceptable.

## Consequences
- The agent's MCP client must sign requests with SigV4 (risk R8: verify Strands/MCP transport support in Phase 5).
