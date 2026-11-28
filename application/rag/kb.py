"""Managed Bedrock Knowledge Base helpers (Phase 2b): metadata sidecars, Retrieve filters, result mapping.

Sidecar format (AWS docs, S3 data source connector): `<file>.<ext>.metadata.json` in the same prefix,
<= 10 KB, {"metadataAttributes": {...}}. The simplified form is filterable but NOT embedded.
With S3 Vectors, custom metadata per vector is limited to 1 KB / 35 keys.
"""

from __future__ import annotations

import json

from application.rag.corpus import SourceDocument, Vehicle
from application.rag.retrieval import Hit

KB_PREFIX = "manuals/"
PAGE_KEY = "x-amz-bedrock-kb-document-page-number"
SOURCE_KEY = "x-amz-bedrock-kb-source-uri"
MAX_SIDECAR_BYTES = 10 * 1024


def s3_key(doc: SourceDocument) -> str:
    return f"{KB_PREFIX}{doc.vehicle.vehicle_id}/{doc.doc_type}{doc.path.suffix.lower()}"


def sidecar(doc: SourceDocument) -> dict:
    v = doc.vehicle
    md = {
        "metadataAttributes": {
            "vehicle_id": v.vehicle_id,
            "make": v.make,
            "model": v.model,
            "model_year": v.model_year,
            "doc_type": doc.doc_type,
            # stored as a string: STRING/NUMBER are the documented sidecar types
            "is_synthetic": "true" if v.is_synthetic else "false",
            "source_url": doc.source_url,
            "publication": doc.publication,
        }
    }
    if len(json.dumps(md).encode()) > MAX_SIDECAR_BYTES:
        raise ValueError(f"sidecar for {doc.path.name} exceeds 10 KB")
    return md


def kb_filter(vehicle: Vehicle, include_synthetic: bool = False) -> dict:
    """Retrieve filter built from the trusted vehicle record (same policy as the 2a lab)."""
    clauses = [
        {"equals": {"key": "make", "value": vehicle.make}},
        {"equals": {"key": "model", "value": vehicle.model}},
        {"equals": {"key": "model_year", "value": vehicle.model_year}},
    ]
    if not include_synthetic and not vehicle.is_synthetic:
        clauses.append({"equals": {"key": "is_synthetic", "value": "false"}})
    return {"andAll": clauses}


def to_hit(result: dict) -> Hit:
    """Map a Retrieve result to the lab's Hit so the same guard/prompt/citation code applies.
    KB returns a relevance *score* (higher = better); Hit.distance is set to 1 - score."""
    md = dict(result.get("metadata", {}))
    page = int(float(md.get(PAGE_KEY, 0) or 0))
    score = float(result.get("score", 0.0))
    meta = {
        "vehicle_id": md.get("vehicle_id"),
        "make": md.get("make"),
        "model": md.get("model"),
        "model_year": int(float(md["model_year"])) if "model_year" in md else None,
        "doc_type": md.get("doc_type", "document"),
        "is_synthetic": md.get("is_synthetic") == "true",
        "page_start": page,
        "page_end": page,
        "text": result.get("content", {}).get("text", ""),
        "source_url": md.get("source_url", md.get(SOURCE_KEY, "")),
        "section": "",
        "s3_uri": md.get(SOURCE_KEY, ""),
        "score": score,
    }
    return Hit(md.get("x-amz-bedrock-kb-chunk-id", ""), 1.0 - score, meta)
