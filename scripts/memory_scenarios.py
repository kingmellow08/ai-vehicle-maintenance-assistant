#!/usr/bin/env python3
"""Phase 6 live memory test against the HOSTED agent. BILLABLE (cents).

1. Short-term: two turns in one session; the second refers to the first.
2. Facts stay in DynamoDB: a mileage question in the same session must call a tool again.
3. Long-term: wait for asynchronous preference extraction, then ask in a NEW session.
4. Isolation: Bob (new session) must not get Alice's preference; namespaces are read directly to confirm.
"""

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
PREFERENCE = "Please keep your answers short. I always get my car serviced at Springfield Toyota."


def tf(name: str) -> str:
    return subprocess.check_output(["terraform", f"-chdir={TF}", "output", "-raw", name], text=True).strip()


RT = boto3.client("bedrock-agentcore", region_name=REGION, config=Config(read_timeout=180, retries={"max_attempts": 2}))


def ask(arn: str, session: str, user: str, vehicle: str, prompt: str) -> dict:
    t = time.time()
    resp = RT.invoke_agent_runtime(
        agentRuntimeArn=arn,
        qualifier="DEFAULT",
        runtimeSessionId=session,
        contentType="application/json",
        accept="application/json",
        payload=json.dumps({"prompt": prompt, "user_id": user, "vehicle_id": vehicle}).encode(),
    )
    body = json.loads(resp["response"].read())
    print(
        f"\n[{user} | session …{session[-8:]}] {prompt}\n  {time.time() - t:.1f}s tools={body.get('tool_calls')} "
        f"usage={body.get('usage')}\n  -> {(body.get('answer') or json.dumps(body))[:400]}"
    )
    return body


def records(memory_id: str, namespace: str) -> list[dict]:
    out = RT.list_memory_records(memoryId=memory_id, namespace=namespace, maxResults=20)
    return out.get("memoryRecordSummaries", [])


def main() -> int:
    arn, memory_id = tf("agent_runtime_arn"), tf("memory_id")
    a1, a2, b1 = (f"avma-session-{uuid.uuid4()}" for _ in range(3))

    print("=== 1. short-term memory (same session)")
    ask(arn, a1, "user-alice", "veh-alice-camry", PREFERENCE)
    ask(arn, a1, "user-alice", "veh-alice-camry", "Where did I just say I get my car serviced?")

    print("\n=== 2. facts come from tools, not memory (same session)")
    b = ask(arn, a1, "user-alice", "veh-alice-camry", "What's my current mileage?")
    print(f"  tool called for mileage: {any('get_vehicle_profile' in t for t in b.get('tool_calls', []))}")

    print("\n=== 3. long-term preference extraction (asynchronous): waiting for records…")
    ns_alice = "/users/user-alice/preferences"
    deadline = time.time() + 300
    while time.time() < deadline:
        recs = records(memory_id, ns_alice)
        if recs:
            break
        time.sleep(20)
    print(f"  alice preference records: {len(recs)}")
    for r in recs[:5]:
        print(f"   - {json.dumps(r.get('content', {}))[:200]}")
    ask(arn, a2, "user-alice", "veh-alice-camry", "Where do I usually get my car serviced?")

    print("\n=== 4. isolation (bob, new session)")
    ask(arn, b1, "user-bob", "veh-bob-civic", "Where do I usually get my car serviced?")
    print(f"  bob preference records: {len(records(memory_id, '/users/user-bob/preferences'))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
