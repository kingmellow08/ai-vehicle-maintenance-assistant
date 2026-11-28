#!/usr/bin/env bash
# Phase 5 stage 2: push gateway-mode agent image -> switch runtime to AGENT_TOOLS=gateway (guarded plan) -> hosted scenarios.
# Wrap with: systemd-inhibit --what=sleep:idle:handle-lid-switch ...
set -uo pipefail
cd "$(dirname "$0")/.."
LOG=tests/evaluation/runs/phase5-stage2-$(date +%Y%m%d-%H%M%S).log
mkdir -p tests/evaluation/runs
TF=infrastructure/environments/dev
PY=.venv/bin/python
step() { echo -e "\n===== $* ($(date +%T)) =====" | tee -a "$LOG"; }
wait_for_network() {
  for _ in $(seq 1 120); do getent hosts api.ecr.us-east-1.amazonaws.com >/dev/null && return 0; sleep 15; done
  echo "network still down after 30 min" | tee -a "$LOG"; return 1
}

step "1/4 build + push linux/arm64 image (gateway mode)"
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

step "2/4 set agent_image_tag + agent_tools_mode=gateway in terraform.tfvars"
$PY - "$TAG" <<'PYEOF'
import pathlib, re, sys
p = pathlib.Path("infrastructure/environments/dev/terraform.tfvars")
s = p.read_text()
for key, val in (("agent_image_tag", sys.argv[1]), ("agent_tools_mode", "gateway")):
    line = f'{key} = "{val}"'
    s = re.sub(rf"^{key}\s*=.*$", line, s, flags=re.M) if re.search(rf"^{key}\s*=", s, flags=re.M) else s.rstrip() + "\n" + line + "\n"
p.write_text(s)
PYEOF
grep -nE 'agent_image_tag|agent_tools_mode' "$TF/terraform.tfvars" | tee -a "$LOG"

step "3/4 terraform plan (guard: exactly the runtime update) + apply"
terraform -chdir=$TF plan -input=false -no-color -out=tfplan >"$LOG.plan" 2>&1
grep -E '^  # |Plan:' "$LOG.plan" | tee -a "$LOG"
if ! grep -q 'Plan: 0 to add, 1 to change, 0 to destroy.' "$LOG.plan" || ! grep -q 'agent_runtime\[0\].aws_bedrockagentcore_agent_runtime.this will be updated' "$LOG.plan"; then
  step "UNEXPECTED PLAN, not applying (see $LOG.plan)"; exit 1
fi
terraform -chdir=$TF apply -input=false -no-color tfplan 2>&1 | grep -E 'Modifications complete|Error|error|Apply complete' | tee -a "$LOG"
sleep 20  # let the new runtime version become active

step "4/4 hosted scenarios (Runtime -> Gateway -> Lambda; writes confirmed via executor Lambda)"
wait_for_network && { $PY scripts/hosted_scenarios.py >>"$LOG" 2>&1 || echo "some scenarios failed" | tee -a "$LOG"; }
step "DONE"
