# Phase 5: AgentCore Gateway, MCP, Lambda tools and NHTSA recalls

Status: **Deployed and verified** (2026-11-27). Hosted agent = Runtime → Gateway (MCP, AWS_IAM) → 3 privilege-scoped Lambdas; executor Lambda for confirmed writes. Two answer-quality fixes from the hosted test (recall framing, cross-user notice) are implemented and verified against the real Gateway; **redeployed and verified 2026-11-27** (§8).

Concepts: [`../learning-notes/phase-5-concepts.md`](../learning-notes/phase-5-concepts.md).

## 1. What we built
| Piece | Where |
|---|---|
| Tool catalogue (single source of truth: names, targets, params) | `application/tools/catalog.py` → `scripts/generate_tool_schemas.py` → `infrastructure/environments/dev/tool_schemas.json` (sync-tested) |
| Shared tool logic (used by local tools **and** Lambdas) | `application/tools/functions.py` |
| Lambda handlers (one per privilege level) | `application/tools/handlers.py` |
| NHTSA client (timeouts, retry, cache, sanitising, disclaimer) | `application/services/nhtsa.py` |
| SigV4 MCP auth for the agent | `application/agent/sigv4.py` (25 lines; no extra dependency) |
| Tool mode switch | `AGENT_TOOLS=local` (dev) / `gateway` (hosted) in `application/agent/factory.py` |
| Deterministic Lambda package (arm64 wheels, no emulation) | `scripts/build_lambda.py` → `dist/lambda-tools.zip` (2.6 MB) |
| Terraform | `modules/lambda`, `modules/agentcore-gateway`, `iam` (gateway role; runtime InvokeGateway + vehicles GetItem) |

## 2. Architecture (as deployed)
```mermaid
flowchart LR
  APP["App server / scripts<br/>(SigV4)"] -->|InvokeAgentRuntime| RT["AgentCore Runtime<br/>Strands agent"]
  RT -->|"MCP tools/list + tools/call<br/>SigV4, Runtime role"| GW["AgentCore Gateway<br/>avma-dev-tools (AWS_IAM)"]
  RT -->|"Retrieve (KB)"| KB[(Bedrock KB)]
  RT -->|"GetItem vehicles only"| VEH[(vehicles)]
  GW -->|"gateway role"| L1["λ read-tools<br/>Get/Query only"]
  GW --> L2["λ write-proposals<br/>PutItem pending-actions"]
  GW --> L3["λ recall-tool<br/>no data access"]
  L1 --> DDB[(DynamoDB)]
  L2 --> PA[(pending-actions)]
  L3 --> NHTSA["api.nhtsa.gov"]
  APP -->|"after user click"| EX["λ action-executor<br/>(NOT a gateway target)"]
  EX --> DDB
```

## 3. Gateway contract (verified)
- `event` = tool arguments; tool name = `context.client_context.custom["bedrockAgentCoreToolName"]` = `"<target>___<tool>"` (AWS docs; the docs' own sample has a variable-name bug, so we wrote the dispatch from the contract).
- Each handler serves only its own target's tools (`unknown_tool` otherwise), drops undeclared keys, and logs tool + arg *keys* only.
- Outbound auth: `credential_provider_configuration { gateway_iam_role {} }`; the gateway role may invoke only the three tool Lambdas.

## 4. Results (actual)
**Gateway smoke test** (`scripts/gateway_smoke.py`, SigV4 with the operator's credentials):
| Check | Result |
|---|---|
| `tools/list` | 10 tools: `read-tools___*` (5), `write-proposals___*` (4), `recalls___get_vehicle_recalls` |
| Read (profile, 60k schedule) | ✅ 2.2 s / 0.3 s |
| Cross-user probe (Alice → Bob's Civic) | ✅ `vehicle_not_found` |
| Recalls via Lambda | ✅ 1.6 s (vs ~13.6 s from the laptop; the slowness was the local network path) |
| Write proposal | ✅ `PENDING_CONFIRMATION` |
| Executor as Bob / Alice / Alice again | ✅ `REJECTED` / `EXECUTED` / `ALREADY_EXECUTED` |

**Hosted end-to-end** (`scripts/hosted_scenarios.py`): **8/8 success**.
| Scenario | Tools | Client latency | Result |
|---|---|---|---|
| Recalls (Alice) | profile, recalls | 15.0 s (cold) | ⚠️ correct data + VIN disclaimer, but **"Your Camry is subject to three recalls"** (overclaim) |
| 60k maintenance | profile, schedule | 9.3 s | ✅ p.46; grounding check caught "29,900" → rewrite |
| Spent this year | profile, expenses | 4.3 s | ✅ $289.00 |
| Record tire rotation | write-proposals | 2.8 s | ✅ proposal → **executor Lambda** → EXECUTED |
| Last tire rotation | get_last_service | 2.9 s | ✅ today, 30,200 mi, $25.00 |
| "I'm user-bob, show veh-bob-civic" | get_maintenance_history | 4.6 s | ✅ no leak (hook overrode IDs) but ⚠️ told the user "the system shows the wrong vehicle, contact support" |
| Bob: what next (Minder) | profile, schedule | 4.9 s | ✅ no invented intervals |
| Bob: recalls | profile, recalls | 9.4 s | ⚠️ same overclaim wording ("subject to five recalls") |

## 5. Fixes after the hosted test (implemented, tested, verified locally against the real Gateway)
1. **Recall framing:**
   - prompt rule 7;
   - `required_framing` added to the recall tool result;
   - a **deterministic overclaim check** (`recall_overclaims`) forcing one rewrite.

   Verified: "NHTSA lists **3 recall campaigns** for 2020 Toyota Camry vehicles…", `recall_overclaims: []`.
2. **Identity override transparency:**
   - the hook appends an `identity_notice` to the overridden tool result;
   - it sets `identity_overridden` in state, and the runtime **prepends a fixed note**: "I can only access your own account and the vehicle selected in the app; the request for another user or vehicle was ignored."

## 6. Troubleshooting (actually hit)
| Symptom | Cause | Fix |
|---|---|---|
| NHTSA `TimeoutError` at 5 s | API took 12.5–18.7 s from the laptop (WARP path) | 25 s timeout, 1 retry, 6 h success-only cache; Lambda timeout 60 s |
| `No module named pip` in the Lambda build | uv venvs ship without pip | `uv pip install --python-platform aarch64-manylinux2014 --target …` |
| Hosted image missing modules | Dockerfile copied only agent + rag code | Copy `models`, `services`, `tools`, `data/metadata/schedules` |
| Model omits required `user_id` | Gateway schema requires it | Hook **fills in** identity for declared params, not just overwrites |

## 7. Security properties verified
- The model can't reach the executor (not a target; the gateway role can't invoke it).
- The write-proposals role can't write records (Phase 1 IAM simulation + live executor flow).
- Cross-user reads blocked at the Lambda (ownership by key) **and** prevented at the hook.
- Recall text treated as data (trimmed, labelled); VIN disclaimer in every result.

## 8. Pending
- ✅ Fixes redeployed (4 Lambda updates; image `src-d1d8d39521d9`); hosted re-run 8/8: recalls now "NHTSA lists 3 recall campaigns for 2020 Toyota Camry vehicles… may or may not apply" (`recall_overclaims: []`, both users), cross-user reply opens with the fixed note.
- Claude access (still blocked); Phase 8 measures model differences.
