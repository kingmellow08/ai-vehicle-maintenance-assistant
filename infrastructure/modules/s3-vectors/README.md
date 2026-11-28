# Module: s3-vectors

An Amazon S3 Vectors **vector bucket** with any number of **vector indexes** (float32, configurable dimension and metric).

Key facts (verified 2026-11-25):
- **Every index setting is force-new.** Changing `dimension`, `distance_metric` or `non_filterable_metadata_keys` destroys the index and all its vectors.
- **Limits:** ≤ 10 non-filterable keys per index; ≤ 50 metadata keys per vector. On `ENHANCED` indexes: ≤ 100 KB total and ≤ 40 KB filterable metadata per vector. On `CLASSIC`: 40 KB and 2 KB.
- New buckets create `ENHANCED` indexes by default. These apply metadata filters **before** the nearest-neighbour search, so a filtered query still returns up to top-K matches.
- Full-text (BM25) and hybrid search (`textSearchConfigurations`) exist in the API but are **not** in `hashicorp/aws` 6.74.0. They are available via `awscc_s3vectors_index` (see ADR-0012).

## Inputs
`bucket_name_prefix`, `indexes` (map of `{dimension, distance_metric, non_filterable_metadata_keys, purpose}`), `kms_key_arn`, `force_destroy`, `tags`

## Outputs
`vector_bucket_name`, `vector_bucket_arn`, `index_arns`
