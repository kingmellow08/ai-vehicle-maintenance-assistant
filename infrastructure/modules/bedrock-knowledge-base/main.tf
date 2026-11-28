data "aws_region" "current" {}
data "aws_partition" "current" {}

locals {
  embedding_model_arn = "arn:${data.aws_partition.current.partition}:bedrock:${data.aws_region.current.region}::foundation-model/${var.embedding_model_id}"
}

# Knowledge base: embedding model + vector store. Both blocks are force-new.
resource "aws_bedrockagent_knowledge_base" "this" {
  name        = var.name
  description = var.description
  role_arn    = var.role_arn

  knowledge_base_configuration {
    type = "VECTOR"

    vector_knowledge_base_configuration {
      embedding_model_arn = local.embedding_model_arn

      embedding_model_configuration {
        bedrock_embedding_model_configuration {
          dimensions          = var.embedding_dimensions
          embedding_data_type = "FLOAT32"
        }
      }
    }
  }

  storage_configuration {
    type = "S3_VECTORS"

    s3_vectors_configuration {
      index_arn = var.vector_index_arn
    }
  }

  tags = var.tags
}

# S3 data source: what to ingest and how to chunk/parse it. Chunking + parsing are force-new.
resource "aws_bedrockagent_data_source" "s3" {
  knowledge_base_id    = aws_bedrockagent_knowledge_base.this.id
  name                 = "${var.name}-s3"
  description          = "Vehicle documentation under ${join(", ", var.inclusion_prefixes)}"
  data_deletion_policy = var.data_deletion_policy

  data_source_configuration {
    type = "S3"

    s3_configuration {
      bucket_arn         = var.docs_bucket_arn
      inclusion_prefixes = var.inclusion_prefixes
    }
  }

  vector_ingestion_configuration {
    chunking_configuration {
      chunking_strategy = "FIXED_SIZE"

      fixed_size_chunking_configuration {
        max_tokens         = var.chunk_max_tokens
        overlap_percentage = var.chunk_overlap_percentage
      }
    }
  }
}
