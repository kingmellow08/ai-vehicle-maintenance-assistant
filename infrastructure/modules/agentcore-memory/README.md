# Module: agentcore-memory

AgentCore Memory with **short-term** conversation events and **long-term** records from built-in strategies.

| Layer | What it stores | Scope | Lifetime |
|---|---|---|---|
| Short-term (events) | Conversation turns (`CreateEvent`) | actor (= user_id) + session | `event_expiry_days` (default 30) |
| `USER_PREFERENCE` | Extracted preferences ("prefers short answers", "uses Springfield Toyota") | `/users/{actorId}/preferences` | Until deleted |
| `SUMMARIZATION` | Session summaries | `/users/{actorId}/summaries/{sessionId}` | Until deleted |

- **Isolation:** every namespace template must contain `{actorId}` (validated). The agent sets `actorId` from the **trusted user_id**, never from model output.
- **No `SEMANTIC` strategy on purpose** (ADR-0017): extracted "facts" like mileage or costs would compete with DynamoDB, which is authoritative.
- Built-in strategies need no memory execution role. Extraction is asynchronous (records appear after a short delay).

## Inputs
`name`, `description`, `event_expiry_days`, `kms_key_arn`, `strategies` (map of `{type, description, namespace_template}`), `tags`

## Outputs
`memory_id`, `memory_arn`, `strategy_ids`, `namespace_templates`
