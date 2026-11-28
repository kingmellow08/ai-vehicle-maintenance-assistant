#!/usr/bin/env python3
"""Phase 2b retrieval demo against the managed Knowledge Base (Retrieve API), same guard/prompt as 2a.

python scripts/kb_query.py --vehicle toyota-camry-2020 --question "How much oil with a new filter?" [--generate] [--no-filter]
"""

from __future__ import annotations

import argparse
import os
import sys
import textwrap
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import boto3

from application.rag.aws_clients import ConverseLLM
from application.rag.config import Settings
from application.rag.corpus import load_vehicles
from application.rag.generation import SYSTEM_PROMPT, build_user_prompt, citation_list
from application.rag.kb import kb_filter, to_hit
from application.rag.retrieval import guard


def retrieve(kb_id: str, region: str, question: str, top_k: int, flt: dict | None) -> list:
    cfg: dict = {"vectorSearchConfiguration": {"numberOfResults": top_k}}
    if flt:
        cfg["vectorSearchConfiguration"]["filter"] = flt
    client = boto3.client("bedrock-agent-runtime", region_name=region)
    resp = client.retrieve(knowledgeBaseId=kb_id, retrievalQuery={"text": question}, retrievalConfiguration=cfg)
    return [to_hit(r) for r in resp["retrievalResults"]]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--vehicle", required=True)
    ap.add_argument("--question", required=True)
    ap.add_argument("--top-k", type=int, default=5)
    ap.add_argument("--max-distance", type=float, default=None, help="guard threshold on (1 - KB score)")
    ap.add_argument("--no-filter", action="store_true")
    ap.add_argument("--generate", action="store_true")
    args = ap.parse_args()
    s = Settings()
    kb_id = os.environ["KNOWLEDGE_BASE_ID"]
    vehicle = load_vehicles(s)[args.vehicle]
    flt = None if args.no_filter else kb_filter(vehicle)
    max_d = args.max_distance if args.max_distance is not None else float(os.getenv("KB_MAX_DISTANCE", "0.34"))

    print(f"1) QUESTION {args.question!r} | VEHICLE {vehicle.display_name}\n2) FILTER   {flt or 'NONE (unsafe demo)'}")
    t = time.time()
    hits = retrieve(kb_id, s.region, args.question, args.top_k, flt)
    print(f"3) RETRIEVE KB {kb_id}: {len(hits)} results, {1000 * (time.time() - t):.0f} ms (KB embeds the query itself)")
    for i, h in enumerate(hits, 1):
        print(f"\n   #{i} score={h.metadata['score']:.4f} (1-score={h.distance:.4f})  {h.citation}  synthetic={h.metadata['is_synthetic']}")
        print(textwrap.indent(textwrap.shorten(h.metadata["text"], 380, placeholder=" ..."), "      > "))
    res = guard(hits, vehicle, max_d)
    print(f"\n4) GUARD    kept {len(res.kept)}, dropped {len(res.dropped)} (max 1-score {max_d})")
    for h, why in res.dropped:
        print(f"      dropped {h.citation}: {why}")
    if args.generate:
        if not res.found:
            print("5) ANSWER   (no LLM call) I couldn't find this in the documentation for your vehicle.")
            return 0
        answer, usage = ConverseLLM(s.generation_model_id, s.region).generate(
            SYSTEM_PROMPT, build_user_prompt(args.question, vehicle, res.kept)
        )
        print(f"5) ANSWER   {s.generation_model_id}, {usage.get('inputTokens')} in / {usage.get('outputTokens')} out\n")
        print(textwrap.indent(answer.strip(), "   "))
        print("\n   Sources:\n" + "\n".join("   " + c for c in citation_list(res.kept)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
