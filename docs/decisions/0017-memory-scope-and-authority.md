# 0017 — AgentCore Memory scope: preferences and summaries, never vehicle facts

- Status: Accepted (2026-11-27)

## Context
AgentCore Memory offers short-term conversation events and long-term strategies (`SEMANTIC` facts, `USER_PREFERENCE`, `SUMMARIZATION`, `EPISODIC`). The brief requires DynamoDB to remain the authoritative source for vehicle details and records, and Memory to hold only conversational context and preferences.

## Decision
- **Strategies:** `USER_PREFERENCE` → `/users/{actorId}/preferences` and `SUMMARIZATION` → `/users/{actorId}/summaries/{sessionId}`. **No `SEMANTIC` strategy**: it would extract statements like "my mileage is 30,100" or "the oil change cost $75" into a second, unreliable store of facts.
- **Identity:** `actorId` = the trusted `user_id` from the app server (pattern-validated); `sessionId` = the AgentCore Runtime session id. Memory is disabled for short/local ids (tests and local runs stay offline).
- **No stale facts:** `filter_restored_tool_context=True`, so earlier tool results aren't replayed; the agent re-queries tools.
- **Restored state can't change identity:** the factory re-asserts `user_id`/`vehicle_id` after the session manager restores agent state, and clears last turn's override flag.
- **Prompt:** `<user_context>` memories are for tone and preferences only, never facts about the vehicle.
- **IAM:** the runtime can call only the Memory data-plane actions it uses, on this memory only.

## Alternatives
- Store preferences in DynamoDB ourselves: deterministic, but loses automatic extraction and summarisation (the learning goal).
- Add `SEMANTIC`: richer recall, but creates conflicting sources of truth (rejected).

## Consequences / limitations
- Per-user isolation inside the memory is **application-enforced** (actorId from trusted input). The runtime role serves all users, so IAM can't scope by user in V1 (production: JWT identity, ADR-0006).
- Long-term extraction is asynchronous; a preference stated now becomes retrievable after a delay.
