#!/usr/bin/env python3
"""Invoke the agent hosted on AgentCore Runtime (SigV4 with your AWS credentials).

python scripts/invoke_agent.py --vehicle toyota-camry-2020 --prompt "What oil viscosity should I use?"
python scripts/invoke_agent.py ... --session <id>      # reuse a session (same microVM while it's warm)
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import time
import uuid

import boto3
from botocore.config import Config


def runtime_arn() -> str:
    if arn := os.getenv("AGENT_RUNTIME_ARN"):
        return arn
    return subprocess.check_output(
        ["terraform", "-chdir=infrastructure/environments/dev", "output", "-raw", "agent_runtime_arn"], text=True
    ).strip()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--vehicle", required=True)
    ap.add_argument("--prompt", required=True)
    ap.add_argument("--user", default="user-alice")
    ap.add_argument("--session", default=None, help=">= 33 chars; default: new UUID-based session")
    args = ap.parse_args()
    session = args.session or f"avma-session-{uuid.uuid4()}"  # 49 chars, satisfies the 33-char minimum
    client = boto3.client(
        "bedrock-agentcore",
        region_name=os.getenv("AWS_REGION", "us-east-1"),
        config=Config(read_timeout=180, retries={"mode": "standard", "max_attempts": 3}),
    )
    payload = {"prompt": args.prompt, "user_id": args.user, "vehicle_id": args.vehicle}
    t = time.time()
    resp = client.invoke_agent_runtime(
        agentRuntimeArn=runtime_arn(),
        qualifier="DEFAULT",
        runtimeSessionId=session,
        contentType="application/json",
        accept="application/json",
        payload=json.dumps(payload).encode(),
    )
    body = json.loads(resp["response"].read())
    meta = {
        "runtimeSessionId": resp.get("runtimeSessionId"),
        "statusCode": resp.get("statusCode"),
        "client_latency_ms": int((time.time() - t) * 1000),
        "traceId": resp.get("traceId"),
    }
    print(json.dumps({**meta, **body}, indent=2))
    return 0 if body.get("status") == "success" else 1


if __name__ == "__main__":
    raise SystemExit(main())
