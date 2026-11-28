# 0006 — Trusted server-side identity for V1, JWT for production

- Status: Accepted (2026-11-25)
- Date: 2026-11-25

## Decision
V1: Streamlit (local, server-side) holds a configured test `user_id` and passes it in the SigV4-authenticated Runtime payload. Agent code stores it in state and **overwrites** `user_id` on every tool call via a `BeforeToolCallEvent` hook. Lambdas re-verify vehicle ownership. AgentCore Memory `actorId = user_id`.

Production (future): Cognito user pool → `CUSTOM_JWT` authorizer on Runtime (and Gateway), with `user_id` taken from the token `sub` claim and propagated to tools via request headers or a Gateway interceptor.

## Consequences
- Identity is only as trustworthy as the Streamlit host. This is acceptable for local V1 and documented as a limitation.
- Cross-user tests switch the server-side identity and assert isolation at the Lambda and Memory layers.
