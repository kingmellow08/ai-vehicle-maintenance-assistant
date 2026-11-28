"""Chunking strategies.

fixed     — slide a window of N (estimated) tokens over the document's words, with overlap.
            Simple, predictable, ignores structure: a chunk may start mid-sentence or split a table.
structure — split into semantic units (paragraphs, "■" bullets, [TABLE] blocks, section
            headings) and pack whole units into chunks of <= N tokens. Tables are never split
            unless a single table exceeds N.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from application.rag.config import ChunkConfig
from application.rag.corpus import SourceDocument
from application.rag.extract import PageText

CHARS_PER_TOKEN = 4  # rough English average; Titan returns the true count at embed time
SECTION_HEADING = re.compile(r"^\s*(\d{1,2}-\d{1,2}\.\s+\S.{0,70})$", re.MULTILINE)  # Toyota "8-1. Specifications"
TABLE_BLOCK = re.compile(r"\[TABLE\].*?\[/TABLE\]", re.DOTALL)


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // CHARS_PER_TOKEN)


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    text: str
    document: SourceDocument
    chunk_config: str
    chunk_index: int
    page_start: int
    page_end: int
    section: str

    @property
    def est_tokens(self) -> int:
        return estimate_tokens(self.text)


@dataclass(frozen=True)
class _Unit:
    text: str
    page: int
    section: str


def _chunk_id(doc: SourceDocument, cfg: str, idx: int, text: str) -> str:
    h = hashlib.sha256(f"{doc.vehicle.vehicle_id}|{doc.doc_type}|{cfg}|{idx}|{text}".encode()).hexdigest()[:16]
    return f"{doc.vehicle.vehicle_id}:{doc.doc_type}:{cfg}:{idx:05d}:{h}"


def _units(pages: list[PageText]) -> list[_Unit]:
    """Split pages into paragraphs / bullets / whole tables, remembering page and section."""
    units: list[_Unit] = []
    section = ""
    for page in pages:
        text = page.text
        pos = 0
        pieces: list[str] = []
        for m in TABLE_BLOCK.finditer(text):  # keep tables atomic
            pieces += re.split(r"\n\s*\n|\n(?=■)", text[pos : m.start()])
            pieces.append(m.group(0))
            pos = m.end()
        pieces += re.split(r"\n\s*\n|\n(?=■)", text[pos:])
        for piece in pieces:
            piece = piece.strip()
            if not piece:
                continue
            if h := SECTION_HEADING.search(piece):
                section = h.group(1).strip()
            units.append(_Unit(piece, page.page_number, section))
    return units


def _fixed(units: list[_Unit], doc: SourceDocument, cfg: ChunkConfig) -> list[Chunk]:
    words: list[tuple[str, int, str]] = [(w, u.page, u.section) for u in units for w in u.text.split()]
    max_chars, overlap_chars = cfg.max_tokens * CHARS_PER_TOKEN, cfg.overlap_tokens * CHARS_PER_TOKEN
    chunks: list[Chunk] = []
    start = 0
    while start < len(words):
        end, size = start, 0
        while end < len(words) and (size + len(words[end][0]) + 1 <= max_chars or end == start):
            size += len(words[end][0]) + 1
            end += 1
        window = words[start:end]
        text = " ".join(w for w, _, _ in window)
        idx = len(chunks)
        chunks.append(Chunk(_chunk_id(doc, cfg.name, idx, text), text, doc, cfg.name, idx, window[0][1], window[-1][1], window[-1][2]))
        if end >= len(words):
            break
        # step back so the next window re-includes ~overlap_chars of trailing context
        back, back_chars = end, 0
        while back > start + 1 and back_chars < overlap_chars:
            back -= 1
            back_chars += len(words[back][0]) + 1
        start = back if overlap_chars else end
    return chunks


def _structure(units: list[_Unit], doc: SourceDocument, cfg: ChunkConfig) -> list[Chunk]:
    max_chars = cfg.max_tokens * CHARS_PER_TOKEN
    chunks: list[Chunk] = []
    buf: list[_Unit] = []

    def flush() -> None:
        if not buf:
            return
        text = "\n\n".join(u.text for u in buf)
        idx = len(chunks)
        chunks.append(
            Chunk(
                _chunk_id(doc, cfg.name, idx, text), text, doc, cfg.name, idx, buf[0].page, buf[-1].page, buf[-1].section or buf[0].section
            )
        )
        buf.clear()

    for u in units:
        if len(u.text) > max_chars:  # oversized unit (huge table/paragraph): fall back to fixed windows
            flush()
            sub = _fixed([u], doc, ChunkConfig("tmp", "fixed", cfg.max_tokens, 0))
            for c in sub:
                buf.append(_Unit(c.text, u.page, u.section))
                flush()
            continue
        starts_section = bool(SECTION_HEADING.match(u.text))
        current = sum(len(b.text) + 2 for b in buf)
        if buf and (current + len(u.text) > max_chars or (starts_section and current > max_chars * 0.4)):
            flush()
        buf.append(u)
    flush()
    return chunks


MIN_CHUNK_TOKENS = 25


def _merge_tiny(chunks: list[Chunk], doc: SourceDocument, cfg: ChunkConfig) -> list[Chunk]:
    """Fold fragments shorter than MIN_CHUNK_TOKENS into the previous chunk (if it fits).
    A 1-token chunk embeds as noise and can still win a nearest-neighbour race."""
    merged: list[Chunk] = []
    for c in chunks:
        prev = merged[-1] if merged else None
        if prev and c.est_tokens < MIN_CHUNK_TOKENS and prev.est_tokens + c.est_tokens <= cfg.max_tokens + MIN_CHUNK_TOKENS:
            text = prev.text + "\n\n" + c.text
            merged[-1] = Chunk(
                _chunk_id(doc, cfg.name, prev.chunk_index, text),
                text,
                doc,
                cfg.name,
                prev.chunk_index,
                prev.page_start,
                c.page_end,
                prev.section,
            )
        else:
            merged.append(c)
    # re-number so chunk_index stays dense and ids stay deterministic
    return [
        Chunk(_chunk_id(doc, cfg.name, i, c.text), c.text, doc, cfg.name, i, c.page_start, c.page_end, c.section)
        for i, c in enumerate(merged)
    ]


def chunk_document(pages: list[PageText], doc: SourceDocument, cfg: ChunkConfig) -> list[Chunk]:
    units = _units(pages)
    chunks = _fixed(units, doc, cfg) if cfg.strategy == "fixed" else _structure(units, doc, cfg)
    return _merge_tiny(chunks, doc, cfg)
