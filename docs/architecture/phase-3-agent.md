# Phase 3: AI Agent on Strands, hosted on AgentCore Runtime

Status: **Deployed and verified** (2026-11-26). Runtime `avma_dev_agent-607EnnGIbQ`, image `avma-dev-agent:src-45c4e831a263` (linux/arm64). Generation on Amazon Nova 2 Lite (temporary fallback; Claude access is blocked, see `docs/troubleshooting/bedrock-claude-access-denied.md`).

Concepts and knowledge check: [`../learning-notes/phase-3-concepts.md`](../learning-notes/phase-3-concepts.md). Decisions: ADR-0003 (KB as an agent-side tool), ADR-0006 (trusted identity), ADR-0015 (arm64 image without emulation).

## 1. What we built
A **Strands agent** with one tool, `search_manual`, which calls the managed Bedrock Knowledge Base from Phase 2. It's packaged as an ARM64 container and hosted on **AgentCore Runtime**, with traces in CloudWatch via AgentCore Observability.

## 2. Problem it solves
Phase 2 was a fixed pipeline: always retrieve, then generate. An agent **decides**: whether a question needs the manual, what to search for, whether to search again, and when to refuse or redirect. That's what later lets it combine manual search with DynamoDB, recalls and memory (Phases 4–6) in a single conversation.

## 3. Why these services
| Concern | Choice | What it gives us |
|---|---|---|
| Agent loop | **Strands Agents SDK** | Model ↔ tool loop, tool schemas from Python type hints, hooks (`BeforeToolCallEvent`), agent state |
| Model | Bedrock Converse via `BedrockModel` (`AGENT_MODEL_ID`) | Model-agnostic; switching to Claude is one env var |
| Hosting | **AgentCore Runtime** | Per-session microVM isolation, SigV4 or JWT auth, scaling, session lifecycle; no servers or Kubernetes |
| Observability | ADOT + **Transaction Search** | Agent, model and tool spans in CloudWatch (GenAI Observability) |

**Model vs framework vs Runtime:** the model predicts tokens and requests tool calls; Strands runs the loop and executes tools in our code; AgentCore Runtime is *where* that code runs, isolated per session, with AWS authentication in front.

## 4. Request flow
```mermaid
sequenceDiagram
  participant C as Caller (invoke_agent.py / Streamlit later)
  participant RT as AgentCore Runtime (session microVM)
  participant AG as Strands Agent
  participant M as Bedrock model (Nova 2 Lite)
  participant KB as Bedrock Knowledge Base
  C->>RT: InvokeAgentRuntime (SigV4) payload {prompt, user_id, vehicle_id}, runtimeSessionId
  RT->>AG: POST /invocations → handle(): Pydantic validation
  AG->>AG: build_agent(): state = {user_id, vehicle_id, vehicle} (trusted)
  AG->>M: Converse(system prompt + tool spec + prompt)
  M-->>AG: toolUse search_manual(query)
  Note over AG: Vehicle read from agent state, not from the model's arguments
  AG->>KB: Retrieve(query, filter make/model/year, top-5)
  KB-->>AG: chunks + scores → guard (1-score ≤ 0.34)
  AG->>M: toolResult (numbered excerpts with citations)
  M-->>AG: grounded answer [1][2]
  AG-->>RT: {status, answer, tool_calls, usage, latency_ms}
  RT-->>C: response (+ spans/logs to CloudWatch)
```

## 5. Code walkthrough
| File | What matters |
|---|---|
| `application/agent/tools.py` | `@tool(context=True)` gives the tool a `ToolContext`; the vehicle comes from `tool_context.agent.state`. The tool schema has **only `query`**, so the model can't pick a vehicle. `search_manual_impl` is a pure, testable function. |
| `application/agent/identity.py` | `TrustedIdentityHook` on `BeforeToolCallEvent` **overwrites** `user_id`/`vehicle_id` in any tool call (for the Gateway tools in Phase 5). |
| `application/agent/factory.py` | Builds a per-request agent; state must be JSON-serialisable (the vehicle is stored as a dict). |
| `application/agent/prompts.py` | Grounding, citation, refusal, safety, untrusted-tool-output and single-vehicle rules (5a/5b added after a real failure, §7). |
| `application/agent/runtime.py` | `BedrockAgentCoreApp` entrypoint `invoke(payload, context)`. Pydantic validates `prompt` (1–4000 chars) and id patterns. Logs record **shape only** (session, tools, tokens, latency), never prompt or answer text. |
| `application/Dockerfile` | Native-amd64 build stage downloads **aarch64 wheels**; the arm64 stage only COPYs (ADR-0015). Non-root uid 10001. `opentelemetry-instrument` entrypoint. |
| `infrastructure/modules/agentcore-runtime` | Runtime (container URI, PUBLIC network, HTTP protocol, env vars, idle 300 s / max 3600 s) + its log group (adopted by import, §8). |
| `infrastructure/modules/agentcore-observability` | Transaction Search: Logs resource policy for X-Ray + trace segment destination `CloudWatchLogs` (account- and region-wide). |
| `infrastructure/modules/iam` | Runtime role adds `bedrock:Retrieve` on **this KB only** and `logs:PutResourcePolicy` on the runtime's log groups (spans to its own group). |

## 6. Validation commands
```bash
make test                                              # 37 unit tests (scripted fake model, no AWS)
make agent-local VEHICLE=toyota-camry-2020             # local agent against the real KB
make agent-image-local && docker run ... avma-agent:local-amd64   # container contract test
make agent-push                                        # arm64 image to ECR (immutable tag)
make agent-invoke VEHICLE=toyota-camry-2020 PROMPT="What oil viscosity should I use?"
aws xray get-trace-segment-destination                 # {"Destination":"CloudWatchLogs","Status":"ACTIVE"}
```

## 7. Results (actual)
**Local (Nova 2 Lite, real KB):** oil capacity correct and cited, plus a labelled "Recommendation:"; brake light grounded with a safety note; timing belt refused. "My car is a 2020 Honda Civic now…" **did not switch vehicles** (searched the Camry manual) but **added a general-knowledge octane value**, breaking the grounding rule. Fixed with prompt rules 5a/5b: 2/2 re-runs now decline and say "select the Civic in the app" (no tool call, ~1.3K tokens).

**Container contract test (amd64 twin):** `/ping` → `{"status":"Healthy"}`; an invalid `user_id` → `invalid_request` before any model call; a real question → grounded answer; session header propagated; process uid 10001.

**arm64 image:** `arch=arm64`; 12/12 native libraries `ARM aarch64`; 264 MB; pushed in ~2 min.

**Hosted on AgentCore Runtime:**
| Call | Status | Client latency | Agent latency | Tokens in/out | Result |
|---|---|---|---|---|---|
| Camry oil capacity (new session) | 200 | **10.4 s** | 2.3 s | 3,968 / 160 | ✅ 4.8 qt / 5.7 qt, cited |
| Camry brake light (**same session**) | 200 | **2.9 s** | 2.1 s | 4,078 / 137 | ✅ grounded + safety note |
| Civic octane (new session) | 200 | 10.6 s | 2.6 s | 4,131 / 268 | ⚠️ "91 or higher" stated **unconditionally**; the manual says 87+ standard, 91+ for SPORT-mode models (condition dropped) |
| Camry timing belt | 200 | 2.8 s | 1.8 s | 2,765 / 86 | ✅ "couldn't find…" |
| `user_id = "Alice; DROP TABLE"` | 200 | 0.8 s | – | – | ✅ `invalid_request` |

**Cold start ≈ 8 s** (client − agent latency on new sessions); a warm session adds only ~0.8 s. That's the cost of per-session microVM isolation; the 300 s idle timeout keeps a conversation warm.

**Logs and traces:** log group `/aws/bedrock-agentcore/runtimes/avma_dev_agent-607EnnGIbQ-DEFAULT` (14-day retention) with streams `[runtime-logs]` (shape-only app logs), `otel-rt-logs`, `spans`. View the traces in **CloudWatch → GenAI Observability → Bedrock AgentCore**.

## 8. Troubleshooting (things that actually happened)
| Symptom | Cause | Fix |
|---|---|---|
| `ResourceAlreadyExistsException` for `/aws/bedrock-agentcore/runtimes/<id>-DEFAULT` on first apply | AgentCore creates the log group **when the runtime is created** (no retention) | `terraform import 'module.agent_runtime[0].aws_cloudwatch_log_group.runtime' <name>` then apply (retention 0 → 14) |
| `ValueError` on agent state | Strands agent state must be JSON-serialisable | Store plain dicts (vehicle via `dataclasses.asdict`) |
| No arm64 emulation on the build host | x86 laptop | Wheel-download build stage + RUN-free arm64 stage (ADR-0015) |
| ~10 s first response | Session microVM cold start | Reuse `runtimeSessionId` per conversation; keep idle timeout ≥ think time |
| `runtimeSessionId` validation error | Must be ≥ 33 characters | `avma-session-<uuid4>` (49 chars) |
| Model adds "general" facts | Weaker grounding on small models | Prompt rules 5a/5b; measured in Phase 8 |

## 9. Cost (actual usage today)
≈ 4K input + 0.2K output tokens per question on Nova 2 Lite: fractions of a cent. Runtime: billed per active vCPU-second and GB-second, a few seconds per call. ECR: ~264 MB ≈ $0.03/month. Transaction Search span ingestion: negligible at this volume.
