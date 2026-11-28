# 0012 — S3 Vectors full-text / hybrid search (finding + proposal)

- Status: **Proposed. User decision needed** (the Phase 2a semantic baseline proceeds regardless)
- Date: 2026-11-26

## Context
ADR-0001 recorded "semantic search only, no hybrid" for S3 Vectors. The current API (boto3 1.44.12, verified 2026-11-26) adds:
- `CreateIndex.metadataConfiguration.textSearchConfigurations`: up to 10 metadata keys made full-text searchable (BM25 analyzer, languages en/fr/es/…).
- `QueryVectors.queryTexts` (full-text only, or hybrid with `queryVector`), `returnScores` (BM25 per key, RRF `fused` score), and `queryMode` `CLASSIC|ENHANCED`.
- `ENHANCED` indexes (the default for buckets created on or after 2026-09-30): metadata pre-filtering, 40 KB filterable / 100 KB total metadata per vector.

The AWS docs page for **Bedrock Knowledge Bases on S3 Vectors** still states "semantic search only", so the managed KB path (Phase 2b) does not use it.

Terraform: `hashicorp/aws` 6.74.0 `aws_s3vectors_index` has **no** text-search argument. `hashicorp/awscc` 1.111.0 `awscc_s3vectors_index` **does** (`metadata_configuration.text_search_configurations`).

## Why it matters here
Owner's manuals are full of exact tokens that embeddings handle poorly: `0W-16`, `A25A-FKS`, "Maintenance Minder code B13", warning-light names. Hybrid retrieval (BM25 + vectors, fused with RRF) usually helps exact-term queries.

## Options
1. **Do nothing (semantic only).** Simplest, and matches the KB path.
2. **Add a 4th lab index with `text` full-text searchable**, created through the AWSCC provider in the `s3-vectors` module, and add "semantic vs hybrid" to the Phase 2a comparison. Cost: cents. Complexity: a second provider in one module.
3. Same as 2, but if hybrid clearly wins, consider the hand-built retriever (not the managed KB) for production. That trades managed ingestion for retrieval quality.

## Recommendation
Option 2: it's cheap, highly educational, and measured rather than assumed. Decide after seeing the semantic baseline.

## Consequence for ADR-0001
ADR-0001's "no hybrid" statement is outdated for direct S3 Vectors use. It still holds for Bedrock KB on S3 Vectors.
