#!/usr/bin/env bash
# Phase 8: guarded infra apply (gateway rename + lambdas + monitoring) -> new agent image -> guarded runtime update
# -> evaluation A/B/C. Wrap with: systemd-inhibit --what=sleep:idle:handle-lid-switch ...
set -uo pipefail
cd "$(dirname "$0")/.."
LOG=tests/evaluation/runs/phase8-$(date +%Y%m%d-%H%M%S).log
mkdir -p tests/evaluation/runs
TF=infrastructure/environments/dev
PY=.venv/bin/python
step() { echo -e "\n===== $* ($(date +%T)) =====" | tee -a "$LOG"; }
guarded_apply() {  # $1 = exact expected plan summary line
  terraform -chdir=$TF plan -input=false -no-color -out=tfplan >"$LOG.plan" 2>&1
  grep -E '^  # |Plan:' "$LOG.plan" | tee -a "$LOG"
  if ! grep -qF "$1" "$LOG.plan"; then
    step "UNEXPECTED PLAN (wanted: $1), not applying (see $LOG.plan)"; exit 1
  fi
  local out
  out=$(terraform -chdir=$TF apply -input=false -no-color tfplan 2>&1)
  echo "$out" | grep -E 'complete|Error|error' | tee -a "$LOG"
  echo "$out" | grep -q "Apply complete" || { step "APPLY FAILED"; exit 1; }
}

step "1/5 infra: gateway target rename + lambda code + monitoring"
guarded_apply "Plan: 8 to add, 5 to change, 2 to destroy."

step "2/5 build + push linux/arm64 agent image"
TAG=""
for attempt in $(seq 1 5); do
  if out=$(scripts/build_push_agent.sh 2>&1); then
    echo "$out" >>"$LOG"; TAG=$(echo "$out" | sed -n 's/^AGENT_IMAGE_TAG=//p'); break
  fi
  echo "$out" | tail -5 >>"$LOG"; echo "push attempt $attempt failed; retrying in 30s" | tee -a "$LOG"; sleep 30
done
[[ -n "$TAG" ]] || { step "PUSH FAILED, stopping"; exit 1; }
echo "image tag: $TAG" | tee -a "$LOG"
$PY - "$TAG" <<'PYEOF'
import pathlib, re, sys
p = pathlib.Path("infrastructure/environments/dev/terraform.tfvars")
s = p.read_text()
s = re.sub(r"^agent_image_tag\s*=.*$", f'agent_image_tag = "{sys.argv[1]}"', s, flags=re.M)
p.write_text(s)
PYEOF
terraform fmt "$TF/terraform.tfvars" >/dev/null

step "3/5 runtime update to the new image"
guarded_apply "Plan: 0 to add, 1 to change, 0 to destroy."
sleep 30

step "4/5 Gateway check: tool names after rename"
$PY - <<'PYEOF' 2>&1 | tee -a "$LOG"
import subprocess, sys
sys.path.insert(0, ".")
import boto3
gw = subprocess.check_output(["terraform", "-chdir=infrastructure/environments/dev", "output", "-raw", "gateway_arn"], text=True).strip().split("/")[-1]
c = boto3.client("bedrock-agentcore-control", region_name="us-east-1")
print("targets:", sorted(t["name"] for t in c.list_gateway_targets(gatewayIdentifier=gw)["items"]))
PYEOF

step "5/5 evaluation A/B/C + judge"
$PY scripts/run_eval.py >>"$LOG" 2>&1 || echo "evaluation failed" | tee -a "$LOG"
grep -E '"automated_pass"|"judge_pass"|DONE' "$LOG" | tee -a "$LOG.summary"
step "DONE"
