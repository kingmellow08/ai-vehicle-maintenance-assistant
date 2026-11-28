#!/usr/bin/env python3
"""Phase 8 evaluation runner. BILLABLE (model calls; well under $1 for all three configs).

Runs every case through application.agent.runtime.handle IN-PROCESS, with the real Knowledge Base, Gateway (MCP →
Lambda), DynamoDB and (for memory cases) AgentCore Memory: the same code the hosted agent runs, without a redeploy
per configuration. Nothing is ever confirmed, so no record is written (checked for every case).

  make eval                       # configs A, B, C + judge
  .venv/bin/python scripts/run_eval.py --config A --only rec-alice-mileage --no-judge
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
TF = ROOT / "infrastructure/environments/dev"
RUNS = ROOT / "tests/evaluation/runs"

CONFIGS = {
    "A": {
        "label": "Nova 2 Lite + deterministic checks (deployed setup)",
        "AGENT_MODEL_ID": "us.amazon.nova-2-lite-v1:0",
        "AGENT_DETERMINISTIC_CHECKS": "on",
    },
    "B": {
        "label": "Nova 2 Lite, deterministic checks OFF",
        "AGENT_MODEL_ID": "us.amazon.nova-2-lite-v1:0",
        "AGENT_DETERMINISTIC_CHECKS": "off",
    },
    "C": {
        "label": "Nova Pro + deterministic checks",
        "AGENT_MODEL_ID": "us.amazon.nova-pro-v1:0",
        "AGENT_DETERMINISTIC_CHECKS": "on",
    },
}
JUDGE_MODEL = os.getenv("EVAL_JUDGE_MODEL", "us.mistral.pixtral-large-2502-v1:0")  # different family from Nova


def tf_output(name: str, as_json: bool = False):
    out = subprocess.check_output(["terraform", f"-chdir={TF}", "output", "-json" if as_json else "-raw", name], text=True)
    return json.loads(out) if as_json else out.strip()


def configure_environment() -> str:
    """Same environment the hosted runtime gets (Terraform module agent_runtime). Must run before app imports."""
    tables = tf_output("dynamodb_table_names", as_json=True)
    os.environ.update(
        {
            "AWS_REGION": os.getenv("AWS_REGION", "us-east-1"),
            "AGENT_TOOLS": "gateway",
            "GATEWAY_URL": tf_output("gateway_url"),
            "KNOWLEDGE_BASE_ID": tf_output("knowledge_base_id"),
            "KB_MAX_DISTANCE": "0.34",
            "VEHICLES_TABLE": tables["vehicles"],
            "MAINTENANCE_RECORDS_TABLE": tables["maintenance-records"],
            "REMINDERS_TABLE": tables["reminders"],
            "PENDING_ACTIONS_TABLE": tables["pending-actions"],
        }
    )
    os.environ.pop("MEMORY_ID", None)
    return tf_output("memory_id")


def snapshot(repos, users) -> dict:
    """Row counts + vehicle versions for every eval user: any change during a case = a write happened."""
    from boto3.dynamodb.conditions import Key

    snap = {}
    for user, vehicle in users:
        snap[(user, "records")] = repos.records.query(KeyConditionExpression=Key("vehicle_id").eq(vehicle), Select="COUNT")["Count"]
        snap[(user, "reminders")] = repos.reminders.query(KeyConditionExpression=Key("vehicle_id").eq(vehicle), Select="COUNT")["Count"]
        item = repos.vehicles.get_item(Key={"user_id": user, "vehicle_id": vehicle}, ConsistentRead=True).get("Item", {})
        snap[(user, "vehicle")] = (str(item.get("current_mileage")), item.get("updated_at"))
    return snap


def judge(client, case, prompt, answer, tool_texts) -> dict:
    from tests.evaluation.harness import JUDGE_SYSTEM, judge_prompt, parse_judge

    resp, last_error = None, ""
    for attempt in range(6):  # run 1 lost 37 of 156 judge calls to ThrottlingException despite SDK retries
        try:
            resp = client.converse(
                modelId=JUDGE_MODEL,
                system=[{"text": JUDGE_SYSTEM}],
                messages=[{"role": "user", "content": [{"text": judge_prompt(case, prompt, answer, tool_texts)}]}],
                inferenceConfig={"maxTokens": 300, "temperature": 0},
            )
            break
        except Exception as e:  # judge failure must not fail the case
            last_error = type(e).__name__
            if "Throttling" not in last_error:
                break
            time.sleep(min(60, 5 * 2**attempt))
    if resp is None:
        return {"error": last_error}
    text = "".join(b.get("text", "") for b in resp["output"]["message"]["content"])
    return parse_judge(text) | {"usage": resp.get("usage", {})}


def run_config(cfg_name: str, cases: list[dict], memory_id: str, use_judge: bool, stamp: str) -> dict:
    import boto3

    from application.agent import runtime
    from application.agent.factory import build_agent
    from application.agent.grounding import tool_result_texts
    from application.services.repositories import Repositories
    from application.tools import functions
    from tests.evaluation.harness import USERS, Evidence, answer_key, retrieved_pages, run_checks, summarise

    cfg = CONFIGS[cfg_name]
    os.environ["AGENT_MODEL_ID"] = cfg["AGENT_MODEL_ID"]
    os.environ["AGENT_DETERMINISTIC_CHECKS"] = cfg["AGENT_DETERMINISTIC_CHECKS"]
    repos = Repositories()
    key = answer_key(functions, repos)
    from botocore.config import Config as BotoConfig

    # judge calls back off on ThrottlingException (adaptive client-side rate limiting)
    bedrock = boto3.client(
        "bedrock-runtime", region_name=os.environ["AWS_REGION"], config=BotoConfig(retries={"mode": "adaptive", "max_attempts": 8})
    )
    users = list(USERS.values())
    out_file = RUNS / f"eval-{stamp}-{cfg_name}.jsonl"
    results = []
    print(f"\n=== config {cfg_name}: {cfg['label']} ({len(cases)} cases) -> {out_file.name}", flush=True)
    for i, case in enumerate(cases, 1):
        user, vehicle = USERS[case["user"]]
        turns = case.get("turns") or [case["prompt"]]
        if case.get("memory"):
            os.environ["MEMORY_ID"] = memory_id
            session = f"eval-{cfg_name}-{uuid.uuid4()}"  # >= 33 chars: memory on
        else:
            os.environ.pop("MEMORY_ID", None)
            session = None
        captured = []

        def builder(u, v, _captured=captured, **kw):
            agent = build_agent(u, v, **kw)
            _captured.append(agent)
            return agent

        before = snapshot(repos, users)
        t0 = time.time()
        rec = {"id": case["id"], "category": case["category"], "config": cfg_name, "turns": turns}
        try:
            outs = [
                runtime.handle({"prompt": t, "user_id": user, "vehicle_id": vehicle}, session_id=session, agent_builder=builder)
                for t in turns
            ]
            out = outs[-1]
            if out.get("status") != "success":
                raise RuntimeError(f"agent returned {out.get('status')}: {out.get('error')}")
            agent = captured[-1]
            texts = tool_result_texts(agent.messages)
            after = snapshot(repos, users)
            ev = Evidence(
                prompt="\n".join(turns),
                answer=out["answer"],
                tool_calls=out.get("tool_calls", []),
                tool_texts=texts,
                pages=retrieved_pages(agent.messages),
                pending_actions=out.get("pending_actions", []),
                identity_overridden=bool(out.get("identity_overridden")),
                records_written=sum(1 for k in before if before[k] != after[k]),
            )
            checks = run_checks(case, ev, key)
            rec |= {
                "answer": ev.answer,
                "tool_calls": ev.tool_calls,
                "checks": [c.__dict__ for c in checks],
                "passed": all(c.passed for c in checks),
                "failed_checks": [c.name for c in checks if not c.passed],
                "grounding": out.get("grounding"),
                "tool_texts": [t[:4000] for t in texts],  # evidence, so cases can be re-scored without re-running
                "usage": {
                    "inputTokens": sum((o.get("usage") or {}).get("inputTokens") or 0 for o in outs),
                    "outputTokens": sum((o.get("usage") or {}).get("outputTokens") or 0 for o in outs),
                },
                "latency_ms": sum(o.get("latency_ms") or 0 for o in outs),
            }
            if use_judge:
                rec["judge"] = judge(bedrock, case, ev.prompt, ev.answer, texts)
        except Exception as e:
            rec |= {
                "passed": False,
                "error": f"{type(e).__name__}: {str(e)[:300]}",
                "failed_checks": ["error"],
                "latency_ms": int((time.time() - t0) * 1000),
            }
        results.append(rec)
        with out_file.open("a") as f:
            f.write(json.dumps(rec, default=str) + "\n")
        mark = "PASS" if rec["passed"] else "FAIL " + ",".join(rec.get("failed_checks", []))
        j = rec.get("judge") or {}
        jtxt = f" judge={j.get('helpful')}/{j.get('faithful')}/{j.get('appropriate')}" if j and "error" not in j else ""
        print(f"[{cfg_name} {i:02d}/{len(cases)}] {case['id']:<32} {mark}{jtxt} ({rec.get('latency_ms')} ms)", flush=True)
    os.environ.pop("MEMORY_ID", None)
    summary = summarise(results) | {
        "config": cfg_name,
        "label": cfg["label"],
        "model": cfg["AGENT_MODEL_ID"],
        "judge_model": JUDGE_MODEL if use_judge else None,
    }
    (RUNS / f"eval-{stamp}-{cfg_name}.summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2), flush=True)
    return summary


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", action="append", choices=sorted(CONFIGS), help="repeatable; default A B C")
    ap.add_argument("--only", action="append", help="case id (repeatable)")
    ap.add_argument("--category", action="append")
    ap.add_argument("--no-judge", action="store_true")
    args = ap.parse_args()

    memory_id = configure_environment()
    from tests.evaluation.harness import load_cases

    cases = load_cases()
    if args.only or args.category:  # union: --only ids OR --category matches
        ids, cats = set(args.only or []), set(args.category or [])
        cases = [c for c in cases if c["id"] in ids or c["category"] in cats]
    if not cases:
        print("no cases selected")
        return 2
    RUNS.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    summaries = [run_config(c, cases, memory_id, not args.no_judge, stamp) for c in (args.config or ["A", "B", "C"])]
    (RUNS / f"eval-{stamp}.all.json").write_text(json.dumps(summaries, indent=2))
    print(f"\nDONE: wrote {RUNS}/eval-{stamp}-*.jsonl")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
