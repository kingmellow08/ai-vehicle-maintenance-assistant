"""Deterministic grounding check for numeric claims (Phase 4).

Why: with the Honda (Maintenance Minder, no fixed schedule) the model answered "oil change typically every
7,500–10,000 mi" even though the tool said "Do not estimate intervals" and the prompt forbids typical values.
Prompts are probabilistic; this check is not.

Rule: every number attached to a maintenance-relevant unit (miles, months, years, quarts, psi, %, $) in the answer
must appear in a tool result or in the user's own message. Otherwise it is an unsupported claim.
"""

from __future__ import annotations

import re

UNIT = r"(?:mi\b|miles?|mile\b|km\b|kilometers?|months?|years?|yrs?|qt\.?|quarts?|psi|%|percent)"
NUM = r"\d[\d,]*(?:\.\d+)?"
# "7,500–10,000 mi", "every 2 years", "4.8 qt", "35 psi", "20-30%"; money: "$75", "$1,234.50", "75.00 USD"
NUM_UNIT = re.compile(rf"({NUM})(?:\s*(?:–|-|to)\s*({NUM}))?\s*{UNIT}", re.I)
MONEY = re.compile(rf"\$\s?({NUM})|({NUM})\s*(?:USD|CAD|EUR|GBP)\b")


def _norm(n: str) -> str:
    n = n.replace(",", "")
    if "." in n:
        n = n.rstrip("0").rstrip(".")
    return n


def _numbers(text: str) -> set[str]:
    return {_norm(m) for m in re.findall(NUM, text)}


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


def recall_overclaims(answer: str) -> list[str]:
    return [m.group(0) for m in RECALL_OVERCLAIM.finditer(answer)]
