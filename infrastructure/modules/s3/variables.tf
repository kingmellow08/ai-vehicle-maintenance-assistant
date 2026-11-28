variable "bucket_name_prefix" {
  description = "Bucket name, or prefix when append_account_region_suffix is true. Lowercase letters, digits and hyphens."
  type        = string

  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9-]{1,40}[a-z0-9]$", var.bucket_name_prefix))
    error_message = "bucket_name_prefix must be 3-42 chars of lowercase letters, digits or hyphens, starting and ending alphanumeric (suffix needs ~21 chars of the 63 limit)."
  }
}

variable "append_account_region_suffix" {
  description = "Append -<account_id>-<region> to make the bucket name globally unique."
  type        = bool
  default     = true
}

variable "purpose" {
  description = "Short description of what the bucket stores; added as a Purpose tag."
  type        = string
}

variable "versioning_enabled" {
  description = "Enable object versioning (recommended; required for Terraform state)."
  type        = bool
  default     = true
}

variable "noncurrent_version_expiration_days" {
  description = "Days after which noncurrent object versions are permanently deleted."
  type        = number
  default     = 30

  validation {
    condition     = var.noncurrent_version_expiration_days >= 1
    error_message = "noncurrent_version_expiration_days must be >= 1."
  }
}

variable "kms_key_arn" {
  description = "Customer-managed KMS key ARN for SSE-KMS. null = SSE-S3 (AES256, Amazon S3 managed keys, no extra cost)."
  type        = string
  default     = null
}

variable "force_destroy" {
  description = "Allow terraform destroy to delete a non-empty bucket. Keep false for state buckets."
  type        = bool
  default     = false
}

variable "additional_policy_json" {
  description = "Optional extra bucket policy JSON merged with the TLS-enforcement statements."
  type        = string
  default     = null
}

variable "tags" {
  description = "Additional tags for the bucket (provider default_tags are applied automatically)."
  type        = map(string)
  default     = {}
}
