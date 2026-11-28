# Module: bedrock-knowledge-base

A Bedrock Knowledge Base (`VECTOR`) backed by an **S3 Vectors** index, plus one **S3 data source** with fixed-size chunking.

- The embedding model and dimensions must match the vector index (Titan Text Embeddings V2, 1024-d).
- The index must declare `AMAZON_BEDROCK_TEXT` and `AMAZON_BEDROCK_METADATA` as **non-filterable** (AWS requirement). Custom metadata per vector is limited to **1 KB / 35 keys** with S3 Vectors.
- Chunking (`FIXED_SIZE`, default 200 tokens / 10% overlap, from ADR-0014) and parsing are **force-new**. Changing them replaces the data source (`DELETE` policy removes its vectors), so re-run ingestion afterwards.
- Default parser (text). Foundation-model / Data Automation parsing for complex tables is a later, measured option.

**Not done by Terraform:** uploading documents and running ingestion jobs (`scripts/kb_sync.py`). The KB retrieves nothing until ingestion completes.

## Inputs
`name`, `description`, `role_arn`, `embedding_model_id`, `embedding_dimensions`, `vector_index_arn`, `docs_bucket_arn`, `inclusion_prefixes`, `chunk_max_tokens`, `chunk_overlap_percentage`, `data_deletion_policy`, `tags`

## Outputs
`knowledge_base_id`, `knowledge_base_arn`, `data_source_id`
