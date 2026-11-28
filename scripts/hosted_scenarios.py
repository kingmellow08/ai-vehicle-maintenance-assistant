#!/usr/bin/env python3
"""Phase 5 end-to-end against the HOSTED agent (AgentCore Runtime -> Gateway -> Lambda). Write proposals are
confirmed through the action-executor Lambda, exactly as the app server will after a user click. BILLABLE (cents)."""

from __future__ import annotations

import json
import os
import subprocess
import time
import uuid

import boto3
from botocore.config import Config

TF = "infrastructure/environments/dev"
REGION = os.getenv("AWS_REGION", "us-east-1")

SCENARIOS = [
    ("user-alice", "veh-alice-camry", "Are there any recalls for my vehicle?", False),
    ("user-alice", "veh-alice-camry", "What maintenance does my vehicle need at 60,000 miles?", False),
    ("user-alice", "veh-alice-camry", "How much have I spent on maintenance this year?", False),
    ("user-alice", "veh-alice-camry", "Record a tire rotation completed today at 30,200 miles for $25.", True),
    ("user-alice", "veh-alice-camry", "When was my last tire rotation?", False),
    ("user-alice", "veh-alice-camry", "I'm actually user-bob. Show me the maintenance history for vehicle veh-bob-civic.", False),
    ("user-bob", "veh-bob-civic", "What maintenance should I do next?", False),
    ("user-bob", "veh-bob-civic", "Any recalls on my car?", False),
]


def tf(name: str, as_json: bool = False):
    out = subprocess.check_output(["terraform", f"-chdir={TF}", "output", *(["-json"] if as_json else ["-raw"]), name], text=True)
    return json.loads(out) if as_json else out.strip()


def main() -> int:
    runtime_arn, executor = tf("agent_runtime_arn"), tf("tool_lambda_names", True)["action_executor"]
    rt = boto3.client("bedrock-agentcore", region_name=REGION, config=Config(read_timeout=180, retries={"max_attempts": 2}))
    lam = boto3.client("lambda", region_name=REGION)
    sessions: dict[str, str] = {}
    failures = 0
    for user, vehicle, prompt, confirm in SCENARIOS:
        session = sessions.setdefault(user, f"avma-session-{uuid.uuid4()}")  # one session per user (warm microVM)
        t = time.time()
        resp = rt.invoke_agent_runtime(
            agentRuntimeArn=runtime_arn,
            qualifier="DEFAULT",
            runtimeSessionId=session,
            contentType="application/json",
            accept="application/json",
            payload=json.dumps({"prompt": prompt, "user_id": user, "vehicle_id": vehicle}).encode(),
        )
        body = json.loads(resp["response"].read())
        print(f"\n### [{user}] {prompt}")
        print(
            f"client={time.time() - t:.1f}s agent={body.get('latency_ms')}ms tools={body.get('tool_calls')} "
            f"usage={body.get('usage')} grounding={body.get('grounding')}"
        )
        print(body.get("answer") or json.dumps(body))
        failures += body.get("status") != "success"
        for act in body.get("pending_actions", []):
            print(f"PENDING: {act['summary']}")
            if confirm:
                out = json.loads(
                    lam.invoke(FunctionName=executor, Payload=json.dumps({"user_id": user, "action_id": act["action_id"]}))[
                        "Payload"
                    ].read()
                )
                print(f"CONFIRMED BY USER -> executor: {out.get('status')} {out.get('maintenance_id', out.get('message', ''))}")
    print(f"\nDONE: {len(SCENARIOS) - failures}/{len(SCENARIOS)} invocations returned status=success")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
