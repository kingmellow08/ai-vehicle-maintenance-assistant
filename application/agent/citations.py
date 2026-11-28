"""Deterministic 'Sources' footer (Phase 8 finding).

The model cites excerpts as [1], [2], but the user never sees what [1] is, and schedule answers sometimes drop the
page. So the runtime appends the sources itself, built only from what the tools returned:
- search_manual excerpts the answer marked with [n] (or, if it used no markers, every excerpt it was given),
- schedule citations from calculate_upcoming_maintenance (document + page).
No model involvement: the citation text can't be invented or mangled.
"""

from __future__ import annotations

import json
import re

from application.agent.grounding import tool_result_texts

MARKER = re.compile(r"\[(\d{1,2})\]")
MAX_SOURCES = 6


def _walk_citations(obj, out: list[str]) -> None:
    if isinstance(obj, dict):
        c = obj.get("citation")
        if isinstance(c, str) and c and "excerpts" not in obj:
            out.append(c)
        for k, v in obj.items():
            if k != "excerpts":
                _walk_citations(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _walk_citations(v, out)


def collect(messages: list[dict]) -> tuple[dict[int, str], list[str], list[str]]:
    """(excerpt id -> 'citation — url' from the latest search, all excerpt citations, other tool citations)."""
    by_id: dict[int, str] = {}
    excerpts: list[str] = []
    other: list[str] = []
    for text in tool_result_texts(messages):
        try:
            data = json.loads(text)
        except (TypeError, ValueError):
            continue
        if isinstance(data, dict) and isinstance(data.get("excerpts"), list):
            by_id = {}  # ids restart at 1 for every search; the latest search wins
            for ex in data["excerpts"]:
                label = ex.get("citation", "")
                if ex.get("source_url"):
                    label = f"{label} — {ex['source_url']}"
                if isinstance(ex.get("id"), int) and label:
                    by_id[ex["id"]] = label
                    excerpts.append(label)
        _walk_citations(data, other)
    return by_id, excerpts, other


def _unique(items: list[str]) -> list[str]:
    seen: set[str] = set()
    return [i for i in items if not (i in seen or seen.add(i))]


def sources_footer(answer: str, messages: list[dict]) -> str:
    by_id, excerpts, other = collect(messages)
    lines: list[str] = []
    markers = sorted({int(n) for n in MARKER.findall(answer or "")} & set(by_id))
    if markers:
        lines += [f"[{n}] {by_id[n]}" for n in markers]
    elif excerpts:
        lines += _unique(excerpts)
    lines += [c for c in _unique(other) if c not in "\n".join(lines)]
    lines = lines[:MAX_SOURCES]
    if not lines:
        return ""
    return "\n\n**Sources**\n" + "\n".join(f"- {line}" for line in lines)
