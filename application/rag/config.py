"""Configuration for the RAG pipeline. Every value is overridable via environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class ChunkConfig:
    """One chunking strategy under test.

    Token counts are *estimates* (chars / 4). Titan's tokenizer is not public, but the
    embedding API returns the true `inputTextTokenCount`, which ingestion reports.
    """

    name: str
    strategy: str  # "fixed" | "structure"
    max_tokens: int
    overlap_tokens: int = 0

    def __post_init__(self) -> None:
        if self.strategy not in {"fixed", "structure"}:
            raise ValueError(f"unknown strategy {self.strategy!r}")
        if self.max_tokens <= 0 or not 0 <= self.overlap_tokens < self.max_tokens:
            raise ValueError("require max_tokens > 0 and 0 <= overlap_tokens < max_tokens")


# The three configurations compared in Phase 2a (index name = "lab-<name>").
CHUNK_CONFIGS: dict[str, ChunkConfig] = {
    "fixed-200": ChunkConfig("fixed-200", "fixed", max_tokens=200, overlap_tokens=0),
    "fixed-400-overlap": ChunkConfig("fixed-400-overlap", "fixed", max_tokens=400, overlap_tokens=60),
    "structure-500": ChunkConfig("structure-500", "structure", max_tokens=500, overlap_tokens=0),
}


@dataclass(frozen=True)
class Settings:
    region: str = field(default_factory=lambda: os.getenv("AWS_REGION", "us-east-1"))
    embedding_model_id: str = field(default_factory=lambda: os.getenv("EMBEDDING_MODEL_ID", "amazon.titan-embed-text-v2:0"))
    embedding_dimensions: int = field(default_factory=lambda: int(os.getenv("EMBEDDING_DIMENSIONS", "1024")))
    # Dev fallback while Claude access is blocked (docs/troubleshooting/bedrock-claude-access-denied.md).
    # Intended: us.anthropic.claude-haiku-5-5 (dev) / us.anthropic.claude-opus-5-5 (eval), ADR-0008.
    generation_model_id: str = field(default_factory=lambda: os.getenv("AGENT_MODEL_ID", "us.amazon.nova-2-lite-v1:0"))
    vector_bucket: str = field(default_factory=lambda: os.getenv("RAG_LAB_VECTOR_BUCKET", ""))
    top_k: int = field(default_factory=lambda: int(os.getenv("RETRIEVAL_TOP_K", "5")))
    # Cosine *distance* (0 = identical, 2 = opposite). Chunks farther than this are dropped.
    # 0.65 calibrated on 18 labelled questions for fixed-200 (2026-11-26, ADR-0014); re-tune when the corpus changes.
    max_distance: float = field(default_factory=lambda: float(os.getenv("RETRIEVAL_MAX_DISTANCE", "0.65")))
    embed_workers: int = field(default_factory=lambda: int(os.getenv("EMBED_WORKERS", "8")))
    vehicles_file: Path = REPO_ROOT / "data/metadata/vehicles.yaml"
    manifest_file: Path = REPO_ROOT / "data/metadata/manuals-manifest.yaml"

    def index_name(self, chunk_config: str) -> str:
        return f"lab-{chunk_config}"
