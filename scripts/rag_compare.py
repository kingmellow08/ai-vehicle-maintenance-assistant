#!/usr/bin/env python3
"""Compare chunking configs on a labelled question set. BILLABLE (< $0.01 per full run).

Metrics per config (filtered = production mode):
  hit@1 / hit@k   expected page appears in the first / any of top-k chunks
  MRR             mean reciprocal rank of the first correct chunk
  leak (unfilt.)  answerable queries where a wrong-vehicle chunk ranks in top-k with the filter OFF
  no-answer       for questions the manual can't answer: best distance vs threshold
Writes tests/evaluation/runs/rag-compare-<ts>.md
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from application.rag.aws_clients import S3VectorIndex, TitanEmbedder  # noqa: E402
from application.rag.config import CHUNK_CONFIGS, REPO_ROOT, Settings  # noqa: E402
from application.rag.corpus import load_vehicles  # noqa: E402
from application.rag.retrieval import guard, vehicle_filter  # noqa: E402

QUESTIONS = REPO_ROOT / "tests/evaluation/rag_questions.yaml"


def rank_of_correct(hits, q) -> int | None:
    exp = q["expected"]
    for rank, h in enumerate(hits, 1):
        m = h.metadata
        same_doc = m["vehicle_id"] == q["vehicle"] and m["doc_type"] == exp["doc_type"]
        if same_doc and any(m["page_start"] <= p <= m["page_end"] for p in exp["pages"]):
            return rank
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--top-k", type=int, default=5)
    args = ap.parse_args()
    s = Settings()
    vehicles = load_vehicles(s)
    qs = yaml.safe_load(QUESTIONS.read_text())["questions"]
    embedder = TitanEmbedder(s.embedding_model_id, s.embedding_dimensions, s.region)
    embeddings = embedder.embed_many([q["question"] for q in qs])
    vecs = {q["id"]: e.vector for q, e in zip(qs, embeddings, strict=True)}

    rows, details = [], []
    sweeps: dict[str, tuple[list[float | None], list[float | None]]] = {}
    for cfg in CHUNK_CONFIGS:
        idx = S3VectorIndex(s.vector_bucket, s.index_name(cfg), s.region)
        h1 = hk = leaks = n_ans = 0
        rr = 0.0
        lat: list[float] = []
        noans: list[tuple[str, float | None, bool]] = []
        correct_d: list[float | None] = []
        for q in qs:
            v = vehicles[q["vehicle"]]
            t = time.time()
            hits = idx.query(vecs[q["id"]], args.top_k, vehicle_filter(v))
            lat.append(time.time() - t)
            unfiltered = idx.query(vecs[q["id"]], args.top_k, None)
            leaked = [h for h in unfiltered if h.metadata["vehicle_id"] != q["vehicle"]]
            g = guard(hits, v, s.max_distance)
            best = min((h.distance for h in hits), default=None)
            if q.get("expect_not_found"):
                noans.append((q["id"], best, not g.found))
                details.append(f"| {cfg} | {q['id']} | (no answer expected) | best d={best:.3f} | guard found={g.found} |")
                continue
            n_ans += 1
            r = rank_of_correct(hits, q)
            correct_d.append(hits[r - 1].distance if r else None)
            h1 += r == 1
            hk += r is not None
            rr += 1 / r if r else 0
            leaks += bool(leaked)
            top = hits[0].citation if hits else "-"
            leak_ids = [h.metadata["vehicle_id"] for h in leaked][:3]
            details.append(f"| {cfg} | {q['id']} | rank={r} | best d={best:.3f} top={top} | unfiltered leak={leak_ids} |")
        rows.append((cfg, h1 / n_ans, hk / n_ans, rr / n_ans, leaks, n_ans, sorted(lat)[len(lat) // 2] * 1000, noans))
        sweeps[cfg] = (correct_d, [best for _, best, _ in noans])

    out = [
        f"# RAG chunking comparison ({time.strftime('%Y-%m-%d %H:%M')})",
        "",
        f"top-k={args.top_k}, guard max_distance={s.max_distance}, embedding={s.embedding_model_id} ({s.embedding_dimensions}-d)",
        "",
        "| config | hit@1 | hit@k | MRR | queries leaking another vehicle when UNFILTERED | p50 query ms |",
        "|---|---|---|---|---|---|",
    ]
    for cfg, a, b, c, lk, n, p50, _ in rows:
        out.append(f"| {cfg} | {a:.2f} | {b:.2f} | {c:.2f} | {lk}/{n} | {p50:.0f} |")
    out += [
        "",
        "## No-answer questions (best distance among filtered hits; guard should find nothing)",
        "",
        "| config | question | best distance | correctly 'not found' |",
        "|---|---|---|---|",
    ]
    for cfg, *_, noans in rows:
        for qid, best, ok in noans:
            out.append(f"| {cfg} | {qid} | {best:.3f} | {'yes' if ok else 'NO'} |")
    thresholds = [0.55, 0.60, 0.65, 0.70, 0.75]
    out += [
        "",
        "## Guard threshold sweep (filtered)",
        "",
        "Wrongly dropped = answerable questions whose correct chunk was retrieved but is farther than the threshold.",
        "Wrongly kept = no-answer questions whose best hit is closer than the threshold (the LLM must then refuse).",
        "",
        "| config | " + " | ".join(f"t={t:.2f} dropped / kept" for t in thresholds) + " |",
        "|---|" + "---|" * len(thresholds),
    ]
    for cfg, (cd, nd) in sweeps.items():
        cells = []
        for t in thresholds:
            dropped = sum(1 for d in cd if d is not None and d > t)
            kept = sum(1 for d in nd if d is not None and d <= t)
            cells.append(f"{dropped} / {kept}")
        out.append(f"| {cfg} | " + " | ".join(cells) + " |")
    out += ["", "## Per-question detail", "", "| config | id | result | best | notes |", "|---|---|---|---|---|", *details]
    report = "\n".join(out)
    runs = REPO_ROOT / "tests/evaluation/runs"
    runs.mkdir(parents=True, exist_ok=True)
    path = runs / f"rag-compare-{int(time.time())}.md"
    path.write_text(report)
    print(report.split("## Per-question detail")[0])
    print(f"full report: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
