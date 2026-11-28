# 0010 — Two-stage RAG: hand-built pipeline, then managed Bedrock KB

- Status: Accepted (2026-11-25)
- Date: 2026-11-25

## Context
The learning goal is to *see* chunking, overlap, embeddings, similarity, top-K, and filtering. A managed KB hides most of that, and its `chunking_strategy` is force-new, which makes A/B comparisons in Terraform destructive.

## Decision
- **2a:** A Python pipeline in `application/rag/` does extract → chunk (3 configs) → Titan V2 embed → `PutVectors` into short-lived experiment indexes → `QueryVectors` with filter, printing chunks, distances, and metadata.
- **2b:** A managed Bedrock KB (Terraform) with the winning config, used by the agent. Results are compared against 2a.

## Consequences
- Deeper understanding and a fair comparison. Experiment indexes are created and deleted by script (cents), and production infrastructure stays in Terraform.
