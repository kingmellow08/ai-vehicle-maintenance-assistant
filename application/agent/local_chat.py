"""Run the agent locally (no AgentCore): python -m application.agent.local_chat --vehicle toyota-camry-2020"""

from __future__ import annotations

import argparse
import json

from application.agent.runtime import handle
from application.services.actions import ActionRejected, execute_action
from application.services.repositories import Repositories


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", default="user-alice")
    ap.add_argument("--vehicle", required=True, help="DynamoDB vehicle_id, e.g. veh-alice-camry (seed data)")
    ap.add_argument("--prompt", help="single question; omit for an interactive loop")
    args = ap.parse_args()
    prompts = [args.prompt] if args.prompt else iter(lambda: input("\nyou> "), "")
    for p in prompts:
        out = handle({"prompt": p, "user_id": args.user, "vehicle_id": args.vehicle}, session_id="local")
        meta = f"tools={out.get('tool_calls')} usage={out.get('usage')} latency={out.get('latency_ms')} ms"
        print(f"\nagent> {out.get('answer', out)}\n\n[{meta}]")
        if out.get("status") != "success":
            print(json.dumps(out, indent=2))
        # Simulates the app's Confirm button: the *server* (not the model) executes after a human yes.
        for act in out.get("pending_actions", []):
            if input(f"\nCONFIRM? {act['summary']} [y/N] ").strip().lower() == "y":
                try:
                    print("  ->", execute_action(Repositories(), args.user, act["action_id"]))
                except ActionRejected as e:
                    print("  -> rejected:", e)
            else:
                print("  -> not saved")


if __name__ == "__main__":
    main()
