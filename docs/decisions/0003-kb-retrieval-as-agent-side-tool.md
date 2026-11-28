# 0003 — Knowledge-base retrieval as an agent-side tool

- Status: Accepted (2026-11-25)
- Date: 2026-11-25

## Context
`search_manual` can be a Strands tool inside the Runtime container or a Gateway target (a Lambda wrapping `Retrieve`).

## Decision
Make it an **agent-side** Strands tool. It builds the metadata filter from the trusted vehicle record in agent state, calls `bedrock-agent-runtime:Retrieve`, applies the post-retrieval metadata guard and score threshold, and returns chunks with citation fields.

## Alternatives considered
- **Gateway → Lambda → Retrieve:** uniform MCP discovery and reusable by other agents, but it adds a network hop, a cold start, and another IAM role. The trusted vehicle context would also have to travel through tool arguments.
- **Bedrock `RetrieveAndGenerate`:** hides retrieval, which defeats the learning goal and weakens control over grounding and citation format.

## Consequences
- Lower latency and the filter stays in code. Retrieval spans appear directly in agent traces.
- Not reusable by other MCP clients in V1. It can be moved behind Gateway later if needed.
