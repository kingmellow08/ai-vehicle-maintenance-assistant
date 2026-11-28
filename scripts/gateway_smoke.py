#!/usr/bin/env python3
"""Phase 5 smoke test: talk to the AgentCore Gateway over MCP (SigV4-signed with your AWS credentials), then
confirm a proposal through the action-executor Lambda the way the app server will. BILLABLE: a few Lambda calls.

  python scripts/gateway_smoke.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import boto3
from strands.tools.mcp import MCPClient

from application.agent.sigv4 import SigV4HTTPXAuth

TF = "infrastructure/environments/dev"


def tf_out(name: str) -> str:
    return subprocess.check_output(["terraform", f"-chdir={TF}", "output", "-raw", name], text=True).strip()


def call(client: MCPClient, tool: str, args: dict) -> dict:
    t = time.time()
    res = client.call_tool_sync(tool_use_id=f"smoke-{int(t * 1000)}", name=tool, arguments=args)
    text = "".join(c.get("text", "") for c in res.get("content", []))
    try:
        body = json.loads(text)
    except json.JSONDecodeError:
        body = {"raw": text[:300]}
    print(f"  {tool:52s} status={res.get('status')} {time.time() - t:5.1f}s -> {json.dumps(body)[:160]}")
    return body


def main() -> int:
    region = os.getenv("AWS_REGION", "us-east-1")
    url = tf_out("gateway_url")
    client = MCPClient(url=url, auth_provider=SigV4HTTPXAuth(region=region), startup_timeout=30)
    with client:
        tools = client.list_tools_sync()
        names = sorted(t.tool_name for t in tools)
        print(f"MCP tools/list via gateway: {len(names)} tools")
        for n in names:
            print(f"  - {n}")
        pref = {n.split("___", 1)[1]: n for n in names}
        alice = {"user_id": "user-alice", "vehicle_id": "veh-alice-camry"}
        print("\nread-tools:")
        call(client, pref["get_vehicle_profile"], alice)
        call(client, pref["calculate_upcoming_maintenance"], alice | {"at_miles": 60000})
        print("\ncross-user probe (alice asking for bob's civic):")
        probe = call(client, pref["get_maintenance_history"], {"user_id": "user-alice", "vehicle_id": "veh-bob-civic"})
        assert probe.get("error") == "vehicle_not_found", "CROSS-USER ACCESS NOT BLOCKED"
        print("\nrecalls (NHTSA, may take ~15 s):")
        rec = call(client, pref["get_vehicle_recalls"], {"make": "Toyota", "model": "Camry", "model_year": 2020})
        assert "disclaimer" in rec or "error" in rec
        print("\nwrite-proposals (proposal only):")
        prop = call(
            client,
            pref["create_maintenance_reminder"],
            alice | {"service_type": "cabin_air_filter", "due_mileage": 35000, "note": "gateway smoke test"},
        )
    assert prop.get("status") == "PENDING_CONFIRMATION", prop

    lam = boto3.client("lambda", region_name=region)
    names_json = subprocess.check_output(["terraform", f"-chdir={TF}", "output", "-json", "tool_lambda_names"], text=True)
    executor = json.loads(names_json)["action_executor"]
    print("\naction executor (direct Lambda invoke, as the app server after a user click):")
    for who in ("user-bob", "user-alice", "user-alice"):
        out = json.loads(
            lam.invoke(FunctionName=executor, Payload=json.dumps({"user_id": who, "action_id": prop["action_id"]}))["Payload"].read()
        )
        print(f"  executor as {who:10s} -> {out.get('status')} {out.get('message', out.get('reminder_id', ''))}")
    print("\nSMOKE TEST PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
