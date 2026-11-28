#!/usr/bin/env bash
# Phase 2b unattended: upload + ingest -> evaluate -> demos. Wrap with systemd-inhibit (sleep blocked).
set -uo pipefail
cd "$(dirname "$0")/.."
LOG=tests/evaluation/runs/phase2b-unattended-$(date +%Y%m%d-%H%M%S).log
mkdir -p tests/evaluation/runs
TF=infrastructure/environments/dev
export DOCS_BUCKET=$(terraform -chdir=$TF output -raw docs_bucket_name)
export KNOWLEDGE_BASE_ID=$(terraform -chdir=$TF output -raw knowledge_base_id)
export KB_DATA_SOURCE_ID=$(terraform -chdir=$TF output -raw knowledge_base_data_source_id)
PY=.venv/bin/python
step() { echo -e "\n===== $* ($(date +%T)) =====" | tee -a "$LOG"; }
wait_for_network() {
  for _ in $(seq 1 120); do getent hosts s3.us-east-1.amazonaws.com >/dev/null && getent hosts bedrock-agent.us-east-1.amazonaws.com >/dev/null && return 0; sleep 15; done
  echo "network still down after 30 min" | tee -a "$LOG"; return 1
}

step "1/3 upload manuals + sidecars, run KB ingestion (skips unchanged uploads on retry)"
ok=0
for attempt in $(seq 1 6); do
  wait_for_network || break
  if $PY scripts/kb_sync.py >>"$LOG" 2>&1; then ok=1; break; fi
  echo "sync attempt $attempt failed; retrying in 30s" | tee -a "$LOG"; sleep 30
done
[[ $ok == 1 ]] || { step "KB SYNC FAILED, stopping"; exit 1; }

step "2/3 KB evaluation (same 18 questions as the 2a lab)"
wait_for_network && { $PY scripts/kb_compare.py >>"$LOG" 2>&1 || echo "kb_compare failed" | tee -a "$LOG"; }

step "3/3 demos (Nova 2 Lite, temporary fallback)"
demo() { echo -e "\n----- $* -----" >>"$LOG"; $PY scripts/kb_query.py "$@" >>"$LOG" 2>&1 || echo "demo failed: $*" >>"$LOG"; }
demo --vehicle toyota-camry-2020 --question "How much oil does the engine take with a new filter?" --generate
demo --vehicle toyota-camry-2020 --question "How much oil does the engine take with a new filter?" --no-filter
demo --vehicle honda-civic-2020  --question "What does Maintenance Minder code B mean?" --generate
demo --vehicle toyota-camry-2020 --question "What maintenance is due at 30,000 miles?" --generate
demo --vehicle toyota-camry-2020 --question "When should I replace the timing belt?" --generate
step "DONE"
