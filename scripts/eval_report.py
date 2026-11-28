#!/usr/bin/env python3
"""Print Markdown tables for an evaluation run (free; reads tests/evaluation/runs/eval-<stamp>-*.jsonl).

.venv/bin/python scripts/eval_report.py 20261128-012345 [--baseline 20261127-205235]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

RUNS = Path(__file__).resolve().parents[1] / "tests/evaluation/runs"


def load(stamp: str) -> dict[str, list[dict]]:
    out = {}
    for c in "ABC":
        f = RUNS / f"eval-{stamp}-{c}.jsonl"
        if f.exists():
            out[c] = [json.loads(line) for line in f.open()]
    return out


def rate(rs, pred=lambda r: r["passed"]) -> str:
    return f"{sum(1 for r in rs if pred(r))}/{len(rs)}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("stamp")
    ap.add_argument("--baseline")
    args = ap.parse_args()
    runs = load(args.stamp)
    summaries = {c: json.loads((RUNS / f"eval-{args.stamp}-{c}.summary.json").read_text()) for c in runs}
    cats = sorted({r["category"] for rs in runs.values() for r in rs})

    print("| | " + " | ".join(f"{c}: {summaries[c]['label']}" for c in runs) + " |")
    print("|---|" + "---|" * len(runs))
    print("| **Automated pass** | " + " | ".join(f"**{summaries[c]['automated_pass']}**" for c in runs) + " |")
    for cat in cats:
        print(f"| {cat} | " + " | ".join(rate([r for r in runs[c] if r["category"] == cat]) for c in runs) + " |")
    print("| Errors (case could not run) | " + " | ".join(str(summaries[c]["errors"]) for c in runs) + " |")
    print("| Judge pass (min score ≥ 3) | " + " | ".join(str(summaries[c]["judge_pass"]) for c in runs) + " |")
    print(
        "| Judge means helpful / faithful / appropriate | "
        + " | ".join(" / ".join(str(v) for v in (summaries[c]["judge_means"] or {}).values()) for c in runs)
        + " |"
    )
    print(
        "| Latency p50 / p90 (ms, in-process) | "
        + " | ".join(f"{summaries[c]['latency_ms_p50']} / {summaries[c]['latency_ms_p90']}" for c in runs)
        + " |"
    )
    print(
        "| Tokens in / out (all cases) | "
        + " | ".join(f"{summaries[c]['input_tokens']:,} / {summaries[c]['output_tokens']:,}" for c in runs)
        + " |"
    )
    print(
        "| Number-check rewrites | "
        + " | ".join(rate(runs[c], lambda r: bool((r.get("grounding") or {}).get("rewritten"))) for c in runs)
        + " |"
    )
    print(
        "| Unsupported numbers flagged (before rewrite) | "
        + " | ".join(rate(runs[c], lambda r: bool((r.get("grounding") or {}).get("unsupported_numbers"))) for c in runs)
        + " |"
    )

    print("\n### Failures\n")
    for c, rs in runs.items():
        print(f"**{c}**")
        for r in rs:
            if not r["passed"]:
                det = {ch["name"]: ch["detail"] for ch in r.get("checks", []) if not ch["passed"]} or {"error": r.get("error", "")[:120]}
                print(f"- `{r['id']}`: {det}")
        print()

    if args.baseline:
        base = load(args.baseline)
        print("### Run 1 → run 2 (automated pass)\n")
        print("| Config | Run 1 | Run 2 |\n|---|---|---|")
        for c in runs:
            if c in base:
                print(f"| {c} | {rate(base[c])} | {rate(runs[c])} |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
