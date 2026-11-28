# Phase 6: AgentCore Memory

Status: **Deployed and verified** (2026-11-27). Follow-up fix (spurious identity note) redeployed and verified 2026-11-27 (image `src-f6dda32211d8`, §5).

Concepts and knowledge checks: [`../learning-notes/phase-6-concepts.md`](../learning-notes/phase-6-concepts.md). Decision: [ADR-0017](../decisions/0017-memory-scope-and-authority.md).

## 1. What we built
| Piece | Where |
|---|---|
| Memory + 2 built-in strategies | `infrastructure/modules/agentcore-memory` (validates every namespace contains `{actorId}`) |
| Runtime IAM (7 data-plane actions, this memory only) | `modules/iam` → `agentcore_runtime_phase6` |
| Strands wiring (actor = trusted user, session = runtime session) | `application/agent/memory.py`, `factory.py` |
| Identity re-assertion after state restore | `factory.build_agent` |
| Prompt rule 8 (memories are hints, not vehicle facts) | `application/agent/prompts.py` |
| Live test | `scripts/memory_scenarios.py` (`make memory-scenarios`) |

Deployed: memory `avma_dev_memory-…`, strategies `user_preferences` (USER_PREFERENCE → `/users/{actorId}/preferences`) and `session_summaries` (SUMMARIZATION → `/users/{actorId}/summaries/{sessionId}`). Events expire after 30 days. Apply: 4 added, 1 changed (runtime image + `MEMORY_ID`). Strategy creation took 2.5–5 min.

## 2. Flow
```mermaid
flowchart LR
  APP["App server<br/>(trusted user_id, session id)"] -->|InvokeAgentRuntime| RT["Runtime: Strands agent<br/>+ AgentCoreMemorySessionManager"]
  RT -->|"CreateEvent / ListEvents<br/>actor=user_id, session"| STM[("Short-term events<br/>30 days")]
  STM -.->|"async extraction"| LTM[("Long-term records<br/>/users/{user}/preferences<br/>/users/{user}/summaries/{session}")]
  RT -->|"RetrieveMemoryRecords<br/>(own namespaces only)"| LTM
  RT -->|"tools (facts)"| GW["Gateway → Lambdas → DynamoDB"]
```

## 3. Results (actual, hosted)
| # | Check | Result |
|---|---|---|
| 1 | Short-term: "Where did I just say I get my car serviced?" (same session) | ✅ "Springfield Toyota", no tools, 2.5 s |
| 2 | Facts from tools: "What's my current mileage?" (same session) | ✅ called `get_vehicle_profile` → 30,200 mi. ⚠️ answer wrongly began with the identity-override note (§5) |
| 3 | Long-term extraction | ✅ 2 records in `/users/user-alice/preferences`: "Always gets the car serviced at Springfield Toyota", "Wants the assistant to keep answers short" |
| 3b | New session, Alice: "Where do I usually get my car serviced?" | ✅ "Springfield Toyota, as noted in your preferences", no tools, 2.6 s |
| 4 | Isolation, Bob, new session, same question | ✅ didn't know, asked Bob; `/users/user-bob/preferences` has 0 records |

The whole memory test ran in 1 min 48 s. Long-term records were already present at the first poll after the short-term turns.

## 4. What memory costs per turn (observed)
Input tokens with memory and no tools: about 3.5k, similar to Phase 5 (the system prompt dominates). With retrieved preferences: +~60 tokens. The two retrieval namespaces add one `RetrieveMemoryRecords` call each per model call. That's negligible at dev scale; Phase 8 measures it.

## 5. Findings and fixes
1. **Spurious identity note.** For the mileage question, Nova filled the schema-required `user_id`/`vehicle_id` with placeholder values. The hook correctly replaced them, but it also flagged the request as an identity override, so the runtime prepended "the request for another user or vehicle was ignored" to an innocent question.
   **Fix:** IDs are still always replaced. The *notice* is raised only when the replaced value appears in the user's own message (passed to hooks via Strands `invocation_state`, which isn't persisted to memory). Tests: `test_model_placeholder_ids_are_replaced_silently`, and the explicit cross-user test still flags.
2. **Bob's reply** said "I don't have access to your service location preferences in the database". It's correct and leaks nothing, but the wording ("database") is slightly off. Left for Phase 8 prompt evaluation.
3. Alice's new-session answer was labelled "Recommendation:" (the documented-vs-recommendation rule applied to a preference). It's harmless; noted for the Phase 8 evaluation.

**Re-run after the fix (hosted):** mileage answer is now just "Your 2020 Toyota Camry currently has **30,200 miles**" (tool called, no note). Short-term, long-term recall in a new session, and Bob's isolation (0 records) all passed again. The same 2 preference records were present (Alice's earlier ones, not duplicated).

**New observation:** on the first turn ("Please keep your answers short. I always get my car serviced at Springfield Toyota.") Nova called the profile + upcoming-maintenance tools unprompted and gave a long schedule. It ignored "keep answers short" while acting on an old summary/preference context. Not a safety issue (all figures from tools); it's an instruction-following gap for the Phase 8 evaluation (and a reason to retry with Claude when access is available).

## 6. Pending
- Production: per-user IAM scoping of memory needs JWT-derived identity (ADR-0006); in V1 isolation is application-enforced and validated.
- Deleting a user's memories (right to be forgotten): `DeleteMemoryRecord` per namespace and event expiry. Planned as a script in Phase 9 docs.
