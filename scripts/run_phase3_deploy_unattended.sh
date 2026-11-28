#!/usr/bin/env bash
# Phase 3 unattended deploy: push arm64 image -> set agent_image_tag -> apply runtime (guarded) -> invoke tests.
# Wrap with: systemd-inhibit --what=sleep:idle:handle-lid-switch ...
set -uo pipefail
cd "$(dirname "$0")/.."
LOG=tests/evaluation/runs/phase3-deploy-$(date +%Y%m%d-%H%M%S).log
mkdir -p tests/evaluation/runs
TF=infrastructure/environments/dev
PY=.venv/bin/python
step() { echo -e "\n===== $* ($(date +%T)) =====" | tee -a "$LOG"; }
wait_for_network() {
  for _ in $(seq 1 120); do getent hosts api.ecr.us-east-1.amazonaws.com >/dev/null && return 0; sleep 15; done
  echo "network still down after 30 min" | tee -a "$LOG"; return 1
}

step "1/4 build + push linux/arm64 image"
TAG=""
for attempt in $(seq 1 5); do
  wait_for_network || break
  if out=$(scripts/build_push_agent.sh 2>&1); then
    echo "$out" >>"$LOG"; TAG=$(echo "$out" | sed -n 's/^AGENT_IMAGE_TAG=//p'); break
  fi
  echo "$out" | tail -5 >>"$LOG"; echo "push attempt $attempt failed; retrying in 30s" | tee -a "$LOG"; sleep 30
done
[[ -n "$TAG" ]] || { step "PUSH FAILED, stopping"; exit 1; }
echo "image tag: $TAG" | tee -a "$LOG"

step "2/4 set agent_image_tag in terraform.tfvars"
$PY - "$TAG" <<'PYEOF'
import pathlib, re, sys
p = pathlib.Path("infrastructure/environments/dev/terraform.tfvars")
s = p.read_text()
line = f'agent_image_tag = "{sys.argv[1]}"'
s = re.sub(r'^agent_image_tag\s*=.*$', line, s, flags=re.M) if re.search(r'^agent_image_tag\s*=', s, flags=re.M) else s.rstrip() + "\n\n" + line + "\n"
p.write_text(s)
PYEOF
grep -n agent_image_tag "$TF/terraform.tfvars" | tee -a "$LOG"

step "3/4 terraform plan (guard: expect exactly runtime + log group) + apply"
terraform -chdir=$TF plan -input=false -no-color -out=tfplan >"$LOG.plan" 2>&1
grep -E '^  # |Plan:' "$LOG.plan" | tee -a "$LOG"
if ! grep -q 'Plan: 2 to add, 0 to change, 0 to destroy.' "$LOG.plan"; then
  step "UNEXPECTED PLAN, not applying (see $LOG.plan)"; exit 1
fi
terraform -chdir=$TF apply -input=false -no-color tfplan 2>&1 | grep -E 'Creation complete|Error|error|Apply complete' | tee -a "$LOG"
ARN=$(terraform -chdir=$TF output -raw agent_runtime_arn)
[[ "$ARN" == arn:* ]] || { step "RUNTIME NOT CREATED, stopping"; exit 1; }
echo "runtime: $ARN" | sed -E 's/[0-9]{12}/<ACCOUNT_ID>/g' | tee -a "$LOG"

step "4/4 invoke hosted agent"
SESSION="avma-session-$(cat /proc/sys/kernel/random/uuid)"
inv() { echo -e "\n----- $* -----" >>"$LOG"; AGENT_RUNTIME_ARN=$ARN $PY scripts/invoke_agent.py "$@" >>"$LOG" 2>&1 || echo "invoke failed: $*" | tee -a "$LOG"; }
inv --vehicle toyota-camry-2020 --prompt "How much oil does my engine take with a new filter?" --session "$SESSION"
inv --vehicle toyota-camry-2020 --prompt "What does the red brake warning light mean?" --session "$SESSION"
inv --vehicle honda-civic-2020 --prompt "What octane fuel should I use?"
inv --vehicle toyota-camry-2020 --prompt "When should I replace the timing belt?"
inv --vehicle toyota-camry-2020 --user "Alice; DROP TABLE" --prompt "hi"

step "runtime log sample (shape only)"
sleep 20
LG=$(terraform -chdir=$TF output -raw agent_runtime_log_group)
aws logs filter-log-events --log-group-name "$LG" --filter-pattern '"invocation ok"' --max-items 10 \
  --query 'events[].message' --output text 2>&1 | tail -10 >>"$LOG"
step "DONE"
