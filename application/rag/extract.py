"""Text extraction. Tables are rendered as Markdown so header->value associations survive.

Why: in the 2020 Camry manual (p.548) plain extraction yields
"With filter Without filter ... 4.8 qt. ... 4.4 qt." — the numbers survive but the
column they belong to does not. Rendered as a Markdown table the LLM sees
"| 2.5 L ... | 4.8 qt. | 4.4 qt. |" under the "With filter | Without filter" header.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

PAGE_MARKER = re.compile(r"^<!--\s*page\s+(\d+)\s*-->\s*$", re.MULTILINE)


@dataclass(frozen=True)
class PageText:
    page_number: int  # 1-based, as printed in PDF viewers
    text: str
    table_count: int = 0


def _clean(text: str) -> str:
    text = text.replace("­", "")  # soft hyphen
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)  # re-join words hyphenated across lines
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _tidy_table(md: str) -> str:
    """PyMuPDF markdown: drop <br> line breaks inside cells and auto-generated 'ColN' headers."""
    md = re.sub(r"<br>\s*", " ", md.strip())
    md = re.sub(r"\|Col\d+(?=\|)", "|", md)
    return md


def extract_pdf(path: Path, detect_tables: bool = True) -> list[PageText]:
    import pymupdf  # imported lazily so unit tests that don't touch PDFs stay light

    pages: list[PageText] = []
    with pymupdf.open(path) as doc:
        for page in doc:
            tables = page.find_tables().tables if detect_tables else []
            table_rects = [pymupdf.Rect(t.bbox) for t in tables]
            # (y, x, text) items in reading order: text blocks outside tables + tables at their position
            items: list[tuple[float, float, str]] = []
            for x0, y0, x1, y1, block_text, *_ in page.get_text("blocks", sort=True):
                if any(pymupdf.Rect(x0, y0, x1, y1).intersects(r) for r in table_rects):
                    continue
                items.append((y0, x0, block_text))
            for t in tables:
                md = _tidy_table(t.to_markdown(clean=False))
                if md:
                    items.append((t.bbox[1], t.bbox[0], f"\n[TABLE]\n{md}\n[/TABLE]\n"))
            items.sort(key=lambda it: (round(it[0]), it[1]))
            parts = [text for _, _, text in items]
            pages.append(PageText(page.number + 1, _clean("\n".join(parts)), len(tables)))
    return pages


def extract_markdown(path: Path) -> list[PageText]:
    """Synthetic docs use `<!-- page N -->` markers to simulate pagination."""
    text = path.read_text()
    markers = list(PAGE_MARKER.finditer(text))
    if not markers:
        return [PageText(1, _clean(text))]
    pages = []
    for i, m in enumerate(markers):
        end = markers[i + 1].start() if i + 1 < len(markers) else len(text)
        pages.append(PageText(int(m.group(1)), _clean(text[m.end() : end])))
    return pages


def remove_boilerplate(pages: list[PageText], min_fraction: float = 0.3, max_len: int = 80) -> list[PageText]:
    """Drop short lines that repeat on many pages (running headers/footers, e.g. "CAMRY_U")
    and bare page numbers. They add no meaning but would appear in every chunk's embedding."""
    from collections import Counter

    if len(pages) < 5:
        return pages
    freq: Counter[str] = Counter()
    for p in pages:
        freq.update({ln.strip() for ln in p.text.splitlines() if ln.strip() and len(ln.strip()) <= max_len})
    threshold = max(3, int(len(pages) * min_fraction))
    noisy = {ln for ln, n in freq.items() if n >= threshold}
    cleaned = []
    for p in pages:
        lines = [ln for ln in p.text.splitlines() if ln.strip() not in noisy and not re.fullmatch(r"\s*\d{1,4}\s*", ln)]
        cleaned.append(PageText(p.page_number, _clean("\n".join(lines)), p.table_count))
    return cleaned


# Bump when extraction logic changes, to invalidate the cache.
# v2: tables placed in reading order; <br> and auto "ColN" headers tidied.
EXTRACTOR_VERSION = "2"


def extract(path: Path, cache_dir: Path | None = None) -> list[PageText]:
    """Extract + clean. PDF results are cached by file hash (table detection is slow)."""
    import hashlib
    import json

    if path.suffix.lower() == ".md":
        return remove_boilerplate(extract_markdown(path))
    cache_file = None
    if cache_dir is not None:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
        cache_file = cache_dir / f"{path.stem}-{digest}-v{EXTRACTOR_VERSION}.json"
        if cache_file.exists():
            return [PageText(**p) for p in json.loads(cache_file.read_text())]
    pages = remove_boilerplate(extract_pdf(path))
    if cache_file is not None:
        cache_dir.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(json.dumps([p.__dict__ for p in pages]))
    return pages
