#!/usr/bin/env python3
"""Phase 2b: upload verified manuals + metadata sidecars to the docs bucket, then run a KB ingestion job.

python scripts/kb_sync.py --dry-run        # free: show keys + sidecars, no AWS calls
python scripts/kb_sync.py                  # upload (skips unchanged objects) + StartIngestionJob + wait
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from application.rag.corpus import load_documents
from application.rag.kb import s3_key, sidecar


def md5_hex(path: Path) -> str:
    return hashlib.md5(path.read_bytes(), usedforsecurity=False).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--skip-upload", action="store_true", help="only start/await an ingestion job")
    args = ap.parse_args()
    docs = load_documents()
    for d in docs:
        print(f"{d.path.name:48s} -> s3://<docs>/{s3_key(d)}  (+ .metadata.json {json.dumps(sidecar(d)['metadataAttributes'])[:90]}...)")
    if args.dry_run:
        print("DRY RUN: no AWS calls made.")
        return 0

    import boto3
    from boto3.s3.transfer import TransferConfig
    from botocore.config import Config

    region = os.getenv("AWS_REGION", "us-east-1")
    bucket, kb_id, ds_id = os.environ["DOCS_BUCKET"], os.environ["KNOWLEDGE_BASE_ID"], os.environ["KB_DATA_SOURCE_ID"]
    cfg = Config(connect_timeout=10, read_timeout=120, retries={"mode": "adaptive", "max_attempts": 8})
    s3 = boto3.client("s3", region_name=region, config=cfg)
    # small multipart parts: each part is retried independently (unstable uplink, see docs/troubleshooting)
    xfer = TransferConfig(multipart_threshold=8 * 1024 * 1024, multipart_chunksize=8 * 1024 * 1024, max_concurrency=2)

    if not args.skip_upload:
        for d in docs:
            key = s3_key(d)
            digest = md5_hex(d.path)
            try:
                head = s3.head_object(Bucket=bucket, Key=key)
                if head.get("Metadata", {}).get("content-md5-hex") == digest:
                    print(f"unchanged, skip: {key}")
                else:
                    raise FileNotFoundError
            except Exception:
                print(f"uploading {d.path.name} ({d.path.stat().st_size / 1e6:.1f} MB) -> {key}", flush=True)
                s3.upload_file(str(d.path), bucket, key, Config=xfer, ExtraArgs={"Metadata": {"content-md5-hex": digest}})
            s3.put_object(Bucket=bucket, Key=f"{key}.metadata.json", Body=json.dumps(sidecar(d)).encode(), ContentType="application/json")

    agent = boto3.client("bedrock-agent", region_name=region, config=cfg)
    job = agent.start_ingestion_job(knowledgeBaseId=kb_id, dataSourceId=ds_id)["ingestionJob"]
    print(f"ingestion job {job['ingestionJobId']} started", flush=True)
    while True:
        job = agent.get_ingestion_job(knowledgeBaseId=kb_id, dataSourceId=ds_id, ingestionJobId=job["ingestionJobId"])["ingestionJob"]
        if job["status"] in {"COMPLETE", "FAILED", "STOPPED"}:
            break
        print(f"  status={job['status']} stats={job.get('statistics', {})}", flush=True)
        time.sleep(20)
    print(
        json.dumps(
            {"status": job["status"], "statistics": job.get("statistics", {}), "failureReasons": job.get("failureReasons", [])},
            indent=2,
            default=str,
        )
    )
    return 0 if job["status"] == "COMPLETE" else 1


if __name__ == "__main__":
    raise SystemExit(main())
