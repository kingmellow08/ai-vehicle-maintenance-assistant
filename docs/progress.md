# Progress Tracker

_Last updated: 2026-11-25_

| Phase | Status |
|---|---|
| 0 Planning | ✅ Complete, reviewed |
| 1 Infrastructure foundation | ✅ Complete. Bootstrap + dev applied and verified (2026-11-25) |
| 2 RAG | ✅ Complete (2026-11-26): lab + managed KB `R4KOZA2LQZ` evaluated; generation via Nova 2 Lite fallback |
| 3 Agent + Runtime | ✅ Complete (2026-11-26): hosted on AgentCore Runtime `avma_dev_agent-607EnnGIbQ`; Transaction Search on |
| 4 DynamoDB integration | ✅ Complete (2026-11-27, local agent): schedule JSON, services, 9 tools, propose→confirm→execute, grounding check |
| 5 Gateway + MCP + NHTSA | ✅ Deployed (2026-11-27): Runtime → Gateway (MCP, AWS_IAM) → 3 Lambdas + executor; fixes redeployed + verified (8/8) |
| 6 AgentCore Memory | ✅ Deployed (2026-11-27): preferences + summaries per user; isolation verified; identity-note fix redeployed + verified |
| 7 Streamlit UI | ✅ Built (2026-11-27): local-only app, Confirm/Cancel, sanitised output; 15 tests |
| 8 Observability + evaluation | ✅ Deployed + evaluated (2026-11-28): dashboard, 3 alarms, EMF metrics; 52-case eval × 3 configs, A 48–49/52; 1 image redeploy pending |
| 9 Docs, blog, portfolio | ⏸ |

## Decisions recorded (2026-11-25)
- Model: Haiku 5.5 for dev, Opus 5.5 for evaluation, Haiku 5.5 as judge (ADR-0008)
- Remote state: S3 with native lockfile (ADR-0009)
- Encryption: service/AWS-managed keys, no CMK (ADR-0011)
- Budget: $25/month, alerts at 50/80/100% actual and 100% forecast
- ADRs 0001–0011 accepted

## Phase 1: completed
- Modules: `s3`, `dynamodb`, `ecr`, `cloudwatch`, `budgets`, `iam`, each with main/variables/outputs/versions/README.
- Roots: `infrastructure/bootstrap` (state bucket, local state) and `infrastructure/environments/dev` (module wiring only; S3 partial backend).
- `Makefile` with fmt/validate/plan/apply/destroy targets (billable targets marked).
- Arguments verified against `hashicorp/aws` v6.74.0 docs. Found that GSI `hash_key`/`range_key` are deprecated, so the module uses `key_schema`.
- Results: `terraform validate` succeeded for both roots. Bootstrap plan **7 to add**. Dev plan **32 to add** (scratch copy, local backend, placeholder email). Redacted plans are in `docs/architecture/plans/`.
- Docs: `docs/architecture/phase-1-infrastructure.md` (architecture, deploy, verify, cleanup, troubleshooting, cost), `docs/learning-notes/phase-1-concepts.md`.

**Applied 2026-11-25:** `infrastructure/bootstrap`, 7 resources (state bucket `avma-tfstate-<account>-us-east-1`). Verified: versioning Enabled, AES256, all public-access blocks true, BucketOwnerEnforced, TLS-deny policies, both lifecycle rules. `backend.hcl` generated (gitignored). 

**Applied 2026-11-25:** `infrastructure/environments/dev`, `Apply complete! Resources: 32 added, 0 changed, 0 destroyed.` State is in S3 (`avma/dev/terraform.tfstate`, native lockfile). Post-apply plan: no changes (exit 0).
Verified live:
- docs bucket AES256 with all public-access blocks on
- 4 tables ACTIVE, on-demand, PITR ENABLED, AWS-owned SSE (`SSEDescription` absent, as expected), GSIs `by-service-type` and `open-by-due-date`
- TTL ENABLED on `expires_at`
- ECR IMMUTABLE, scan-on-push, AES256
- 5 log groups at 14 days
- budget 25.0 USD MONTHLY with ACTUAL 50/80/100 and FORECASTED 100 notifications
- IAM simulations (10/10 as designed): write_proposals cannot write records; read_tools cannot update; recall_tool has no data access; executor cannot delete; runtime cannot touch DynamoDB and can invoke only the listed inference profiles.

## Phase 2a: done so far (2026-11-26)
- `modules/s3-vectors` + `module.rag_lab_vectors` (3 lab indexes). Plan **4 to add**, not applied.
- `application/rag/*` pipeline, `scripts/rag_{ingest,query,compare}.py`, 18 labelled questions, synthetic 2023 Camry decoy.
- Found and fixed in the dry run: table placement (extractor v2) and 1-token fragments (merge <25 tokens).
- 24 unit tests pass; ruff clean. Dry-run estimate for ingesting all three configs: ≈ $0.03.
- Findings: S3 Vectors now has full-text/hybrid search (ADR-0012, proposed; AWSCC-only in Terraform). Table-aware extraction (ADR-0013).
- Details: `docs/architecture/phase-2-rag.md`.

**Phase 2a results (2026-11-26):** 4,185 vectors in 3 lab indexes (~$0.02 Titan). fixed-200 best (hit@5 1.00, MRR 0.73). Guard threshold recalibrated 0.60 → 0.65 (ADR-0014). Key risk found: near-duplicate maintenance-log pages (30k vs 90k). Network issues documented in `docs/troubleshooting/`.
Generation demos (Nova 2 Lite fallback): 2/4 correct and cited; 30k-mile schedule answer misleading (near-duplicate pages); Minder code B refused (undetected table on p.552).

**Phase 2b prepared (2026-11-26):** `modules/bedrock-knowledge-base` (KB on S3 Vectors + S3 data source, FIXED_SIZE 200/10%), KB vector store (`module.kb_vectors`, required non-filterable keys), KB service role in `iam` (least privilege), `scripts/kb_{sync,query,compare}.py` (+ sidecars, Retrieve filter, same evaluation as 2a), 28 unit tests. Plan: **6 to add**, not applied. Dev generation default switched to Nova 2 Lite (IAM allow-list applied: 1 change).

**Phase 2b results (2026-11-26):** 6 resources applied; ingestion 4/4 docs indexed, 0 failed. KB hit@5 0.86 / MRR 0.64 (lab 1.00 / 0.73). KB guard threshold 0.34 on (1 − score). Both stacks get the 30,000-mile schedule wrong (near-duplicate pages), so Phase 4 uses a verified structured schedule. Details: `docs/architecture/phase-2-rag.md` §8c.

**Phase 3 so far (2026-11-26):** Strands agent (`application/agent/`): `search_manual` tool reading the vehicle from trusted agent state, `TrustedIdentityHook` (overrides model-supplied user_id/vehicle_id), Pydantic-validated AgentCore entrypoint, local CLI. 37 unit tests (scripted fake model). Local runs on Nova 2 Lite: grounded + cited; a vehicle-switch prompt leaked a "general" fact, fixed by tightening the prompt (2/2 re-runs). Dockerfile builds linux/arm64 with no emulation (ADR-0015); amd64 twin passed the container contract test. Terraform: `agentcore-observability`, `agentcore-runtime` modules; IAM adds `bedrock:Retrieve` (KB only) + `logs:PutResourcePolicy` (runtime log groups). Stage-1 plan: 3 to add.

**Phase 3 deployed (2026-11-26):** Transaction Search ACTIVE; arm64 image `src-45c4e831a263` pushed; runtime created; log group adopted via import (AgentCore creates it at runtime creation), retention 14 d, no drift. Hosted calls: 4/5 correct as expected; 1 malicious payload rejected. Cold start ≈ 8 s, warm session ≈ 0.8 s overhead. New failure class for Phase 8: **condition dropped** (Civic octane "91+" without the SPORT-mode qualifier). Details: `docs/architecture/phase-3-agent.md`.

**Phase 4 (2026-11-27):** structured Camry schedule (pp.39–53, cited, owner review pending), Honda = condition-based; services (repositories with ownership by key, Decimal calculations, `scheduled_at`, atomic idempotent execute); 9 tools (no identity params); numeric grounding check (ADR-0016) caught model arithmetic + invented intervals; seed data (11 items). 70 tests. Live: 30k/60k schedule questions now correct and cited (the Phase 2 RAG failure is fixed). Details: `docs/architecture/phase-4-dynamodb.md`.

**Phase 5 (2026-11-27):** tool catalogue → generated schemas; 4 Lambdas (read / write-proposals / recalls / executor, least-privilege roles); AgentCore Gateway `avma-dev-tools` with 3 Lambda targets (10 MCP tools); NHTSA client (25 s timeout, cache, disclaimer); SigV4 MCP auth; runtime switched to `AGENT_TOOLS=gateway`. Smoke test passed (cross-user blocked, executor rejects other users, idempotent). Hosted: 8/8 success; found recall overclaiming + confusing cross-user reply → fixed (deterministic checks), verified locally via the real Gateway, redeployed and verified (recall framing correct; cross-user note shown). Details: `docs/architecture/phase-5-gateway-mcp.md`.

**Phase 6 (2026-11-27):** AgentCore Memory with USER_PREFERENCE + SUMMARIZATION strategies in actor-scoped namespaces (no SEMANTIC, ADR-0017); actorId = trusted user_id; restored tool results filtered; identity re-asserted after restore. Hosted test: short-term continuity ✅, mileage still from tools ✅, preferences extracted and recalled in a new session ✅, Bob isolated ✅. Fix for the identity note on model-invented placeholder IDs redeployed and verified. Details: `docs/architecture/phase-6-memory.md`.

**Phase 7 (2026-11-27):** Streamlit app (`make ui`, 127.0.0.1 only). `backend.py` holds identity (dev sign-in allow-list), Runtime invoke, and the Confirm → executor call; `app.py` is UI only. Model output rendered with images/HTML stripped (ADR-0018). Tests: backend fakes + Streamlit AppTest (no Confirm click → no executor call; Cancel → no call; user switch → new session). Verified: health ok, bound to 127.0.0.1 (LAN refused), real vehicle lookup per user. Live chat through the browser pending (billable, cents). Details: `docs/architecture/phase-7-streamlit.md`.

**Phase 8 (2026-11-28):** monitoring module (dashboard `avma-dev-assistant`, alarms for tool Lambda errors / p90 latency / identity-override spikes, SNS email), EMF metrics from the runtime, traces verified in the runtime log group. Evaluation: 52 cases, configs A (Nova 2 Lite + checks), B (checks off), C (Nova Pro), Mistral judge; 3 full runs + a targeted verify. Findings fixed: Nova Pro vs hyphenated tool names (Gateway targets renamed), unresolvable citations (deterministic Sources footer), invented safety steps, a recall-check false positive, a regression caused by a new citation check, Nova Pro `<thinking>` leaks. Open: safety answers don't always search the manual. Details: `docs/architecture/phase-8-observability-evaluation.md`, `docs/evaluation-report.md`.

## Pending (needs you)
0. **Claude invocation still denied** after the Anthropic agreements for Haiku 5.5 and Opus 5.5 were accepted (11:06, with your approval) and report AVAILABLE. See `docs/troubleshooting/bedrock-claude-access-denied.md` (wait / Marketplace / Support case). Nova 2 Lite works as a fallback. Decide ADR-0012 (hybrid index) now that the near-duplicate schedule-page problem is measured.
1. ~~Apply bootstrap and dev~~ done.
2. ~~Create terraform.tfvars~~ done (gitignored).
3a. **Review the extracted Camry schedule** (`data/metadata/schedules/toyota-camry-2020.json`) against the W&M guide pp.39–53.
3. ~~Choose vehicles~~. Picked (changeable in `data/metadata/vehicles.yaml`): **2020 Toyota Camry** (fixed-interval schedule), **2020 Honda Civic** (Maintenance Minder, which tests no-invented-intervals), plus a **synthetic 2023 Toyota Camry decoy** (wrong-year retrieval test). Manuals downloaded and verified 2026-11-25 (see `data/metadata/manuals-manifest.yaml`): 2020 Camry Owner's Manual OM06158U (620 pp), 2020 Camry Warranty & Maintenance Guide (66 pp), 2020 Civic Sedan Owner's Manual ATBA2020OM (675 pp).
4. Before Phase 3: install arm64 emulation (`docker run --privileged --rm tonistiigi/binfmt --install arm64`).
5. Optional: `sudo dnf install tflint` for linting; move off Administrator access keys (SSO or role with MFA).

## Blockers
Confirm the AWS alert-subscription email; approve the Phase 8 follow-up image redeploy. Then Phase 9 (final docs, cost report, cleanup guide, blog post).

## Pinned versions (verified 2026-11-25)
Terraform 1.16.5 · hashicorp/aws 6.74.0 · strands-agents 1.67.0 · strands-agents-tools 0.9.0 · bedrock-agentcore 1.28.0 · boto3 1.44.12 · streamlit 1.67.0 · mcp 2.3.0 · pytest 9.2.0

## Next steps
After apply and verification: Phase 2 (RAG). Hand-built chunk/embed/query pipeline first (ADR-0010), then the `s3-vectors` and `bedrock-knowledge-base` modules.
