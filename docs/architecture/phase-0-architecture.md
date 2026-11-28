# Phase 0 — Architecture & Plan

Status: **Proposed. Awaiting user review** (2026-11-25)

Contents:
1. Verification results (service, provider, and model availability)
2. Target architecture
3. How each example question is processed
4. Identity, authorization & write confirmation
5. RAG design
6. DynamoDB data model & access patterns
7. Gateway tools (MCP)
8. Memory design
9. Observability design
10. Terraform module dependency graph
11. Cost estimate
12. Risks
13. Prerequisites
14. Phased roadmap

---

## 1. Verification results

Everything below was checked on 2026-11-25 with read-only calls against the account (us-east-1), the Terraform registry, provider source at tag `v6.74.0`, PyPI, and AWS docs.

### 1.1 Terraform provider support

Latest `hashicorp/aws` is **6.74.0** and latest `hashicorp/awscc` is 1.111.0. **Every required capability has a native `aws` resource, so `awscc` is not needed** (ADR-0002).

| Capability | Resource(s) in `hashicorp/aws` 6.74.0 | Key args confirmed |
|---|---|---|
| S3 Vectors | `aws_s3vectors_vector_bucket`, `aws_s3vectors_index`, `aws_s3vectors_vector_bucket_policy` | `dimension`, `distance_metric` (`cosine`/`euclidean`), `data_type=float32`, `metadata_configuration.non_filterable_metadata_keys`, `encryption_configuration` (all force-new) |
| Bedrock KB | `aws_bedrockagent_knowledge_base`, `aws_bedrockagent_data_source` | `storage_configuration.type = "S3_VECTORS"` + `s3_vectors_configuration.index_arn`; `chunking_strategy` ∈ `FIXED_SIZE`/`HIERARCHICAL`/`SEMANTIC`/`NONE` (**force-new**); `data_deletion_policy` |
| AgentCore Runtime | `aws_bedrockagentcore_agent_runtime`, `aws_bedrockagentcore_agent_runtime_endpoint` | `agent_runtime_artifact.container_configuration.container_uri` (or `code_configuration`), `network_configuration`, `protocol_configuration.server_protocol`, `environment_variables`, `lifecycle_configuration`, `authorizer_configuration`, `platform_version` V1/V2 |
| AgentCore Gateway | `aws_bedrockagentcore_gateway`, `aws_bedrockagentcore_gateway_target` | `authorizer_type` ∈ `CUSTOM_JWT`/`AWS_IAM`/`NONE`/`AUTHENTICATE_ONLY`; `protocol_type="MCP"`; MCP `search_type="SEMANTIC"`; target `mcp.lambda.{lambda_arn, tool_schema.inline_payload}`; `credential_provider_configuration` (required for Lambda targets); `interceptor_configuration` |
| AgentCore Memory | `aws_bedrockagentcore_memory`, `aws_bedrockagentcore_memory_strategy` | `event_expiry_duration` (7–365), `encryption_key_arn`, `memory_execution_role_arn`; strategies `SEMANTIC`, `SUMMARIZATION`, `USER_PREFERENCE`, `EPISODIC`, `CUSTOM` (max 6, one of each built-in) |
| Observability | `aws_xray_trace_segment_destination` (`destination = "CloudWatchLogs"` enables Transaction Search), `aws_cloudwatch_log_delivery_source/_destination/_delivery`, `aws_cloudwatch_log_resource_policy` | |
| Other | `aws_dynamodb_table`, `aws_ecr_repository`, `aws_ecr_lifecycle_policy`, `aws_cloudwatch_log_group`, `aws_cloudwatch_dashboard`, `aws_cloudwatch_metric_alarm`, `aws_budgets_budget`, `aws_lambda_function` | Standard |

Exact argument lists are re-verified when each module is written (CLAUDE.md §4).

### 1.2 Models (us-east-1, this account)

| Model | ID used | Status | Price (us-east-1, regional `us.` profile) |
|---|---|---|---|
| Claude Opus 5.5 (default agent model) | `us.anthropic.claude-opus-5-5` | ACTIVE, AUTHORIZED, entitlement AVAILABLE | $4.40 in / $22.00 out per 1M tokens ($4.00 / $20.00 via `global.` profile) |
| Claude Sonnet 5.5 (alt.) | `us.anthropic.claude-sonnet-5-5` | ACTIVE, AUTHORIZED | $2.20 / ~$11 per 1M |
| Claude Haiku 5.5 (cheap dev model / LLM judge) | `us.anthropic.claude-haiku-5-5` | ACTIVE, AUTHORIZED | $0.11 / $0.55 per 1M (≤100K-token prompts) |
| Titan Text Embeddings V2 | `amazon.titan-embed-text-v2:0` | ACTIVE, AUTHORIZED | $0.00002 per 1K tokens |

Claude models on Bedrock are invoked through **cross-region inference profiles** (`us.` or `global.`). IAM policies must allow both the profile ARN and the underlying foundation-model ARNs in each destination region. The Anthropic models report `agreementAvailability: NOT_AVAILABLE`, which the first real invocation will confirm is harmless (prerequisite P5).

### 1.3 Other verifications

- **AgentCore Runtime contract (HTTP):** ARM64 container listening on `0.0.0.0:8080`, `POST /invocations` (JSON or SSE), `GET /ping` → `{"status":"Healthy"|"HealthyBusy"}`. Session header is `X-Amzn-Bedrock-AgentCore-Runtime-Session-Id`. The `bedrock-agentcore` SDK's `BedrockAgentCoreApp` implements this contract.
- **S3 Vectors + Bedrock KB limits:** semantic search only (no hybrid). Up to **1 KB custom metadata and 35 metadata keys per vector**. Hierarchical chunking with large chunks can exceed the metadata limits. Float32 only. AWS recommends one vector index per KB.
- **NHTSA:** `GET https://api.nhtsa.gov/recalls/recallsByVehicle?make=&model=&modelYear=` is live (no key). Fields: `NHTSACampaignNumber, Component, Summary, Consequence, Remedy, ReportReceivedDate, parkIt, parkOutSide, overTheAirUpdate, …`.
- **PyPI (latest):** strands-agents 1.67.0, strands-agents-tools 0.9.0, bedrock-agentcore 1.28.0, bedrock-agentcore-starter-toolkit 0.3.14, boto3 1.44.12, streamlit 1.67.0, mcp 2.3.0, pytest 9.2.0.
- **Local toolchain:** Terraform 1.16.5, AWS CLI 2.37.0, Docker 29.7.2 (buildx; **no arm64 emulation installed**), Python 3.14.8, uv.
- **Account:** IAM user in `Administrators`, long-lived access keys, no existing budgets.

---

## 2. Target architecture

```mermaid
flowchart LR
  subgraph Local["Developer laptop (V1 — never public)"]
    UI["Streamlit app<br/>trusted server-side user_id"]
  end

  subgraph AWS["AWS account — us-east-1"]
    RT["AgentCore Runtime<br/>Strands agent (ARM64 container from ECR)"]
    MEM["AgentCore Memory<br/>STM events + LTM (summaries, preferences)"]
    GW["AgentCore Gateway (MCP)<br/>inbound auth: AWS_IAM"]
    KB["Bedrock Knowledge Base"]
    VEC[("S3 Vectors index<br/>Titan V2 1024-d cosine")]
    DOCS[("S3 docs bucket<br/>manuals + .metadata.json")]
    FM["Bedrock FM<br/>Claude (inference profile)"]
    EMB["Titan Text Embeddings V2"]

    subgraph Lambdas["Lambda tool targets (privilege-scoped)"]
      LR["vehicle-read-tools<br/>(DDB read-only)"]
      LW["vehicle-write-proposals<br/>(writes PendingActions only)"]
      LN["recall-tool<br/>(no DDB access, internet egress)"]
    end
    EX["action-executor Lambda<br/>NOT exposed to the model"]
    DDB[("DynamoDB<br/>Vehicles · MaintenanceRecords ·<br/>Reminders · PendingActions")]
    OBS["CloudWatch: logs, metrics, dashboards,<br/>Transaction Search (OTel spans), alarms"]
    BUD["AWS Budgets"]
  end
  NHTSA["api.nhtsa.gov"]

  UI -- "InvokeAgentRuntime (SigV4)<br/>payload: prompt, user_id, vehicle_id, session_id" --> RT
  UI -- "Confirm click → Invoke (SigV4)" --> EX
  RT -- Converse --> FM
  RT -- "Retrieve + metadata filter<br/>(agent-side tool)" --> KB
  KB --> VEC
  KB -. ingestion job .-> DOCS
  KB -. embeddings .-> EMB
  RT -- "MCP over HTTPS (SigV4)" --> GW
  GW --> LR & LW & LN
  LR --> DDB
  LW --> DDB
  EX --> DDB
  LN --> NHTSA
  RT <--> MEM
  RT -. OTel .-> OBS
  GW -. logs .-> OBS
  MEM -. logs .-> OBS
```

**Plane separation**
- **Control plane (Terraform):** every box above except image builds, KB ingestion jobs, and data seeding.
- **Build/ops plane (`scripts/` + `Makefile`):** `docker buildx --platform linux/arm64` → ECR push; `start-ingestion-job`; seeding; invoking the agent.
- **Data plane:** Streamlit → Runtime → (FM, KB, Gateway, Memory).

---

## 3. How each example question is processed

| # | Question | RAG | DynamoDB | External API | Memory | Multi-tool | Flow |
|---|---|:-:|:-:|:-:|:-:|:-:|---|
| 1 | "What maintenance does my vehicle need at 60,000 miles?" | ✅ | ✅ (vehicle profile) | | ◐ (unit preference) | ✅ | `get_vehicle_profile` → make/model/year → `search_manual(query, filter=vehicle)` → answer **quoting the schedule with citations**. If a verified schedule JSON exists, `calculate_upcoming_maintenance` adds a deterministic list. |
| 2 | "When was my last oil change?" | | ✅ | | | | `get_last_service(vehicle_id, service_type=oil_change)` → GSI query, newest first, limit 1. Pure DB answer, no citation needed. |
| 3 | "What does this warning light mean?" | ✅ | ✅ (to pick the manual) | | ✅ (resolves "this", e.g. earlier description) | ✅ | Agent asks for the light's color/symbol if missing → `search_manual` filtered to the vehicle → cite. Red/safety lights trigger the safety-escalation instruction. |
| 4 | "How much have I spent on maintenance this year?" | | ✅ | | | | `calculate_maintenance_expenses(scope=user or vehicle, from=YYYY-01-01, to=today)` → Python `Decimal` sum grouped by currency. The LLM only phrases the result. |
| 5 | "Are there any recalls for my vehicle?" | | ✅ (make/model/year) | ✅ NHTSA | | ✅ | `get_vehicle_profile` → `get_vehicle_recalls(make, model, year)` → summary **plus the mandatory disclaimer**: results are for the model/year, not confirmation for this VIN. Link to nhtsa.gov/recalls. |
| 6 | "Record an oil change completed today at 52,000 miles for $75." | | ✅ write | | | ✅ | `add_maintenance_record(...)` → **creates a PendingAction only** → UI shows a confirmation card → user clicks Confirm → executor Lambda writes the record idempotently and bumps `current_mileage` in one transaction. |
| 7 | "Based on my history and the manual, what should I consider next?" | ✅ | ✅ | | ◐ | ✅ (3–4 tools) | `get_vehicle_profile` + `get_maintenance_history` + `search_manual` (schedule sections) + `calculate_upcoming_maintenance` → answer split into **"Documented in your manual"** (cited) vs **"Recommendation"** (labelled, hedged). |

**Missing information:** if retrieval returns no chunk above the score threshold, or none whose metadata matches the vehicle, the tool returns `{"found": false}`. The system prompt requires the agent to say the manual does not cover this and suggest the official manual or a dealer. It must not answer from model priors. This is measured in evaluation (unsupported-claim rate).

---

## 4. Identity, authorization & write confirmation

This is the most important security design in the project, so it gets the most care.

### 4.1 Trusted identity flow (V1)
1. Streamlit runs **server-side** with a configured test identity (`APP_USER_ID`, e.g. `user-alice`). It can switch between seeded test users so cross-user tests can run.
2. Streamlit invokes Runtime with SigV4 using local AWS credentials. Only IAM principals holding `bedrock-agentcore:InvokeAgentRuntime` on this runtime can call it. The payload carries `user_id`, `vehicle_id`, `session_id`, and `prompt`.
3. Inside the agent, `user_id` lives in **agent state**, not in the conversation. A Strands `BeforeToolCallEvent` hook **overwrites** `user_id` (and validates `vehicle_id`) on every tool call. Anything the model writes for these fields is discarded.
4. Every Lambda re-checks ownership: `GetItem(Vehicles, {user_id, vehicle_id})` must exist before any read or write on that vehicle's records. Records also carry `user_id` for defense in depth.
5. Gateway inbound auth is `AWS_IAM`, so only the Runtime execution role can call it (ADR-0007).

**Known V1 limitation (documented, not hidden):** identity is asserted by the trusted Streamlit server, not proven by a user token. Production would add Cognito (or another OIDC provider) → `CUSTOM_JWT` authorizer on Runtime and Gateway, with `user_id` derived from JWT claims (ADR-0006).

### 4.2 Write confirmation (enforced outside the model)

```mermaid
sequenceDiagram
  participant U as User
  participant S as Streamlit (server)
  participant A as Agent (Runtime)
  participant G as Gateway → write-proposals λ
  participant P as PendingActions table
  participant X as action-executor λ
  participant D as Vehicles/Records tables
  U->>S: "Record an oil change today at 52,000 mi for $75"
  S->>A: invoke(prompt, user_id, vehicle_id)
  A->>G: add_maintenance_record(args) [user_id injected by hook]
  G->>P: Put {action_id, user_id, type, payload, payload_hash, status=PENDING, ttl=15m}
  G-->>A: {status:"PENDING_CONFIRMATION", action_id, summary}
  A-->>S: answer + pending action card
  S->>U: "Confirm: oil change, 2026-11-25, 52,000 mi, $75.00 USD?"
  U->>S: clicks Confirm
  S->>X: Invoke {action_id, user_id}  (direct SigV4, not via agent)
  X->>P: Update status PENDING→EXECUTED IF user_id matches AND not expired (atomic, single-use)
  X->>D: TransactWrite: Put record (attribute_not_exists) + Update mileage (IF new ≥ current)
  X-->>S: result
```

- The model **cannot** execute a write. The executor is not a Gateway target, and the agent role has no permission to invoke it.
- Idempotency: `maintenance_id` is derived from `action_id`, and every write uses a conditional expression, so a double click or retry is a no-op.
- The payload is hashed when proposed and the executor runs exactly what was shown to the user.

---

## 5. RAG design

### 5.1 Two-stage learning approach (ADR-0010)
- **Phase 2a: hand-built pipeline** (`application/rag/`). Python loads the PDF → extracts text → chunks it (3 configurations) → embeds with Titan V2 → `PutVectors` into experiment indexes → `QueryVectors` with metadata filter → prints raw chunks, distances, and metadata → calls the LLM with injected context → cites. Every step is visible, so this is where chunking, overlap, similarity, top-K, and filtering are learned.
- **Phase 2b: managed Bedrock KB** with the chosen chunking config, a `.metadata.json` sidecar per document, `Retrieve` with a `filter`, and a comparison against 2a.

### 5.2 Wrong-vehicle protection
1. Metadata on every document: `make`, `model`, `model_year` (number), `doc_type`, `doc_version`, `market`, `source_url`, `is_synthetic`. All lowercase and normalized, within the 1 KB / 35-key limit.
2. The filter is built **in code from the DynamoDB vehicle record**: `andAll[equals make, equals model, equals model_year]`. The model never supplies the filter.
3. **Post-retrieval guard:** drop any chunk whose metadata does not match the vehicle, then apply a score threshold.
4. **Test corpus includes a decoy**: same make and model, different year. Evaluation cases assert that no decoy chunk is ever cited.

### 5.3 Maintenance intervals: avoiding invention
Owner's manuals are unstructured, but `calculate_upcoming_maintenance` needs structured intervals. Plan: `data/metadata/schedules/<make>-<model>-<year>.json` holds intervals **extracted from the manual with page citations and human-verified** (LLM-assisted extraction plus manual review in Phase 4). With no verified schedule, the tool returns `schedule_available: false` and the agent falls back to cited RAG text with no computed due dates.

---

## 6. DynamoDB data model & access patterns (ADR-0004)

Four tables, on-demand, SSE enabled, PITR on, deletion protection configurable (off in dev).

| Table | PK | SK | GSIs | Notes |
|---|---|---|---|---|
| `Vehicles` | `user_id` | `vehicle_id` | — | Key itself enforces ownership: a `GetItem` needs both. |
| `MaintenanceRecords` | `vehicle_id` | `record_sk = {service_date}#{maintenance_id}` | `GSI1` PK `vehicle_service = {vehicle_id}#{service_type}`, SK `service_date` | Stores `user_id`, `cost` (Number→Decimal), `currency`, `mileage`. |
| `Reminders` | `vehicle_id` | `reminder_id` | `GSI_open` PK `vehicle_id`, SK `open_due_date` (**sparse**: attribute present only while `status=OPEN`) | Completing a reminder removes `open_due_date` → drops out of the index. |
| `PendingActions` | `action_id` | — | — | TTL on `expires_at`. Single-use via conditional update. |

| # | Access pattern | Operation |
|---|---|---|
| AP1 | List a user's vehicles | `Query Vehicles PK=user_id` |
| AP2 | Get vehicle (with ownership) | `GetItem Vehicles (user_id, vehicle_id)` |
| AP3 | Register vehicle | `PutItem` + `attribute_not_exists(vehicle_id)` (via executor) |
| AP4 | Update mileage | `UpdateItem` + `attribute_exists(vehicle_id) AND current_mileage <= :new` |
| AP5 | Add maintenance record (+ bump mileage) | `TransactWriteItems`: Put record `attribute_not_exists` + conditional Update vehicle |
| AP6 | History for a vehicle, newest first, optional date range | `Query MaintenanceRecords PK=vehicle_id, SK BETWEEN, ScanIndexForward=false` |
| AP7 | Last service of a type | `Query GSI1 PK={vehicle_id}#{type}, ScanIndexForward=false, Limit=1` |
| AP8 | Expenses for a vehicle in a range | AP6 + Python `Decimal` sum per currency |
| AP9 | Expenses across a user's vehicles | AP1 → AP8 per vehicle (N is small) |
| AP10 | Upcoming reminders (date-based) | `Query GSI_open PK=vehicle_id, SK <= :horizon` |
| AP11 | Upcoming (mileage-based) | AP10 result + deterministic comparison with `current_mileage` |
| AP12 | Create reminder | `PutItem` + `attribute_not_exists` (via executor) |
| AP13 | Propose / consume pending action | `PutItem` / `UpdateItem` with `status=PENDING AND user_id=:u AND expires_at > :now` |

**Why not store maintenance records as embeddings?** Records need exact retrieval ("the last oil change", not "something similar to an oil change"), aggregation (sums), conditional updates, and transactions. Vector search gives approximate nearest neighbours with no consistency guarantees, so it is the wrong tool. RAG stays for unstructured manufacturer prose.

---

## 7. Gateway tools (MCP)

| Tool | R/W | Lambda target | DDB access |
|---|---|---|---|
| `get_vehicle_profile` | R | vehicle-read-tools | Vehicles: GetItem/Query |
| `get_maintenance_history` | R | vehicle-read-tools | Records: Query |
| `get_last_service` | R | vehicle-read-tools | Records GSI1: Query |
| `calculate_maintenance_expenses` | R | vehicle-read-tools | Vehicles + Records: Query |
| `calculate_upcoming_maintenance` | R | vehicle-read-tools | Vehicles, Records, Reminders: Query (+ bundled schedules) |
| `get_vehicle_recalls` | R | recall-tool | **none**; outbound HTTPS only |
| `register_vehicle` | W (proposal) | vehicle-write-proposals | PendingActions: PutItem only |
| `update_vehicle_mileage` | W (proposal) | vehicle-write-proposals | PendingActions: PutItem only (+ Vehicles GetItem for ownership) |
| `add_maintenance_record` | W (proposal) | vehicle-write-proposals | same |
| `create_maintenance_reminder` | W (proposal) | vehicle-write-proposals | same |
| `search_manual` | R | **agent-side Strands tool** (ADR-0003) | n/a (`bedrock:Retrieve` on one KB) |

A Lambda target receives the tool name in its context, so one Lambda can serve several tools from a router. Schemas are generated from the Pydantic models in `application/models` and passed as `tool_schema.inline_payload`, so there is a single source of truth.

---

## 8. Memory design

- One AgentCore Memory resource. `actorId = user_id` (trusted). `sessionId` = one Streamlit conversation.
- **Short-term:** conversation turns stored as events (`CreateEvent`) and loaded on session resume.
- **Long-term strategies:** `SUMMARIZATION` (namespace `/summaries/{actorId}/{sessionId}`) and `USER_PREFERENCE` (namespace `/preferences/{actorId}`), e.g. "prefers km", "usually services at dealer X".
- **Isolation:** the agent only builds namespaces from the trusted `actorId`. An integration test writes a preference as user A and asserts that user B's retrieval returns nothing.
- **Never** stored or trusted in memory: mileage, costs, records. If memory and DynamoDB disagree, DynamoDB wins and the agent re-queries.

| Store | Holds | Lifetime | Authority |
|---|---|---|---|
| LLM context window | Current turn's prompt + tool results | One model call | Ephemeral |
| AgentCore Memory | Dialogue history, summaries, preferences | Days to months (expiry configurable) | Soft hints |
| DynamoDB | Vehicles, records, reminders, expenses | Until deleted | **Authoritative** |
| Knowledge Base | Manufacturer documentation | Until re-ingested | Authoritative for documented facts, with citation |

---

## 9. Observability design

- **Transaction Search:** `aws_xray_trace_segment_destination { destination = "CloudWatchLogs" }` plus a log resource policy for `aws/spans`. This is required for AgentCore Observability's GenAI dashboards.
- **Runtime:** ADOT (`aws-opentelemetry-distro`) with `opentelemetry-instrument` as the entrypoint. Strands emits OTel spans for agent cycles, model calls (token usage), and tool calls.
- **Gateway & Memory:** vended log delivery (`aws_cloudwatch_log_delivery_*`) into dedicated log groups.
- **Custom metrics** via Embedded Metric Format from the agent: `ToolInvocations`, `ToolFailures`, `RetrievalLatencyMs`, `RetrievalEmpty`, `UnsupportedResponse`, `EstimatedCostUSD` (tokens × configured price table).
- **Dashboard + alarms:** tool failure rate, p95 latency, retrieval-empty rate, daily estimated cost.
- **Redaction:** a log filter redacts emails, phone numbers, VIN-shaped strings, and free-text notes before logging. Prompts are not logged at INFO level.

---

## 10. Terraform module dependency graph

```mermaid
flowchart TD
  BOOT["bootstrap<br/>(state bucket, local state)"] -.-> ROOT["environments/dev (root)"]
  ROOT --> S3["s3 (docs bucket)"]
  ROOT --> DDB["dynamodb (4 tables)"]
  ROOT --> ECR["ecr"]
  ROOT --> CW["cloudwatch (log groups, dashboard, alarms)"]
  ROOT --> BUD["budgets"]
  ROOT --> VEC["s3-vectors"]
  ROOT --> IAM["iam (roles + scoped policies)"]
  S3 --> IAM
  DDB --> IAM
  ECR --> IAM
  VEC --> IAM
  IAM --> KB["bedrock-knowledge-base"]
  VEC --> KB
  S3 --> KB
  IAM --> LAM["lambda (4 functions)"]
  DDB --> LAM
  CW --> LAM
  LAM --> GW["agentcore-gateway (+targets)"]
  IAM --> GW
  IAM --> MEMR["agentcore-memory"]
  IAM --> RT["agentcore-runtime"]
  ECR --> RT
  KB --> RT
  GW --> RT
  MEMR --> RT
  OBS["agentcore-observability<br/>(Transaction Search, log deliveries)"] --> RT
  GW --> OBS
  MEMR --> OBS
```

There are no cycles at resource level. IAM roles are created first, and policies that reference later ARNs (KB, Gateway, Memory) are separate `aws_iam_role_policy` resources, so the graph stays acyclic. Each module is **added in the phase that needs it**, so `terraform plan` stays small and reviewable.

| Phase | Modules introduced |
|---|---|
| 1 | bootstrap, s3, dynamodb, ecr, cloudwatch, budgets, iam (base roles) |
| 2 | s3-vectors, bedrock-knowledge-base |
| 3 | agentcore-runtime, agentcore-observability |
| 5 | lambda, agentcore-gateway |
| 6 | agentcore-memory |

---

## 11. Cost estimate (us-east-1, list prices queried from AWS Price List API on 2026-11-25)

**Assumptions (a busy learning month):** two manuals of about 600 pages each (about 700K tokens); three chunking experiments; 500 agent questions; about 3 model calls per question with about 6K input and 500 output tokens per call; 1,500 tool calls; Runtime sessions with 20 s active CPU and a 5-minute idle timeout.

| Item | Unit price | Monthly estimate |
|---|---|---|
| **Claude Opus 5.5** (`us.` profile), ~18K in + 1.5K out per question | $4.40 / $22 per 1M | **≈ $0.11 per question → ≈ $56 per 500 questions** |
| (alt.) Claude Haiku 5.5 for dev iterations | $0.11 / $0.55 per 1M | ≈ $0.003 per question → ≈ $1.40 |
| Titan V2 embeddings (2.1M ingest tokens + queries) | $0.00002 / 1K | < $0.10 |
| S3 Vectors storage, PUT, queries | $0.06/GB-mo, $0.20/GB put, $0.055/1K req | < $0.20 |
| AgentCore Runtime (V1) | $0.0895/vCPU-h, $0.00945/GB-h | ≈ $1–2 |
| AgentCore Gateway | $0.000005/invocation, $0.0002/tool-index-mo | < $0.05 |
| AgentCore Memory | STM events $0; LTM $0.00075/record-mo; retrieval $0.0005 | < $0.50 |
| Lambda, DynamoDB on-demand, S3 Standard | — | < $0.50 (mostly free tier) |
| ECR (≤ 5 images, lifecycle policy) | $0.10/GB-mo | < $0.20 |
| CloudWatch Logs | $0.50/GB ingest, $0.03/GB-mo | ≈ $0.50–1 |
| Transaction Search spans, dashboard, alarms | *not re-queried; first dashboards/alarms in free tier* | ≈ $0–3 |
| AWS Budgets (2 budgets) | first 2 free | $0 |
| Optional customer-managed KMS key | ~$1/key-mo | $0–1 |
| **Total — Phase 1 infra idle** | | **< $1 / month** |
| **Total — active month, Opus 5.5 throughout** | | **≈ $60–70** |
| **Total — active month, Haiku 5.5 for dev + Opus 5.5 for eval runs** | | **≈ $10–20** |

**Model tokens dominate the cost; infrastructure is close to zero.** Levers: model choice (your decision, ADR-0008), prompt caching for the system prompt and tool list (Bedrock supports it for Claude), fewer tool round-trips, and a low Runtime idle timeout. Proposed budget: **$25/month** with 50/80/100% actual and 100% forecasted email alerts (amount configurable).

---

## 12. Risks

| # | Risk | Impact | Mitigation |
|---|---|---|---|
| R1 | No arm64 emulation on the x86_64 laptop, so the AgentCore image can't be built | Blocks Phase 3 | Install binfmt/QEMU (P3), or build in CodeBuild, or use Runtime `code_configuration` (S3 zip, `PYTHON_3_13`) as fallback |
| R2 | KB on S3 Vectors fails ingestion if Bedrock's internal text/metadata keys aren't declared non-filterable, or metadata exceeds 1 KB | Ingestion errors | Index `non_filterable_metadata_keys = ["AMAZON_BEDROCK_TEXT", "AMAZON_BEDROCK_METADATA"]` (the documented pattern; re-verify in Phase 2); keep metadata small; avoid large hierarchical chunks |
| R3 | `chunking_strategy` and S3 Vectors index settings are force-new, so changing them destroys and recreates | Accidental re-ingestion, lost vectors | Chunking comparison runs in Phase 2a's hand-built pipeline; Terraform holds only the chosen config; `lifecycle { prevent_destroy }` optional |
| R4 | Identity is server-asserted in V1, not token-proven | Weaker than production auth | Documented limitation; hooks enforce it in code; Lambda ownership checks; ADR-0006 production path (Cognito + CUSTOM_JWT) |
| R5 | Prompt injection via manuals, NHTSA text, or user notes | Model tries unwanted actions | Model cannot execute writes; untrusted-content delimiting; tool allow-list; injection cases in the eval set |
| R6 | Copyright and licensing of owner's manuals | Legal | Real manuals stay private in S3 and gitignored, never redistributed; synthetic, clearly labelled test docs are committed |
| R7 | Interval invention: the model fills gaps with priors | Unsafe or incorrect advice | Verified-schedule JSON + deterministic calc; `found:false` path; unsupported-claim metric in eval |
| R8 | Strands ↔ Gateway SigV4 MCP transport details, and Opus 5.5 request fields (effort, thinking) via the Converse API | Integration friction in Phases 3 and 5 | Verify against current Strands and `bedrock-agentcore` docs during those phases; prototype early |
| R9 | AgentCore and Strands are fast-moving (frequent releases) | Breaking changes | Pin versions in `requirements.txt`; record versions in progress.md |
| R10 | Cost runaway from eval loops on Opus | Budget | Budget alerts; Haiku for dev iterations (your call); max-iteration and token caps in the agent |
| R11 | Account uses long-lived Administrator access keys | Credential risk | Recommend IAM Identity Center or a scoped deploy role with MFA before Phase 1 apply (P2) |
| R12 | Python 3.14 locally vs. 3.13 in containers | Wheel or behaviour drift | `uv` pins 3.13 for the project venv |

---

## 13. Prerequisites (before Phase 1)

| # | Prerequisite | Status |
|---|---|---|
| P1 | Terraform ≥ 1.10, AWS CLI v2, Docker, uv | ✅ present |
| P2 | (Recommended) deploy with an SSO or role-based profile with MFA instead of Administrator access keys | ⏳ your choice |
| P3 | arm64 build support: `docker run --privileged --rm tonistiigi/binfmt --install arm64` (or `sudo dnf install qemu-user-static`) | ⏳ needed by Phase 3 |
| P4 | Budget alert email address (goes only in `terraform.tfvars`, never committed) | ⏳ |
| P5 | One-off smoke call to `us.anthropic.claude-opus-5-5` via Converse to confirm model access (costs < $0.01, needs your OK) | ⏳ Phase 2 |
| P6 | Choose the two vehicles and source documents (see open questions in progress.md) | ⏳ |
| P7 | Python 3.13 via `uv python install 3.13` | ⏳ |

---

## 14. Phased roadmap

| Phase | Deliverable | Billable? | Gate |
|---|---|---|---|
| **0 Planning** | This doc, CLAUDE.md, ADRs, progress tracker | No | **You review** |
| **1 Infra foundation** | bootstrap (state), s3, dynamodb, ecr, cloudwatch, budgets, iam modules; plan; diagram; cost; deploy and cleanup guide | ~$0 idle | Review plan → approve apply |
| **2 RAG** | 2a hand-built pipeline (chunk/embed/query, 3 chunking configs, raw chunk and score output); 2b s3-vectors + bedrock-knowledge-base modules, metadata sidecars, ingestion script, `retrieve.py` standalone CLI, no-answer behaviour | Cents | Review comparison |
| **3 Agent** | Strands agent locally with `search_manual` tool; Dockerfile (ARM64) → ECR; agentcore-runtime + agentcore-observability modules; `invoke_agent.py` | Low | Review |
| **4 DynamoDB integration** | `application/services` repos + deterministic calcs + pending-actions; moto unit tests; verified schedule JSON; tools first as **local** Strands tools | ~$0 | Review |
| **5 Gateway + MCP** | lambda + agentcore-gateway modules; 4 Lambdas; NHTSA client with timeouts and disclaimer; confirmation executor; tool-discovery demo | Low | Review |
| **6 Memory** | agentcore-memory module; STM/LTM integration; isolation tests | Low | Review |
| **7 Streamlit** | Dashboard, assistant (citations, tool status, confirm cards), vehicle management | No (local) | Review |
| **8 Observability + Eval** | Dashboards, alarms, EMF metrics, redaction; 40+ case eval set; 3-config comparison report | Eval cost (tracked) | Review report |
| **9 Wrap-up** | README, cost breakdown, cleanup runbook, blog post, portfolio description | No | Final review |
