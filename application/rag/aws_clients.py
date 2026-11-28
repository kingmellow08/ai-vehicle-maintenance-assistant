"""Thin wrappers over Bedrock (Titan embeddings, Converse) and S3 Vectors.

Timeouts and bounded retries everywhere (CLAUDE.md §6). Nothing here decides policy.
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import boto3
from botocore.config import Config

from application.rag.retrieval import Hit

_BOTO_CFG = Config(connect_timeout=5, read_timeout=120, retries={"mode": "adaptive", "max_attempts": 6})


@dataclass(frozen=True)
class Embedding:
    vector: list[float]
    input_tokens: int


class TitanEmbedder:
    def __init__(self, model_id: str, dimensions: int, region: str, workers: int = 8):
        self.model_id, self.dimensions, self.workers = model_id, dimensions, workers
        self._client = boto3.client("bedrock-runtime", region_name=region, config=_BOTO_CFG)

    def embed(self, text: str) -> Embedding:
        body = {"inputText": text, "dimensions": self.dimensions, "normalize": True}
        resp = self._client.invoke_model(
            modelId=self.model_id, body=json.dumps(body), contentType="application/json", accept="application/json"
        )
        out = json.loads(resp["body"].read())
        return Embedding(out["embedding"], int(out.get("inputTextTokenCount", 0)))

    def embed_many(self, texts: list[str]) -> list[Embedding]:
        with ThreadPoolExecutor(max_workers=self.workers) as pool:
            return list(pool.map(self.embed, texts))


class EmbeddingCache:
    """Local JSONL cache keyed by sha256(model|dims|text): re-running ingestion never re-pays for
    embeddings of unchanged chunks (idempotent ingestion). Lives in data/cache (gitignored)."""

    def __init__(self, path, model_id: str, dimensions: int):
        import hashlib

        self._hash = lambda t: hashlib.sha256(f"{model_id}|{dimensions}|{t}".encode()).hexdigest()
        self.path = path
        self._mem: dict[str, Embedding] = {}
        if path.exists():
            for line in path.read_text().splitlines():
                r = json.loads(line)
                self._mem[r["h"]] = Embedding(r["v"], r["n"])

    def embed_many(self, embedder: TitanEmbedder, texts: list[str]) -> tuple[list[Embedding], int]:
        keys = [self._hash(t) for t in texts]
        missing = sorted({k: t for k, t in zip(keys, texts, strict=True) if k not in self._mem}.items())
        if missing:
            fresh = embedder.embed_many([t for _, t in missing])
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a") as f:
                for (k, _), e in zip(missing, fresh, strict=True):
                    self._mem[k] = e
                    f.write(json.dumps({"h": k, "v": e.vector, "n": e.input_tokens}) + "\n")
        return [self._mem[k] for k in keys], len(missing)


class S3VectorIndex:
    # API max is 500/call, but 500 x 1024 floats serialised as JSON is ~6 MB and timed out on a
    # home uplink via a VPN (2026-11-26), which also cut TLS mid-upload. 25 vectors is ~0.3 MB per request.
    PUT_BATCH = 25

    def __init__(self, bucket: str, index: str, region: str):
        if not bucket:
            raise ValueError("vector bucket not set (RAG_LAB_VECTOR_BUCKET / terraform output rag_lab_vector_bucket_name)")
        self.bucket, self.index = bucket, index
        self._client = boto3.client("s3vectors", region_name=region, config=_BOTO_CFG)

    @staticmethod
    def _retrying(call, attempts: int = 5):
        """Retry a read-only call on transient network errors (DNS drops, resets) with backoff."""
        import time

        from botocore.exceptions import ConnectionError as BotoConnectionError
        from botocore.exceptions import HTTPClientError

        for attempt in range(1, attempts + 1):
            try:
                return call()
            except (HTTPClientError, BotoConnectionError):
                if attempt == attempts:
                    raise
                time.sleep(min(60, 2**attempt * 2))

    def existing_keys(self) -> set[str]:
        """All vector keys currently in the index (paginated ListVectors, keys only)."""
        keys: set[str] = set()
        kwargs = {"vectorBucketName": self.bucket, "indexName": self.index, "maxResults": 1000}
        while True:
            resp = self._retrying(lambda: self._client.list_vectors(**kwargs))
            keys.update(v["key"] for v in resp.get("vectors", []))
            if not resp.get("nextToken"):
                return keys
            kwargs["nextToken"] = resp["nextToken"]

    def _put_batch(self, batch: list[tuple[str, list[float], dict]], attempts: int = 4) -> None:
        """PutVectors with retry on transient network errors; on repeated failure, split the batch.
        Safe because PutVectors is an upsert keyed by vector key (idempotent)."""
        import time

        from botocore.exceptions import ClientError, HTTPClientError
        from botocore.exceptions import ConnectionError as BotoConnectionError  # SSLError, EndpointConnectionError, ...

        retryable_codes = {"RequestTimeoutException", "ThrottlingException", "ServiceUnavailableException", "InternalServerException"}

        for attempt in range(1, attempts + 1):
            try:
                self._client.put_vectors(
                    vectorBucketName=self.bucket,
                    indexName=self.index,
                    vectors=[{"key": k, "data": {"float32": v}, "metadata": md} for k, v, md in batch],
                )
                return
            except (ClientError, HTTPClientError, BotoConnectionError) as e:
                if isinstance(e, ClientError) and e.response.get("Error", {}).get("Code") not in retryable_codes:
                    raise  # validation/permission errors are not transient
                if attempt < attempts:
                    time.sleep(2**attempt)
        if len(batch) == 1:
            raise RuntimeError(f"PutVectors failed for key {batch[0][0]} after {attempts} attempts")
        mid = len(batch) // 2
        self._put_batch(batch[:mid], attempts)
        self._put_batch(batch[mid:], attempts)

    def put(self, items: list[tuple[str, list[float], dict]], progress: bool = True) -> int:
        for i in range(0, len(items), self.PUT_BATCH):
            self._put_batch(items[i : i + self.PUT_BATCH])
            if progress:
                print(f"  {self.index}: {min(i + self.PUT_BATCH, len(items))}/{len(items)} vectors", flush=True)
        return len(items)

    def query(self, vector: list[float], top_k: int, flt: dict | None) -> list[Hit]:
        kwargs = dict(
            vectorBucketName=self.bucket,
            indexName=self.index,
            topK=top_k,
            queryVector={"float32": vector},
            returnMetadata=True,
            returnDistance=True,
        )
        if flt:
            kwargs["filter"] = flt
        resp = self._client.query_vectors(**kwargs)
        return [Hit(v["key"], float(v["distance"]), v.get("metadata", {})) for v in resp["vectors"]]

    def index_info(self) -> dict:
        return self._client.get_index(vectorBucketName=self.bucket, indexName=self.index)["index"]


class ConverseLLM:
    def __init__(self, model_id: str, region: str):
        self.model_id = model_id
        self._client = boto3.client("bedrock-runtime", region_name=region, config=_BOTO_CFG)

    def generate(self, system: str, user: str, max_tokens: int = 1024) -> tuple[str, dict]:
        # No temperature/top_p: current Claude models reject non-default sampling params.
        resp = self._client.converse(
            modelId=self.model_id,
            system=[{"text": system}],
            messages=[{"role": "user", "content": [{"text": user}]}],
            inferenceConfig={"maxTokens": max_tokens},
        )
        blocks = resp["output"]["message"]["content"]
        text = "".join(b["text"] for b in blocks if "text" in b)  # skip reasoningContent blocks
        return text, resp.get("usage", {})
