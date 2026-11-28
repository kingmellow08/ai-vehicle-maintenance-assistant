# 0014 — Chunking choice (fixed ~200 tokens) and guard threshold (cosine distance 0.65)

- Status: Accepted (2026-11-26), measured on a small labelled set (see caveats)
- Date: 2026-11-26

## Evidence (scripts/rag_compare.py, 14 answerable + 4 no-answer questions, top-k = 5, metadata filter on)
| Config | hit@1 | hit@5 | MRR | Leak when unfiltered |
|---|---|---|---|---|
| fixed-200 | 0.57 | **1.00** | **0.73** | 6/14 |
| fixed-400-overlap | 0.57 | 0.86 | 0.70 | 6/14 |
| structure-500 | 0.50 | 0.86 | 0.67 | 8/14 |

Guard threshold sweep (correct answers wrongly dropped / no-answer questions wrongly kept):
| Config | 0.55 | 0.60 | 0.65 | 0.70 | 0.75 |
|---|---|---|---|---|---|
| fixed-200 | 4/0 | 1/0 | **0/0** | 0/2 | 0/2 |
| fixed-400-overlap | 4/0 | 3/0 | 1/0 | 1/0 | 0/2 |
| structure-500 | 5/0 | 2/0 | 2/0 | 0/0 | 0/2 |

## Decision
- Prefer **small fixed-size chunks (~200 tokens)**. Phase 2b configures the Bedrock KB data source with `FIXED_SIZE` around 200 tokens.
- Default guard threshold **0.65 cosine distance** for the lab pipeline. Bedrock KB `Retrieve` returns a relevance *score*, not a distance, so the threshold is re-calibrated in 2b.

## Why structure-aware chunking lost (contrary to the Phase 2 concept note)
- Short questions (9–14 tokens) match **short, single-topic chunks** best. Packing whole sections up to 500 tokens (median 440) averaged several topics into one vector.
- Structure-aware chunking is still the right idea for *keeping tables intact*. The 200-token windows happened to keep the key tables together because the tables are small.

## Caveats
- 18 questions is a tiny set: thresholds tuned on it are likely overfit. The 40+-case evaluation in Phase 8 must re-check.
- Two failure classes remain that **chunking cannot fix**:
  1. **Near-duplicate pages:** the W&M maintenance log repeats one template for every 5,000-mile interval (pp.39–53). "What's due at 30,000 miles?" retrieves the 90,000/105,000-mile pages. Mitigations: hybrid search on exact numbers (ADR-0012), or better, the verified structured schedule plus deterministic lookup (Phase 4).
  2. **Icon-only content:** p.91 (warning-light overview) shows lamps as icons, so "check engine light" text isn't there. Retrieval reached the overview, not the explanation on p.500/505.

## Addendum 2026-11-26: managed Knowledge Base
- KB `Retrieve` returns a relevance **score**; the guard uses (1 − score). Measured clean separation at **0.33–0.35** (0 dropped / 0 kept), default **0.34** (`KB_MAX_DISTANCE`). This is ≈ the lab distance ÷ 2, consistent with cosine similarity normalised to 0–1.
- KB with FIXED_SIZE 200 / 10%: hit@1 0.50, hit@5 0.86, MRR 0.64 (lab fixed-200: 0.57 / 1.00 / 0.73).
- Both stacks answer "due at 30,000 miles" wrongly (near-duplicate pages), so **maintenance-schedule answers come from a verified structured schedule (Phase 4)**, not from RAG.
