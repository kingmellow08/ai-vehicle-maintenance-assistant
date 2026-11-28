#!/usr/bin/env bash
# Phase 6: push memory-enabled agent image -> guarded apply (Memory + strategies + IAM + runtime) -> live memory test.
# Wrap with: systemd-inhibit --what=sleep:idle:handle-lid-switch ...
set -uo pipefail
cd "$(dirname "$0")/.."
LOG=tests/evaluation/runs/phase6-$(date +%Y%m%d-%H%M%S).log
mkdir -p tests/evaluation/runs
TF=infrastructure/environments/dev
EXPECTED_PLAN="${EXPECTED_PLAN:-Plan: 4 to add, 1 to change, 0 to destroy.}"
PY=.venv/bin/python
step() { echo -e "\n===== $* ($(date +%T)) =====" | tee -a "$LOG"; }
wait_for_network() {
  for _ in $(seq 1 120); do getent hosts api.ecr.us-east-1.amazonaws.com >/dev/null && return 0; sleep 15; done
  echo "network still down after 30 min" | tee -a "$LOG"; return 1
}

step "1/4 build + push linux/arm64 image (memory-enabled)"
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
s = re.sub(r"^agent_image_tag\s*=.*$", line, s, flags=re.M) if re.search(r"^agent_image_tag\s*=", s, flags=re.M) else s.rstrip() + "\n" + line + "\n"
p.write_text(s)
PYEOF
terraform fmt "$TF/terraform.tfvars" >/dev/null
grep -n agent_image_tag "$TF/terraform.tfvars" | tee -a "$LOG"

step "3/4 terraform plan (guard: $EXPECTED_PLAN) + apply"
terraform -chdir=$TF plan -input=false -no-color -out=tfplan >"$LOG.plan" 2>&1
grep -E '^  # |Plan:' "$LOG.plan" | tee -a "$LOG"
if ! grep -qF "$EXPECTED_PLAN" "$LOG.plan"; then
  step "UNEXPECTED PLAN, not applying (see $LOG.plan)"; exit 1
fi
terraform -chdir=$TF apply -input=false -no-color tfplan 2>&1 | grep -E 'Creation complete|Modifications complete|Error|error|Apply complete' | tee -a "$LOG"
sleep 30  # let the new runtime version become active

step "4/4 live memory scenarios"
wait_for_network && { $PY scripts/memory_scenarios.py >>"$LOG" 2>&1 || echo "memory scenarios failed" | tee -a "$LOG"; }
step "DONE"
