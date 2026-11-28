#!/usr/bin/env bash
# Phase 7: start the Streamlit app on THIS machine only (127.0.0.1). Each chat turn invokes the hosted agent (cents).
# Config comes from Terraform outputs; identity is a local dev sign-in restricted to DEV_USERS (ADR-0006).
set -euo pipefail
cd "$(dirname "$0")/.."
TF=infrastructure/environments/dev
PY=.venv/bin/python

AGENT_RUNTIME_ARN="$(terraform -chdir="$TF" output -raw agent_runtime_arn)"
EXECUTOR_FUNCTION_NAME="$(terraform -chdir="$TF" output -json tool_lambda_names | "$PY" -c 'import json,sys; print(json.load(sys.stdin)["action_executor"])')"
TABLES_JSON="$(terraform -chdir="$TF" output -json dynamodb_table_names)"
read_table() { echo "$TABLES_JSON" | "$PY" -c "import json,sys; print(json.load(sys.stdin)['$1'])"; }

export AGENT_RUNTIME_ARN EXECUTOR_FUNCTION_NAME
export VEHICLES_TABLE="$(read_table vehicles)"
export MAINTENANCE_RECORDS_TABLE="$(read_table maintenance-records)"
export REMINDERS_TABLE="$(read_table reminders)"
export PENDING_ACTIONS_TABLE="$(read_table pending-actions)"
export DEV_USERS="${DEV_USERS:-user-alice,user-bob}"
export AWS_REGION="${AWS_REGION:-us-east-1}"

echo "Starting on http://127.0.0.1:${UI_PORT:-8501} (local only). Press Ctrl+C to stop."
exec "$PY" -m streamlit run application/frontend/app.py \
  --server.address 127.0.0.1 \
  --server.port "${UI_PORT:-8501}" \
  --server.headless true \
  --server.enableXsrfProtection true \
  --browser.gatherUsageStats false
