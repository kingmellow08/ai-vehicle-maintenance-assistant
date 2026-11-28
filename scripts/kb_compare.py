#!/usr/bin/env python3
"""Score the managed KB on the same labelled questions as the 2a lab (hit@1, hit@k, MRR, unfiltered leak,
no-answer scores, guard sweep). Writes tests/evaluation/runs/kb-compare-<ts>.md"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from application.rag.config import REPO_ROOT, Settings
from application.rag.corpus import load_vehicles
from application.rag.kb import kb_filter
from scripts.kb_query import retrieve


def main() -> int:
    s = Settings()
    kb_id = os.environ["KNOWLEDGE_BASE_ID"]
    vehicles = load_vehicles(s)
    qs = yaml.safe_load((REPO_ROOT / "tests/evaluation/rag_questions.yaml").read_text())["questions"]
    k = 5
    h1 = hk = leaks = n = 0
    rr = 0.0
    correct_d, noans_d, lat, rows = [], [], [], []
    for q in qs:
        v = vehicles[q["vehicle"]]
        t = time.time()
        hits = retrieve(kb_id, s.region, q["question"], k, kb_filter(v))
        lat.append(time.time() - t)
        unf = retrieve(kb_id, s.region, q["question"], k, None)
        leaked = [h for h in unf if h.metadata["vehicle_id"] != q["vehicle"]]
        best = min((h.distance for h in hits), default=None)
        if q.get("expect_not_found"):
            noans_d.append(best)
            rows.append(f"| {q['id']} | (no answer expected) | best 1-score={best:.3f} | |")
            continue
        n += 1
        exp = q["expected"]
        rank = next(
            (i for i, h in enumerate(hits, 1) if h.metadata["doc_type"] == exp["doc_type"] and h.metadata["page_start"] in exp["pages"]),
            None,
        )
        h1 += rank == 1
        hk += rank is not None
        rr += 1 / rank if rank else 0
        leaks += bool(leaked)
        correct_d.append(hits[rank - 1].distance if rank else None)
        top = hits[0].citation if hits else "-"
        rows.append(
            f"| {q['id']} | rank={rank} | best 1-score={best:.3f} top={top} | leak={[h.metadata['vehicle_id'] for h in leaked][:3]} |"
        )
    out = [
        f"# Managed KB evaluation ({time.strftime('%Y-%m-%d %H:%M')}), KB {kb_id}, FIXED_SIZE 200/10%, top-k={k}",
        "",
        "| hit@1 | hit@k | MRR | unfiltered leak | p50 ms |",
        "|---|---|---|---|---|",
        f"| {h1 / n:.2f} | {hk / n:.2f} | {rr / n:.2f} | {leaks}/{n} | {sorted(lat)[len(lat) // 2] * 1000:.0f} |",
        "",
        "## Guard sweep on (1 - score): answerable dropped / no-answer kept",
        "",
        "| t | dropped | kept |",
        "|---|---|---|",
    ]
    for t in [0.25, 0.28, 0.3, 0.32, 0.33, 0.35, 0.4]:
        out.append(
            f"| {t:.2f} | {sum(1 for d in correct_d if d is not None and d > t)} | {sum(1 for d in noans_d if d is not None and d <= t)} |"
        )
    out += ["", "## Per question", "", "| id | result | best | notes |", "|---|---|---|---|", *rows]
    rep = "\n".join(out)
    path = REPO_ROOT / f"tests/evaluation/runs/kb-compare-{int(time.time())}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(rep)
    print(rep.split("## Per question")[0] + f"full report: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
