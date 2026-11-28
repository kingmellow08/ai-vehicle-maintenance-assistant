"""Manufacturer maintenance schedules (structured, cited) — see scripts/extract_schedule.py and ADR-0014."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from application.models.domain import ServiceType

SCHEDULE_DIR = Path(__file__).resolve().parents[2] / "data/metadata/schedules"

# Manual wording -> tracked service type. Items not listed here are still shown, just not tracked.
ITEM_SERVICE_TYPES: list[tuple[re.Pattern[str], ServiceType]] = [
    (re.compile(r"^Replace engine oil and oil filter", re.I), ServiceType.OIL_CHANGE),
    (re.compile(r"^Rotate tires", re.I), ServiceType.TIRE_ROTATION),
    (re.compile(r"^Replace cabin air filter", re.I), ServiceType.CABIN_AIR_FILTER),
    (re.compile(r"^Replace engine air filter", re.I), ServiceType.ENGINE_AIR_FILTER),
    (re.compile(r"^Replace spark plugs", re.I), ServiceType.SPARK_PLUGS),
    (re.compile(r"^Replace engine coolant", re.I), ServiceType.ENGINE_COOLANT),
    (re.compile(r"^Visually inspect brake", re.I), ServiceType.BRAKE_INSPECTION),
]
ENGINE_ONLY = re.compile(r"\(([A-Z0-9-]+) engine only\)")


def service_type_of(item: str) -> ServiceType | None:
    return next((st for rx, st in ITEM_SERVICE_TYPES if rx.search(item)), None)


@dataclass(frozen=True)
class Interval:
    miles: int
    months: int
    page: int
    items: tuple[str, ...]
    notes: tuple[str, ...] = ()
    inspect: tuple[str, ...] = ()
    special_conditions: dict = field(default_factory=dict)

    def items_for_engine(self, engine: str | None) -> list[str]:
        """Drop items restricted to another engine ('Replace spark plugs (2GR-FKS engine only)')."""
        out = []
        for it in self.items:
            m = ENGINE_ONLY.search(it)
            if m and engine and m.group(1).upper() != engine.upper():
                continue
            out.append(it)
        return out


@dataclass(frozen=True)
class Schedule:
    schedule_type: str  # "interval" | "condition_based"
    source_document: str
    source_url: str
    source_pages: str
    rule: str
    status: str
    intervals: tuple[Interval, ...]

    def citation(self, page: int | str) -> str:
        return f"{self.source_document}, p.{page}"


@lru_cache(maxsize=32)
def load_schedule(catalog_id: str) -> Schedule | None:
    path = SCHEDULE_DIR / f"{catalog_id}.json"
    if not path.exists():
        return None
    d = json.loads(path.read_text())
    src = d["source"]
    intervals = tuple(
        Interval(
            i["miles"],
            i["months"],
            i["page"],
            tuple(i["items"]),
            tuple(i.get("notes", [])),
            tuple(i.get("inspect", [])),
            i.get("special_conditions", {}),
        )
        for i in d["intervals"]
    )
    return Schedule(d["schedule_type"], src["document"], src["url"], src["pages"], d["rule"], d["status"], intervals)
