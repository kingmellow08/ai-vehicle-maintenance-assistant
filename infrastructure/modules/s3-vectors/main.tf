data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

locals {
  bucket_name = "${var.bucket_name_prefix}-${data.aws_caller_identity.current.account_id}-${data.aws_region.current.region}"
  sse_type    = var.kms_key_arn == null ? "AES256" : "aws:kms"
}

resource "aws_s3vectors_vector_bucket" "this" {
  vector_bucket_name = local.bucket_name
  force_destroy      = var.force_destroy

  encryption_configuration {
    sse_type    = local.sse_type
    kms_key_arn = var.kms_key_arn
  }

  tags = merge(var.tags, { Name = local.bucket_name })
}

# Every argument on an index is force-new: changing dimension, metric or the
# non-filterable keys destroys the index AND its vectors (re-ingestion required).
resource "aws_s3vectors_index" "this" {
  for_each = var.indexes

  vector_bucket_name = aws_s3vectors_vector_bucket.this.vector_bucket_name
  index_name         = each.key
  data_type          = "float32"
  dimension          = each.value.dimension
  distance_metric    = each.value.distance_metric

  metadata_configuration {
    non_filterable_metadata_keys = each.value.non_filterable_metadata_keys
  }

  tags = merge(var.tags, { Purpose = each.value.purpose })
}
