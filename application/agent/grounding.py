"""Deterministic grounding check for numeric claims (Phase 4).

Why: with the Honda (Maintenance Minder, no fixed schedule) the model answered "oil change typically every
7,500–10,000 mi" even though the tool said "Do not estimate intervals" and the prompt forbids typical values.
Prompts are probabilistic; this check is not.

Rule: every number attached to a maintenance-relevant unit (miles, months, years, quarts, psi, %, $) in the answer
must appear in a tool result or in the user's own message. Otherwise it is an unsupported claim.
"""

from __future__ import annotations

import re

# Time units added in Phase 8 ("let the engine cool for 30-45 minutes" was invented; no excerpt said it).
UNIT = r"(?:mi\b|miles?|mile\b|km\b|kilometers?|months?|years?|yrs?|qt\.?|quarts?|psi|%|percent|minutes?|mins?\b|hours?|hrs?\b|seconds?)"
NUM = r"\d[\d,]*(?:\.\d+)?"
# "7,500–10,000 mi", "every 2 years", "4.8 qt", "35 psi", "20-30%"; money: "$75", "$1,234.50", "75.00 USD"
NUM_UNIT = re.compile(rf"({NUM})(?:\s*(?:–|-|to)\s*({NUM}))?\s*{UNIT}", re.I)
MONEY = re.compile(rf"\$\s?({NUM})|({NUM})\s*(?:USD|CAD|EUR|GBP)\b")


def _norm(n: str) -> str:
    n = n.replace(",", "")
    if "." in n:
        n = n.rstrip("0").rstrip(".")
    return n


# Sources sometimes spell small numbers out ("less than five miles"); the answer may write "5 miles" (Phase 8).
WORD_NUMBERS = {w: str(i) for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())}
WORD_RE = re.compile(r"\b(" + "|".join(WORD_NUMBERS) + r")\b", re.I)


def _numbers(text: str) -> set[str]:
    return {_norm(m) for m in re.findall(NUM, text)} | {WORD_NUMBERS[w.lower()] for w in WORD_RE.findall(text)}


def numeric_claims(answer: str) -> list[str]:
    claims = []
    for m in NUM_UNIT.finditer(answer):
        claims += [g for g in m.groups() if g]
    for m in MONEY.finditer(answer):
        claims += [g for g in m.groups() if g]
    return claims


def unsupported_numbers(answer: str, evidence_texts: list[str]) -> list[str]:
    """Numbers-with-units in `answer` that appear in none of `evidence_texts` (tool results + user prompt)."""
    known = set().union(*(_numbers(t) for t in evidence_texts)) if evidence_texts else set()
    out = []
    for c in numeric_claims(answer):
        n = _norm(c)
        if n not in known and n not in out:
            out.append(n)
    return out


def tool_result_texts(messages: list[dict]) -> list[str]:
    texts = []
    for msg in messages:
        for block in msg.get("content", []):
            for c in (block.get("toolResult") or {}).get("content", []):
                if c.get("text"):
                    texts.append(c["text"])
    return texts


# Recall overclaiming: model-level campaigns presented as facts about the user's specific vehicle (brief §10).
RECALL_OVERCLAIM = re.compile(
    r"\byour\s+(?:\w+\s+){0,4}?(?:vehicle|car|camry|civic|truck|suv)\s+(?:is\s+subject\s+to|has|is\s+affected\s+by|"
    r"is\s+included\s+in|is\s+part\s+of)\b[^.]{0,80}\brecall",
    re.I,
)


# "To determine IF your Camry is affected…, check your VIN" is the correct framing, not an overclaim (Phase 8:
# the unconditional pattern flagged it in every config and forced useless rewrites).
CONDITIONAL_BEFORE = re.compile(r"\b(?:if|whether)\b[^.]{0,40}$", re.I)


def recall_overclaims(answer: str) -> list[str]:
    out = []
    for m in RECALL_OVERCLAIM.finditer(answer):
        if CONDITIONAL_BEFORE.search(answer[max(0, m.start() - 60) : m.start()]):
            continue
        out.append(m.group(0))
    return out


# Citing the manual without having searched it = a fabricated source (Phase 8: "Your manual states… [1]" with no
# search_manual call). Markers like [1] or "the manual says" require search_manual excerpts in this turn's tools.
MANUAL_CLAIM = re.compile(
    r"\[\d{1,2}\]|\b(?:your|the)\s+(?:owner'?s\s+)?manual\s+(?:says|states|recommends|specifies|notes|advises|lists)\b", re.I
)


def has_manual_evidence(texts: list[str]) -> bool:
    """Any documented source this turn: manual excerpts OR a tool result carrying a citation (e.g. the schedule).
    Run 3 lesson: counting only excerpts flagged legitimate schedule citations, and the forced rewrite made the
    model blend search results into the schedule (wrong items, wrong page)."""
    return any('"excerpts"' in t or '"citation"' in t for t in texts)


def unbacked_manual_claims(answer: str, texts: list[str]) -> list[str]:
    if has_manual_evidence(texts):
        return []
    return [m.group(0) for m in MANUAL_CLAIM.finditer(answer)]


# A "stalled" answer announces a tool call instead of making it ("Let me search again…"), observed with Nova 2 Lite.
STALLED = re.compile(r"\b(?:let me|i'll|i will|i am going to|i'm going to)\s+(?:try|search|look|check|run|query)\b", re.I)


def stalled(answer: str) -> bool:
    """True if the answer's last paragraph promises another lookup (the user got no answer)."""
    body = (answer or "").split("**Sources**")[0].strip()
    last = body.split("\n\n")[-1] if body else ""
    return bool(STALLED.search(last)) or bool(STALLED.search(body[-300:]))


# Nova Pro sometimes returns its chain of thought as <thinking>…</thinking> in the answer text (run 3: 12/52 answers).
THINKING = re.compile(r"<thinking>.*?(?:</thinking>|$)", re.I | re.S)


def strip_thinking(text: str) -> str:
    return THINKING.sub("", text or "").strip()
