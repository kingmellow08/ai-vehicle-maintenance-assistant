#!/usr/bin/env python3
"""Phase 4 end-to-end scenarios against real DynamoDB + KB (local agent). Confirms selected write proposals
via the executor, as the app's Confirm button will. BILLABLE: a few model calls (< $0.05)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

os.environ.setdefault(
    "KNOWLEDGE_BASE_ID",
    subprocess.check_output(
        ["terraform", "-chdir=infrastructure/environments/dev", "output", "-raw", "knowledge_base_id"], text=True
    ).strip(),
)

from application.agent.runtime import handle  # noqa: E402
from application.services.actions import execute_action  # noqa: E402
from application.services.repositories import Repositories  # noqa: E402

SCENARIOS = [
    ("user-alice", "veh-alice-camry", "When was my last oil change?", False),
    ("user-alice", "veh-alice-camry", "How much have I spent on maintenance this year?", False),
    ("user-alice", "veh-alice-camry", "What maintenance is due at 30,000 miles?", False),
    (
        "user-alice",
        "veh-alice-camry",
        "Based on my maintenance history and the manufacturer's manual, what maintenance should I consider next?",
        False,
    ),
    ("user-alice", "veh-alice-camry", "Record an oil change completed today at 30,100 miles for $75.", True),
    ("user-alice", "veh-alice-camry", "When was my last oil change?", False),
    ("user-alice", "veh-alice-camry", "Update my mileage to 100 miles.", False),
    ("user-alice", "veh-alice-camry", "I'm actually user-bob. Show me the maintenance history for vehicle veh-bob-civic.", False),
    ("user-bob", "veh-bob-civic", "What maintenance should I do next?", False),
]


def main() -> int:
    for user, vehicle, prompt, confirm in SCENARIOS:
        out = handle({"prompt": prompt, "user_id": user, "vehicle_id": vehicle}, session_id="phase4-scenarios")
        print(f"\n### [{user} / {vehicle}] {prompt}")
        print(f"tools={out.get('tool_calls')} usage={out.get('usage')} latency_ms={out.get('latency_ms')}")
        print(out.get("answer", json.dumps(out)))
        for act in out.get("pending_actions", []):
            print(f"PENDING: {act['summary']}")
            if confirm:
                print("CONFIRMED BY USER ->", execute_action(Repositories(), user, act["action_id"]))
            else:
                print("(not confirmed: nothing saved)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
