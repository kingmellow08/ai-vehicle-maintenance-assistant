variable "bucket_name_prefix" {
  description = "Vector bucket name prefix; -<account>-<region> is appended."
  type        = string

  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9-]{1,40}[a-z0-9]$", var.bucket_name_prefix))
    error_message = "bucket_name_prefix must be 3-42 lowercase letters, digits or hyphens."
  }
}

variable "indexes" {
  description = "Vector indexes keyed by index name (3-63 chars, lowercase, digits, hyphens, dots)."
  type = map(object({
    dimension                    = number
    distance_metric              = optional(string, "cosine")
    non_filterable_metadata_keys = list(string)
    purpose                      = optional(string, "rag")
  }))

  validation {
    condition     = alltrue([for k in keys(var.indexes) : can(regex("^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$", k))])
    error_message = "Index names must be 3-63 chars of lowercase letters, digits, '-' or '.'."
  }

  validation {
    condition     = alltrue([for i in values(var.indexes) : i.dimension >= 1 && i.dimension <= 4096])
    error_message = "dimension must be between 1 and 4096."
  }

  validation {
    condition     = alltrue([for i in values(var.indexes) : contains(["cosine", "euclidean"], i.distance_metric)])
    error_message = "distance_metric must be cosine or euclidean."
  }

  validation {
    condition     = alltrue([for i in values(var.indexes) : length(i.non_filterable_metadata_keys) <= 10])
    error_message = "S3 Vectors allows at most 10 non-filterable metadata keys per index."
  }
}

variable "kms_key_arn" {
  description = "Customer-managed KMS key ARN. null = SSE-S3 (AES256)."
  type        = string
  default     = null
}

variable "force_destroy" {
  description = "Delete all indexes and vectors when the bucket is destroyed."
  type        = bool
  default     = false
}

variable "tags" {
  description = "Additional tags."
  type        = map(string)
  default     = {}
}
