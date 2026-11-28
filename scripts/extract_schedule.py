#!/usr/bin/env python3
"""Extract the 2020 Camry maintenance schedule from the Warranty & Maintenance Guide "MAINTENANCE LOG" pages
into structured JSON with page citations.

Why not RAG: the log pages are near-duplicates (one template per 5,000-mile interval), so semantic retrieval
returned the 60,000-mile page for a 30,000-mile question (Phase 2, ADR-0014). A deterministic lookup is exact.

Two-column pages (e.g. 5,000 | 10,000 on p.39) are split by text-block x-coordinate.
Output is MACHINE-EXTRACTED: review it against the PDF before trusting it (status field).

  python scripts/extract_schedule.py --pdf data/manuals/toyota-camry-2020/2020-camry-warranty-maintenance-guide.pdf
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

INTERVAL = re.compile(r"([\d,]+) miles or (\d+) months")
STOP = ("DEALER SERVICE VERIFICATION", "DATE:", "MILEAGE:")


def clean(item: str) -> str:
    item = " ".join(item.replace("’", "'").split())
    item = re.sub(r"(?<=[a-z\).])\s?\d$", "", item)  # trailing footnote marker: "fluid levels1", "oil filter 2", "filter.2"
    return item.strip(" :")


def _lines(blocks: list[tuple]) -> list[str]:
    return [ln for b in blocks for ln in b[4].splitlines() if ln.strip()]


def column_lines(blocks: list[tuple], x_min: float, x_max: float) -> list[str]:
    """Reading-order lines of one column. The 'Inspect the following' list is itself laid out in two
    sub-columns, so its blocks are ordered by (sub-column, y) instead of (y, x)."""
    col = sorted((b for b in blocks if x_min <= b[0] < x_max), key=lambda b: (round(b[1]), b[0]))
    y_inspect = next((b[1] for b in col if "Inspect the following" in b[4]), None)
    y_special = next((b[1] for b in col if "Additional Maintenance Items" in b[4]), None)
    if y_inspect is None:
        return _lines(col)
    y_end = y_special if y_special is not None else float("inf")
    region = [b for b in col if y_inspect < b[1] < y_end]
    sub_mid = (min(b[0] for b in region) + max(b[0] for b in region)) / 2 if region else 0
    ordered = sorted(region, key=lambda b: (b[0] > sub_mid + 5, round(b[1])))
    before = [b for b in col if b[1] <= y_inspect]
    after = [b for b in col if b[1] >= y_end]
    return _lines(before) + _lines(ordered) + _lines(after)


def _join_wrapped(lines: list[str]) -> list[str]:
    """Merge continuation lines: a line starting lowercase, with '(' or 'and ', or a line following one that
    ends with a connector belongs to the previous item."""
    out: list[str] = []
    for raw in lines:
        line = raw.strip().lstrip("_").strip()
        if not line:
            continue
        unclosed = out and (
            out[-1].count("(") > out[-1].count(")") or (out[-1].startswith("NOTE:") and not out[-1].rstrip(" 0123456789").endswith("."))
        )
        cont = out and (
            unclosed
            or line[0].islower()
            or line.startswith(("(", "and ", "or "))
            or re.search(r"(\bor|\band|,|\(|equivalent|in)$", out[-1])
        )
        if cont and not raw.strip().startswith("_") and not INTERVAL.search(line):
            out[-1] = f"{out[-1]} {line}"
        else:
            out.append(line)
    return out


def parse_column(lines: list[str]) -> dict:
    """Group lines into main items, 'Inspect the following' sub-items and special-condition items."""
    main: list[str] = []
    notes: list[str] = []
    inspect: list[str] = []
    special: dict[str, list[str]] = {}
    mode, current = "main", None
    for line in _join_wrapped(lines):
        if any(line.startswith(s) for s in STOP) or line == "MAINTENANCE":
            break
        if INTERVAL.search(line) or line == "MAINTENANCE LOG":
            continue
        if line.startswith("Additional Maintenance Items"):
            mode = "special"
            continue
        if line.startswith("Inspect the following"):
            mode = "inspect"
            continue
        if mode in ("special", "inspect") and re.search(r":\s*\d?$", line) and line.startswith(("Driving", "Extensive", "Repeated")):
            mode, current = "special", re.sub(r":\s*\d?$", "", clean(line)).strip()
            special.setdefault(current, [])
            continue
        if line.startswith("NOTE:"):
            notes.append(clean(line[5:]))
        elif mode == "main":
            main.append(clean(line))
        elif mode == "inspect":
            inspect.append(clean(line))
        elif current:
            special[current].append(clean(line))
    return {"items": main, "notes": notes, "inspect": inspect, "special_conditions": special}


def extract(pdf: Path, first: int, last: int) -> list[dict]:
    import pymupdf

    intervals = []
    with pymupdf.open(pdf) as doc:
        for pno in range(first, last + 1):
            page = doc[pno - 1]
            blocks = page.get_text("blocks", sort=True)
            headers = [(b[0], m) for b in blocks for m in [INTERVAL.search(" ".join(b[4].split()))] if m]
            if not headers:
                continue
            mid = page.rect.width / 2
            cols = [(0, mid), (mid, page.rect.width)] if len(headers) == 2 else [(0, page.rect.width)]
            for (x_min, x_max), (_, m) in zip(cols, sorted(headers, key=lambda h: h[0]), strict=True):
                parsed = parse_column(column_lines(blocks, x_min, x_max))
                intervals.append({"miles": int(m.group(1).replace(",", "")), "months": int(m.group(2)), "page": pno, **parsed})
    return sorted(intervals, key=lambda i: i["miles"])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", required=True, type=Path)
    ap.add_argument("--pages", default="39-53")
    ap.add_argument("--out", type=Path, default=Path("data/metadata/schedules/toyota-camry-2020.json"))
    args = ap.parse_args()
    first, last = map(int, args.pages.split("-"))
    intervals = extract(args.pdf, first, last)
    doc = {
        "vehicle": {"make": "toyota", "model": "camry", "model_year": 2020},
        "schedule_type": "interval",
        "source": {
            "document": "2020 Toyota Camry Warranty & Maintenance Guide",
            "publication": "T-MMS-20Camry",
            "url": "https://assets.sia.toyota.com/publications/en/omms-s/T-MMS-20Camry/pdf/T-MMS-20Camry.pdf",
            "pages": f"{first}-{last}",
        },
        "rule": "Perform at the stated mileage or months, whichever comes first.",
        "status": "machine-extracted; human review required before production use",
        "intervals": intervals,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
    print(f"wrote {args.out}: {len(intervals)} intervals ({intervals[0]['miles']:,}..{intervals[-1]['miles']:,} mi)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
