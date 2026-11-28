# Phase 3: Agent Concepts (as implemented)

## What an agent is (vs. the Phase 2 RAG pipeline)
| | RAG pipeline (Phase 2) | Agent (Phase 3) |
|---|---|---|
| Control flow | Fixed: retrieve → generate | Model-chosen: call tools 0..n times, then answer |
| Search query | The user's question verbatim | Model rewrites it ("engine oil capacity with filter") |
| Off-topic or other-vehicle questions | Always retrieves | Can decline without a tool call (the Civic redirect used 0 tools) |
| Extensibility | Add steps in code | Add tools; the model decides when to use them |

## The reasoning / execution loop (Strands)
1. Strands sends the **system prompt + tool specs** (name, description, JSON schema derived from the type hints and docstring) + messages to the model via Converse.
2. The model returns either text (done) or a **`toolUse`** block `{name, input}`.
3. Strands runs **hooks** (`BeforeToolCallEvent`), executes the Python function, and appends a `toolResult`.
4. It loops back to step 1 until the model stops requesting tools.

Each loop iteration is a model call. Our questions used 2 model calls (tool, then answer), which is why input tokens are ~4K: the excerpts are sent back to the model.

## Tool selection and tool schemas
The model only sees the **schema and docstring**. Good descriptions say *when* to use the tool and what it returns. The most important design choice is what a tool does *not* accept: `search_manual` has no `vehicle` parameter, so no prompt can make the model search another vehicle's manual.

## Agent state vs. conversation
- **Messages:** what the model sees and can be influenced by (user text, tool output).
- **Agent state** (`agent.state`): key-value data the **code** controls (trusted `user_id`, `vehicle_id`). It's invisible to the model unless a tool chooses to return it, and must be JSON-serialisable.

## AgentCore Runtime vs. framework vs. model
- **Model:** stateless token prediction.
- **Strands:** the loop, the tools, the hooks, running in our process.
- **AgentCore Runtime:** managed hosting for that process. Each `runtimeSessionId` gets an isolated microVM (memory and filesystem not shared between users). It provides SigV4/JWT auth, `/invocations` + `/ping` health, an idle timeout, max lifetime, and versions on every update.

## Cold vs. warm sessions
A new session started a microVM and container (~8 s here). The same `runtimeSessionId` reused the warm one (~0.8 s overhead). Design the client to keep one session per conversation.

## Defence in depth for identity (three layers)
1. **Tool design:** no vehicle or user parameters in `search_manual`.
2. **Hook:** `TrustedIdentityHook` overwrites `user_id`/`vehicle_id` in any tool call (Phase 5 tools).
3. **Backend:** the KB filter is built from the trusted vehicle; Phase 4 Lambdas re-check ownership in DynamoDB.

## Knowledge check
1. The model wrote `{"user_id": "user-mallory"}` in a tool call. Trace exactly where that value is replaced, and why a prompt instruction alone would not be enough.
2. Why did "My car is a Civic now" produce an answer with **zero** tool calls after the prompt fix, and is that good or bad for cost and safety?
3. First call 10.4 s, second call in the same session 2.9 s. What happened in between, and what client behaviour keeps latency low?
4. What breaks if you store a `Vehicle` dataclass directly in `agent.state`, and why does Strands enforce that rule?
5. The Civic octane answer stated "91 or higher" without the SPORT-mode condition. Is that a retrieval problem, a chunking problem or a generation problem? How would you test which?
