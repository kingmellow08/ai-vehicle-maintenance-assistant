# Phase 6: Memory Concepts (as implemented)

## Four kinds of "memory", four jobs
| Store | What it holds | Lifetime | Authority | Example |
|---|---|---|---|---|
| **LLM context window** | This turn's prompt, tool results, history the agent sends | One model call | None (it's a buffer) | The excerpts `search_manual` just returned |
| **AgentCore Memory, short-term** | Conversation events per (actor, session) | 30 days (`event_expiry_days`) | Conversation continuity | "What did I just say?" |
| **AgentCore Memory, long-term** | Extracted preferences + session summaries per actor | Until deleted | **Soft hints** for tone/preferences | "Prefers short answers; uses Springfield Toyota" |
| **Knowledge Base (RAG)** | Manufacturer documents | Until re-ingested | Authoritative for documented facts, with citation | "Oil capacity 4.8 qt [p.548]" |
| **DynamoDB** | Vehicles, records, reminders, actions | Until deleted | **Authoritative** for the user's data | "Last oil change 2026-11-26, 30,100 mi" |

## Actor and session identifiers
- **actorId** = *who* the memory belongs to. We use the **trusted user_id**. Every long-term namespace contains `{actorId}`, so retrieval for user A can only resolve to `/users/A/…`.
- **sessionId** = *which conversation*. We reuse the AgentCore Runtime session id, so a warm microVM and the conversation history line up.

## How it flows (Strands + AgentCore Memory)
```mermaid
sequenceDiagram
  participant A as Agent (Runtime microVM)
  participant SM as AgentCoreMemorySessionManager
  participant M as AgentCore Memory
  A->>SM: Agent() init (actor=user, session=runtime session)
  SM->>M: ListEvents(actor, session) → restore conversation (tool results filtered out)
  Note over A: factory re-asserts trusted user_id / vehicle_id after restore
  A->>SM: before model call
  SM->>M: RetrieveMemoryRecords(/users/{user}/preferences, /users/{user}/summaries/{session})
  SM-->>A: <user_context>…</user_context> injected as hints
  A->>SM: each new message
  SM->>M: CreateEvent(actor, session, message)
  M-->>M: async: USER_PREFERENCE + SUMMARIZATION extraction into /users/{user}/…
```

## Why no "semantic facts" strategy
If Memory extracted "mileage is 30,100", the agent would have two answers for "what's my mileage?", and the one from Memory would go stale the moment a new record is confirmed. Keeping facts out of Memory, and filtering restored tool results, keeps a single source of truth.

## Memory isolation: what enforces it
1. `actorId` comes from the trusted payload (validated pattern) → namespaces resolve per user.
2. Sessions are scoped by (actor, session); a different user with the same session id gets a different event stream.
3. Restored agent state can't change identity (the factory re-asserts it).
4. **Limitation:** the runtime role can read every user's memory at the IAM level. Isolation is application-enforced, the same trust model as V1 identity (ADR-0006).

## Knowledge check
1. A user says "my mileage is now 31,000" in chat. Where should that end up, and why is Memory the wrong place?
2. What exactly in the namespace `/users/{actorId}/preferences` prevents Bob from retrieving Alice's preferences, and what would break that guarantee?
3. Why does the factory call `agent.state.set(...)` *after* constructing the Agent, when it already passed `state=` to the constructor?
4. Why is `filter_restored_tool_context=True` important for correctness, not just token cost?
5. A preference stated in session 1 isn't recalled immediately in session 2 started one second later. Why, and is that a bug?
