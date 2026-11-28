# 0016 — Deterministic grounding check for numeric claims

- Status: Accepted (2026-11-27)

## Context
Prompts tell the model never to invent intervals, quantities or costs, and never to do arithmetic itself. On Nova 2 Lite (temporary fallback model) we still observed, live:
- Honda Civic (Maintenance Minder, no fixed schedule): "oil change typically every 7,500–10,000 mi; filters every 2 years or 20,000–30,000 mi". The tool had returned `schedule_available: false` and "Do not estimate intervals".
- Camry, "what's due at 60,000 miles?": "29,900 miles away" (the model subtracted 30,100 from 60,000 itself).

## Decision
After every agent turn, `application/agent/grounding.py` extracts each **number attached to a maintenance unit** (mi/miles/km, months, years, qt, psi, %, $ / ISO currency) from the answer and checks it appears in a **tool result or the user's own message**. If any don't, the agent gets **one** automatic rewrite request naming those values. The response carries `grounding: {unsupported_numbers, rewritten, unsupported_after_rewrite}` for observability (Phase 8 metric: unsupported-claim rate).

## Results (live, 2026-11-27)
- Caught and rewrote "29,900" (model arithmetic); the final answer was clean.
- No false positives on correct answers (30k schedule, $214.00 / $289.00 totals, Maintenance Minder guidance).

## Limitations
- Only **numeric** claims are checked. Prose claims ("code B typically means…") need an LLM judge or citation-span checking (Phase 8).
- A number that happens to appear somewhere in tool output passes even if it's used in the wrong context.
- One rewrite costs an extra model call (~1–2 s) but only on violations.
