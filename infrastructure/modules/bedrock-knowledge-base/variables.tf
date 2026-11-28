variable "name" {
  description = "Knowledge base name."
  type        = string

  validation {
    condition     = can(regex("^[0-9a-zA-Z][_-]?([0-9a-zA-Z][_-]?){0,99}$", var.name))
    error_message = "name must be 1-100 chars: letters, digits, single '-' or '_' separators."
  }
}

variable "description" {
  description = "Knowledge base description."
  type        = string
  default     = "Vehicle owner documentation (RAG)"
}

variable "role_arn" {
  description = "Bedrock KB service role ARN (iam module output knowledge_base_role_arn)."
  type        = string
}

variable "embedding_model_id" {
  description = "Bedrock embedding model ID."
  type        = string
  default     = "amazon.titan-embed-text-v2:0"
}

variable "embedding_dimensions" {
  description = "Embedding dimensions; must equal the vector index dimension."
  type        = number
  default     = 1024
}

variable "vector_index_arn" {
  description = "S3 Vectors index ARN. The index must declare AMAZON_BEDROCK_TEXT and AMAZON_BEDROCK_METADATA as non-filterable."
  type        = string
}

variable "docs_bucket_arn" {
  description = "General purpose S3 bucket ARN holding the documents (same region)."
  type        = string
}

variable "inclusion_prefixes" {
  description = "S3 prefixes to ingest."
  type        = list(string)
  default     = ["manuals/"]
}

variable "chunk_max_tokens" {
  description = "Fixed-size chunk length in tokens (ADR-0014: ~200 performed best in the 2a lab)."
  type        = number
  default     = 200

  validation {
    condition     = var.chunk_max_tokens >= 20 && var.chunk_max_tokens <= 8192
    error_message = "chunk_max_tokens must be between 20 and 8192."
  }
}

variable "chunk_overlap_percentage" {
  description = "Overlap between adjacent chunks, percent (1-99; FIXED_SIZE requires a value)."
  type        = number
  default     = 10

  validation {
    condition     = var.chunk_overlap_percentage >= 1 && var.chunk_overlap_percentage <= 99
    error_message = "chunk_overlap_percentage must be between 1 and 99."
  }
}

variable "data_deletion_policy" {
  description = "DELETE removes this data source's vectors when the data source is deleted; RETAIN keeps them."
  type        = string
  default     = "DELETE"

  validation {
    condition     = contains(["DELETE", "RETAIN"], var.data_deletion_policy)
    error_message = "data_deletion_policy must be DELETE or RETAIN."
  }
}

variable "tags" {
  description = "Additional tags."
  type        = map(string)
  default     = {}
}
