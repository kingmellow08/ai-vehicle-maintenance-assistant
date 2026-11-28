# AI Vehicle Maintenance Assistant — task runner
# Billable targets (*-apply, *-destroy) require explicit approval before running (CLAUDE.md §11).

SHELL        := /bin/bash
TF_BOOTSTRAP := infrastructure/bootstrap
TF_DEV       := infrastructure/environments/dev

.DEFAULT_GOAL := help
.PHONY: eval ui lambda-build tool-schemas gateway-smoke hosted-scenarios memory-scenarios seed-dev agent-scenarios schedule-extract agent-local agent-image-local agent-push agent-invoke test lint rag-dry-run rag-ingest rag-compare kb-sync-dry-run kb-sync kb-compare verify verify-functional help tf-fmt tf-fmt-check tf-validate \
        bootstrap-init bootstrap-plan bootstrap-apply bootstrap-backend \
        dev-init dev-plan dev-apply dev-output dev-destroy-plan dev-destroy

help: ## Show targets
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-20s\033[0m %s\n", $$1, $$2}'

## ---------- Static checks (free) ----------
tf-fmt: ## Format all Terraform
	terraform fmt -recursive infrastructure

tf-fmt-check: ## Fail if Terraform is not formatted
	terraform fmt -recursive -check -diff infrastructure

tf-validate: ## Validate bootstrap + dev without touching any backend
	terraform -chdir=$(TF_BOOTSTRAP) init -backend=false -input=false >/dev/null && terraform -chdir=$(TF_BOOTSTRAP) validate
	terraform -chdir=$(TF_DEV) init -backend=false -input=false >/dev/null && terraform -chdir=$(TF_DEV) validate

## ---------- Bootstrap (remote state bucket) ----------
bootstrap-init: ## Init bootstrap (local state)
	terraform -chdir=$(TF_BOOTSTRAP) init -input=false

bootstrap-plan: bootstrap-init ## Plan the state bucket
	terraform -chdir=$(TF_BOOTSTRAP) plan -input=false -out=tfplan

bootstrap-apply: ## [BILLABLE, needs approval] Apply the saved bootstrap plan
	terraform -chdir=$(TF_BOOTSTRAP) apply -input=false tfplan

bootstrap-backend: ## Write dev backend.hcl from bootstrap outputs
	terraform -chdir=$(TF_BOOTSTRAP) output -raw backend_hcl > $(TF_DEV)/backend.hcl
	@echo "wrote $(TF_DEV)/backend.hcl"

## ---------- Dev environment ----------
dev-init: ## Init dev with the S3 backend (needs backend.hcl)
	terraform -chdir=$(TF_DEV) init -input=false -reconfigure -backend-config=backend.hcl

dev-plan: ## Plan dev (needs terraform.tfvars)
	terraform -chdir=$(TF_DEV) plan -input=false -out=tfplan

dev-apply: ## [BILLABLE, needs approval] Apply the saved dev plan
	terraform -chdir=$(TF_DEV) apply -input=false tfplan

dev-output: ## Show dev outputs
	terraform -chdir=$(TF_DEV) output

dev-destroy-plan: ## Plan destruction of dev (review before destroying)
	terraform -chdir=$(TF_DEV) plan -destroy -input=false -out=destroy.tfplan

dev-destroy: ## [DESTRUCTIVE, needs approval] Apply the saved destroy plan
	terraform -chdir=$(TF_DEV) apply -input=false destroy.tfplan

## ---------- Verification ----------
verify: ## Read-only Phase 1 health check (free)
	@scripts/verify_phase1.sh

verify-functional: ## Health check + write/read/delete test data (< $$0.0001)
	@scripts/verify_phase1.sh --functional

## ---------- Python / RAG (Phase 2) ----------
PY      := .venv/bin/python
RAG_ENV  = RAG_LAB_VECTOR_BUCKET=$$(terraform -chdir=$(TF_DEV) output -raw rag_lab_vector_bucket_name)

test: ## Unit tests (no AWS)
	$(PY) -m pytest

lint: ## Ruff lint + format check
	.venv/bin/ruff check . && .venv/bin/ruff format --check .

rag-dry-run: ## Extract + chunk all configs, print stats + cost estimate (free)
	$(PY) scripts/rag_ingest.py --dry-run

rag-ingest: ## [BILLABLE, cents] Embed + store all chunking configs
	$(RAG_ENV) $(PY) scripts/rag_ingest.py --config all

rag-compare: ## [BILLABLE, < $$0.01] Compare chunking configs on labelled questions
	$(RAG_ENV) $(PY) scripts/rag_compare.py

## ---------- Managed Knowledge Base (Phase 2b) ----------
KB_ENV = DOCS_BUCKET=$$(terraform -chdir=$(TF_DEV) output -raw docs_bucket_name) \
         KNOWLEDGE_BASE_ID=$$(terraform -chdir=$(TF_DEV) output -raw knowledge_base_id) \
         KB_DATA_SOURCE_ID=$$(terraform -chdir=$(TF_DEV) output -raw knowledge_base_data_source_id)

kb-sync-dry-run: ## Show S3 keys + metadata sidecars (free)
	$(PY) scripts/kb_sync.py --dry-run

kb-sync: ## [BILLABLE, ~$$0.01] Upload manuals + sidecars, run KB ingestion job, wait
	$(KB_ENV) $(PY) scripts/kb_sync.py

kb-compare: ## [BILLABLE, < $$0.01] Score the KB on the labelled questions
	$(KB_ENV) $(PY) scripts/kb_compare.py

## ---------- Agent (Phase 3) ----------
agent-local: ## Run the agent locally: make agent-local VEHICLE=veh-alice-camry
	KNOWLEDGE_BASE_ID=$$(terraform -chdir=$(TF_DEV) output -raw knowledge_base_id) $(PY) -m application.agent.local_chat --vehicle $(VEHICLE)

agent-image-local: ## Build an amd64 twin of the agent image for local contract tests (free)
	docker buildx build --platform linux/amd64 -f application/Dockerfile -t avma-agent:local-amd64 --load .

agent-push: ## [BILLABLE, ECR storage cents] Build linux/arm64 image and push with an immutable tag
	scripts/build_push_agent.sh

seed-dev: ## [DynamoDB writes, < $$0.0001] Idempotent dev seed (Alice: Camry, Bob: Civic)
	$(PY) scripts/seed_dev_data.py

agent-scenarios: ## [BILLABLE, < $$0.05] Phase 4 end-to-end scenarios (local agent, real DynamoDB + KB)
	$(PY) scripts/agent_scenarios.py

schedule-extract: ## Re-extract the Camry schedule JSON from the W&M guide (free)
	$(PY) scripts/extract_schedule.py --pdf data/manuals/toyota-camry-2020/2020-camry-warranty-maintenance-guide.pdf

agent-invoke: ## [BILLABLE, < $$0.01] Invoke the hosted agent: make agent-invoke VEHICLE=veh-alice-camry PROMPT="..."
	$(PY) scripts/invoke_agent.py --vehicle $(VEHICLE) --prompt "$(PROMPT)"

lambda-build: ## Build the deterministic arm64 Lambda zip (dist/lambda-tools.zip, free)
	.venv/bin/python scripts/build_lambda.py

tool-schemas: ## Regenerate Gateway tool schemas from the catalogue (free)
	.venv/bin/python scripts/generate_tool_schemas.py

gateway-smoke: ## [BILLABLE, < $$0.01] Gateway smoke test: list tools, reads, cross-user probe, executor flow
	.venv/bin/python scripts/gateway_smoke.py

hosted-scenarios: ## [BILLABLE, < $$0.05] Hosted Runtime -> Gateway -> Lambda scenarios (8 invocations)
	.venv/bin/python scripts/hosted_scenarios.py

memory-scenarios: ## [BILLABLE, < $$0.05] Phase 6 live memory test (short-term, long-term, isolation; waits up to 5 min)
	.venv/bin/python scripts/memory_scenarios.py

ui: ## Run the Streamlit app on http://127.0.0.1:8501 (local only; each chat turn is BILLABLE, cents)
	scripts/run_ui.sh

eval: ## [BILLABLE, < $$1] Phase 8 evaluation: 52 cases x configs A/B/C + LLM judge (in-process, real AWS)
	.venv/bin/python scripts/run_eval.py
