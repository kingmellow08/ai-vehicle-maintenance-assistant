# Phase 0: Concepts & Knowledge Check

## The four "memories" of an AI application
| | What it is | Analogy |
|---|---|---|
| **Context window** | Tokens sent in a single model call. Nothing persists after the call. | CPU registers |
| **AgentCore Memory** | Managed store of conversation events (short-term) plus model-extracted summaries and preferences (long-term), scoped by `actorId` and `sessionId`. | A notebook of what we talked about |
| **DynamoDB** | The authoritative, exact, transactional application state. | The system of record |
| **Knowledge Base (RAG)** | Embedded chunks of external documents, retrieved by semantic similarity. | A library with a smart index |

The common mistake is letting a "soft" store (Memory or embeddings) act as a system of record. Ours never does.

## Agent vs. RAG pipeline
A RAG pipeline is a **fixed** sequence: embed query → retrieve → stuff context → generate. An **agent** runs a loop: model reads the goal and tool schemas → decides to call a tool (or answer) → code executes the tool → result goes back into context → repeat until done. The model chooses *which* tools and in *what order*. That is why questions 1, 5, and 7 (multi-tool) need an agent, while question 3 alone could be plain RAG.

## What AgentCore adds (vs. the model and vs. Strands)
- **Model (Claude on Bedrock):** next-token prediction plus tool-call requests. Stateless.
- **Strands:** the agent loop in your code: prompt assembly, tool registry, hooks, and state.
- **AgentCore Runtime:** managed, session-isolated microVM hosting for that loop, with IAM or JWT auth, scaling, and session lifecycle.
- **Gateway:** turns Lambdas and APIs into MCP tools, with discovery, inbound and outbound auth, and semantic tool search.
- **Memory:** managed short- and long-term memory with extraction strategies.
- **Observability:** OTel traces of agent cycles, model calls, and tool calls in CloudWatch.

## Why confirmation must live outside the model
Model instructions are *probabilistic*. Prompt injection, or plain model error, can bypass "always ask first". A security property must be *deterministic*: the model is never given a capability that performs the write.

## Knowledge check
1. Why does `Vehicles` use `user_id` as the partition key instead of `vehicle_id`, and what security property does that give a `GetItem`?
2. A user asks "What oil does my car take?" while their 2023 Camry is selected, and the corpus also contains a 2020 Camry manual. Name the three layers that stop a 2020 chunk from being cited.
3. Why can't the write tools exposed via Gateway write directly to `MaintenanceRecords`, even after the model says "the user confirmed"?
4. Which of the seven example questions could be answered with no LLM at all, and why do we still route them through the agent?
5. Why is changing `chunking_strategy` in Terraform dangerous, and how does the two-stage RAG plan avoid it?
