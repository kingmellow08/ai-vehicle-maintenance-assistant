#!/usr/bin/env python3
"""Phase 2a retrieval demo — shows every step. BILLABLE (fractions of a cent per query).

python scripts/rag_query.py --vehicle toyota-camry-2020 --question "How much oil does the engine take?"
python scripts/rag_query.py --vehicle toyota-camry-2020 --question "..." --no-filter     # show the wrong-vehicle risk
python scripts/rag_query.py --vehicle honda-civic-2020 --question "..." --generate       # + grounded answer (Haiku)
"""

from __future__ import annotations

import argparse
import sys
import textwrap
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from application.rag.aws_clients import ConverseLLM, S3VectorIndex, TitanEmbedder  # noqa: E402
from application.rag.config import CHUNK_CONFIGS, Settings  # noqa: E402
from application.rag.corpus import load_vehicles  # noqa: E402
from application.rag.generation import SYSTEM_PROMPT, build_user_prompt, citation_list  # noqa: E402
from application.rag.retrieval import guard, vehicle_filter  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--vehicle", required=True)
    ap.add_argument("--question", required=True)
    ap.add_argument("--config", default="fixed-200", choices=list(CHUNK_CONFIGS))
    ap.add_argument("--top-k", type=int, default=None)
    ap.add_argument("--max-distance", type=float, default=None)
    ap.add_argument("--no-filter", action="store_true", help="disable the metadata filter (demo only)")
    ap.add_argument("--generate", action="store_true", help="also generate a grounded answer")
    args = ap.parse_args()

    s = Settings()
    vehicle = load_vehicles(s)[args.vehicle]
    top_k = args.top_k or s.top_k
    max_d = args.max_distance if args.max_distance is not None else s.max_distance
    flt = None if args.no_filter else vehicle_filter(vehicle)

    print(f"1) QUESTION   {args.question!r}\n   VEHICLE    {vehicle.display_name} (trusted record, not parsed from the question)")
    t = time.time()
    emb = TitanEmbedder(s.embedding_model_id, s.embedding_dimensions, s.region).embed(args.question)
    print(f"2) EMBED      Titan V2 -> {len(emb.vector)}-d unit vector, {emb.input_tokens} tokens, {1000 * (time.time() - t):.0f} ms")
    print(f"3) FILTER     {flt if flt else 'NONE (unsafe demo mode)'}")
    t = time.time()
    hits = S3VectorIndex(s.vector_bucket, s.index_name(args.config), s.region).query(emb.vector, top_k, flt)
    print(
        f"4) TOP-{top_k}     index lab-{args.config}, {len(hits)} hits, {1000 * (time.time() - t):.0f} ms  (cosine distance: 0 = identical)"
    )
    for i, h in enumerate(hits, 1):
        m = h.metadata
        print(f"\n   #{i} distance={h.distance:.4f} similarity={h.similarity:.4f}  {h.citation}  synthetic={m.get('is_synthetic')}")
        print(f"      section: {m.get('section') or '-'} | key: {h.key}")
        print(textwrap.indent(textwrap.shorten(m.get("text", ""), 420, placeholder=" ..."), "      > "))

    res = guard(hits, vehicle, max_d)
    print(f"\n5) GUARD      kept {len(res.kept)}, dropped {len(res.dropped)} (max distance {max_d})")
    for h, why in res.dropped:
        print(f"      dropped {h.citation}: {why}")
    if not res.found:
        print("\n   => NO RELEVANT DOCUMENTATION. The assistant must say so instead of answering from model memory.")
    if args.generate:
        if not res.found:
            print("\n6) ANSWER     (skipped LLM call) I couldn't find this in the documentation for your vehicle.")
            return 0
        t = time.time()
        llm = ConverseLLM(s.generation_model_id, s.region)
        answer, usage = llm.generate(SYSTEM_PROMPT, build_user_prompt(args.question, vehicle, res.kept))
        tokens = f"{usage.get('inputTokens')} in / {usage.get('outputTokens')} out tokens"
        print(f"\n6) ANSWER     {s.generation_model_id}, {tokens}, {time.time() - t:.1f}s\n")
        print(textwrap.indent(answer.strip(), "   "))
        print("\n   Sources:\n" + "\n".join("   " + c for c in citation_list(res.kept)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
