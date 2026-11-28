#!/usr/bin/env python3
"""Phase 2a ingestion: extract -> chunk -> (embed -> store).

python scripts/rag_ingest.py --dry-run            # free: chunk stats + cost estimate, no AWS calls
python scripts/rag_ingest.py --config fixed-200   # BILLABLE (cents): embed + PutVectors
python scripts/rag_ingest.py --config all
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from application.rag.chunking import chunk_document  # noqa: E402
from application.rag.config import CHUNK_CONFIGS, REPO_ROOT, Settings  # noqa: E402
from application.rag.corpus import load_documents  # noqa: E402
from application.rag.extract import extract  # noqa: E402
from application.rag.metadata import to_metadata, validate_metadata  # noqa: E402

TITAN_V2_USD_PER_1K_TOKENS = 0.00002  # AWS Price List, us-east-1, 2026-11-25
S3V_PUT_USD_PER_GB = 0.20
S3V_STORAGE_USD_PER_GB_MONTH = 0.06
CACHE = REPO_ROOT / "data/cache"
RUNS = REPO_ROOT / "tests/evaluation/runs"


def build_chunks(config_names: list[str]):
    docs = load_documents()
    pages = {d.path: extract(d.path, cache_dir=CACHE) for d in docs}
    return {name: [c for d in docs for c in chunk_document(pages[d.path], d, CHUNK_CONFIGS[name])] for name in config_names}


def stats(chunks) -> dict:
    sizes = [c.est_tokens for c in chunks]
    vec_bytes = sum(1024 * 4 + len(json.dumps(to_metadata(c)).encode()) for c in chunks)
    est_tokens = sum(sizes)
    return {
        "chunks": len(chunks),
        "est_tokens_total": est_tokens,
        "tokens_min_median_max": (min(sizes), int(statistics.median(sizes)), max(sizes)),
        "by_vehicle": dict(sorted(Counter(c.document.vehicle.vehicle_id for c in chunks).items())),
        "est_cost_embed_usd": round(est_tokens / 1000 * TITAN_V2_USD_PER_1K_TOKENS, 4),
        "est_cost_put_usd": round(vec_bytes / 1e9 * S3V_PUT_USD_PER_GB, 4),
        "est_storage_usd_month": round(vec_bytes / 1e9 * S3V_STORAGE_USD_PER_GB_MONTH, 5),
        "est_vector_mb": round(vec_bytes / 1e6, 1),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="all", help=f"one of {list(CHUNK_CONFIGS)} or 'all'")
    ap.add_argument("--dry-run", action="store_true", help="no AWS calls; print stats and cost estimate")
    args = ap.parse_args()
    names = list(CHUNK_CONFIGS) if args.config == "all" else [args.config]

    t0 = time.time()
    all_chunks = build_chunks(names)
    print(f"extraction+chunking: {time.time() - t0:.1f}s")
    for name, chunks in all_chunks.items():
        for c in chunks:
            validate_metadata(to_metadata(c))  # fail fast before any spend
        print(f"\n[{name}] {json.dumps(stats(chunks), indent=2)}")
        sample = next(c for c in chunks if c.document.vehicle.vehicle_id == "toyota-camry-2020" and "With filter" in c.text)
        print(
            f"  sample chunk (p.{sample.page_start}-{sample.page_end}, {sample.est_tokens} est. tokens, section={sample.section!r}):\n"
            + "\n".join("    | " + ln for ln in sample.text[:700].splitlines())
        )
    if args.dry_run:
        print("\nDRY RUN: no AWS calls made.")
        return 0

    from application.rag.aws_clients import EmbeddingCache, S3VectorIndex, TitanEmbedder

    s = Settings()
    embedder = TitanEmbedder(s.embedding_model_id, s.embedding_dimensions, s.region, s.embed_workers)
    cache = EmbeddingCache(CACHE / f"embeddings-{s.embedding_dimensions}.jsonl", s.embedding_model_id, s.embedding_dimensions)
    RUNS.mkdir(parents=True, exist_ok=True)
    for name, chunks in all_chunks.items():
        index = S3VectorIndex(s.vector_bucket, s.index_name(name), s.region)
        t0 = time.time()
        # Resume: only upload chunks whose key is not already in the index (keys embed a content hash).
        present = index.existing_keys()
        todo = [c for c in chunks if c.chunk_id not in present]
        print(f"[{name}] {len(chunks)} chunks, {len(chunks) - len(todo)} already stored, {len(todo)} to upload", flush=True)
        embs, newly_embedded = cache.embed_many(embedder, [c.text for c in todo])
        t_embed = time.time() - t0
        n = index.put([(c.chunk_id, e.vector, to_metadata(c)) for c, e in zip(todo, embs, strict=True)])
        actual_tokens = sum(e.input_tokens for e in embs)
        # Only newly embedded chunks cost money this run; cached ones were paid for earlier.
        report = {
            "config": name,
            "vectors_put": n,
            "already_stored": len(chunks) - len(todo),
            "titan_input_tokens": actual_tokens,
            "embed_cost_usd_full_corpus": round(actual_tokens / 1000 * TITAN_V2_USD_PER_1K_TOKENS, 4),
            "embed_seconds": round(t_embed, 1),
            "total_seconds": round(time.time() - t0, 1),
            "chars_per_token_observed": round(sum(len(c.text) for c in todo) / max(actual_tokens, 1), 2),
        }
        print(json.dumps(report))
        (RUNS / f"ingest-{name}-{int(time.time())}.json").write_text(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
