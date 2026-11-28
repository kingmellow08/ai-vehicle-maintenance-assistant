"""Vector metadata layout and limit checks.

Filterable keys (usable in query filters): vehicle_id, make, model, model_year, doc_type,
is_synthetic, page_start, page_end, chunk_config.
Non-filterable keys (returned, never filtered; declared on the index): text, source_url,
section, publication.
"""

from __future__ import annotations

import json

from application.rag.chunking import Chunk

NON_FILTERABLE_KEYS = ("text", "source_url", "section", "publication")
# Conservative limits: CLASSIC-index values (ENHANCED allows 40 KB filterable / 100 KB total).
MAX_FILTERABLE_BYTES = 2 * 1024
MAX_TOTAL_BYTES = 40 * 1024
MAX_KEYS = 50


def to_metadata(chunk: Chunk) -> dict:
    v = chunk.document.vehicle
    return {
        "vehicle_id": v.vehicle_id,
        "make": v.make,
        "model": v.model,
        "model_year": v.model_year,
        "doc_type": chunk.document.doc_type,
        "is_synthetic": v.is_synthetic,
        "page_start": chunk.page_start,
        "page_end": chunk.page_end,
        "chunk_config": chunk.chunk_config,
        "text": chunk.text,
        "source_url": chunk.document.source_url,
        "section": chunk.section[:200],
        "publication": chunk.document.publication,
    }


def _size(d: dict) -> int:
    return len(json.dumps(d, ensure_ascii=False).encode())


def validate_metadata(md: dict) -> None:
    filterable = {k: v for k, v in md.items() if k not in NON_FILTERABLE_KEYS}
    if len(md) > MAX_KEYS:
        raise ValueError(f"{len(md)} metadata keys > {MAX_KEYS}")
    if _size(filterable) > MAX_FILTERABLE_BYTES:
        raise ValueError(f"filterable metadata {_size(filterable)} B > {MAX_FILTERABLE_BYTES} B")
    if _size(md) > MAX_TOTAL_BYTES:
        raise ValueError(f"total metadata {_size(md)} B > {MAX_TOTAL_BYTES} B")
