# 0001 — Amazon S3 Vectors as the vector store

- Status: Accepted (2026-11-25)
- Date: 2026-11-25

## Context
The KB needs a vector store. The brief prefers S3 Vectors and allows OpenSearch Serverless only for a documented limitation.

## Decision
Use S3 Vectors (`aws_s3vectors_vector_bucket` + `aws_s3vectors_index`, float32, 1024-d, cosine) as Bedrock KB storage (`storage_configuration.type = "S3_VECTORS"`). Both are supported natively in `hashicorp/aws` 6.74.0.

## Alternatives considered
- **OpenSearch Serverless:** hybrid (keyword + vector) search and richer filtering, but a vector collection has a minimum OCU floor that costs far more per month than this project's total infrastructure. No documented limitation in our requirements needs it.
- **Aurora pgvector:** an always-on cluster cost and more to operate.

## Consequences
- Semantic search only **via the Bedrock KB integration**. _Update 2026-11-26:_ direct S3 Vectors now supports full-text and hybrid (BM25 + vector, RRF) search; see ADR-0012.
- Metadata limit for KB use: 1 KB custom metadata and 35 keys per vector, so metadata must stay compact.
- Index settings are force-new. Changing dimension, metric, or non-filterable keys recreates the index and requires re-ingestion.
- Cost: cents per month at this scale.
