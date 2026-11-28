"""Corpus definition: which documents belong to which vehicle, with normalized metadata."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

from application.rag.config import REPO_ROOT, Settings


@dataclass(frozen=True)
class Vehicle:
    vehicle_id: str
    make: str
    model: str
    model_year: int
    market: str
    is_synthetic: bool

    @property
    def display_name(self) -> str:
        return f"{self.model_year} {self.make.title()} {self.model.title()}"


@dataclass(frozen=True)
class SourceDocument:
    vehicle: Vehicle
    doc_type: str
    path: Path
    source_url: str
    publication: str


def _norm(value: str) -> str:
    return " ".join(str(value).strip().lower().split())


def load_vehicles(settings: Settings | None = None) -> dict[str, Vehicle]:
    settings = settings or Settings()
    raw = yaml.safe_load(settings.vehicles_file.read_text())
    return {
        v["id"]: Vehicle(
            vehicle_id=v["id"],
            make=_norm(v["make"]),
            model=_norm(v["model"]),
            model_year=int(v["model_year"]),
            market=_norm(v.get("market", "us")),
            is_synthetic=bool(v.get("is_synthetic", False)),
        )
        for v in raw["vehicles"]
    }


def load_documents(settings: Settings | None = None) -> list[SourceDocument]:
    """Verified manuals from the manifest + synthetic documents. Unverified entries are skipped."""
    settings = settings or Settings()
    vehicles = load_vehicles(settings)
    docs: list[SourceDocument] = []

    manifest = yaml.safe_load(settings.manifest_file.read_text())
    for d in manifest["documents"]:
        if not d.get("verified") or not d.get("file"):
            continue
        path = REPO_ROOT / d["file"]
        if not path.exists():
            raise FileNotFoundError(f"manifest lists {path} but it is missing; re-download it")
        docs.append(SourceDocument(vehicles[d["vehicle_id"]], d["doc_type"], path, d["source_url"], str(d.get("publication", ""))))

    synthetic_dir = REPO_ROOT / "data/manuals/synthetic"
    for path in sorted(synthetic_dir.glob("*.md")):
        vehicle_id = path.stem.replace("-SYNTHETIC", "-synthetic")
        if vehicle_id in vehicles:
            docs.append(SourceDocument(vehicles[vehicle_id], "owners_manual", path, f"synthetic://{path.name}", "SYNTHETIC"))
    return docs
