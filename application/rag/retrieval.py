"""Retrieval policy: trusted metadata filter + post-retrieval guard.

The filter is built from the *vehicle record* (later: DynamoDB), never from model output
or the user's free text. The guard re-checks every hit, so a misconfigured filter or a
CLASSIC index post-filter edge case cannot leak another vehicle's manual into the answer.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from application.rag.corpus import Vehicle


@dataclass(frozen=True)
class Hit:
    key: str
    distance: float
    metadata: dict

    @property
    def similarity(self) -> float:
        """Cosine similarity = 1 - cosine distance (1.0 = same direction)."""
        return 1.0 - self.distance

    @property
    def citation(self) -> str:
        m = self.metadata
        pages = f"p.{m['page_start']}" if m["page_start"] == m["page_end"] else f"pp.{m['page_start']}-{m['page_end']}"
        title = f"{m['model_year']} {m['make'].title()} {m['model'].title()} {m['doc_type'].replace('_', ' ')}"
        return f"{title}, {pages}"


@dataclass
class GuardResult:
    kept: list[Hit] = field(default_factory=list)
    dropped: list[tuple[Hit, str]] = field(default_factory=list)

    @property
    def found(self) -> bool:
        return bool(self.kept)


def vehicle_filter(vehicle: Vehicle, include_synthetic: bool = False) -> dict:
    clauses: list[dict] = [
        {"make": {"$eq": vehicle.make}},
        {"model": {"$eq": vehicle.model}},
        {"model_year": {"$eq": vehicle.model_year}},
    ]
    if not include_synthetic and not vehicle.is_synthetic:
        clauses.append({"is_synthetic": {"$eq": False}})
    return {"$and": clauses}


def guard(hits: list[Hit], vehicle: Vehicle, max_distance: float) -> GuardResult:
    result = GuardResult()
    for h in hits:
        m = h.metadata
        if (m.get("make"), m.get("model"), m.get("model_year")) != (vehicle.make, vehicle.model, vehicle.model_year):
            result.dropped.append((h, f"wrong vehicle: {m.get('model_year')} {m.get('make')} {m.get('model')}"))
        elif h.distance > max_distance:
            result.dropped.append((h, f"distance {h.distance:.3f} > threshold {max_distance}"))
        else:
            result.kept.append(h)
    return result
