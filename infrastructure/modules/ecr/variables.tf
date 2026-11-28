variable "repository_name" {
  description = "ECR repository name, e.g. avma-dev-agent."
  type        = string

  validation {
    condition     = can(regex("^[a-z0-9]+(?:[._-][a-z0-9]+)*(?:/[a-z0-9]+(?:[._-][a-z0-9]+)*)*$", var.repository_name))
    error_message = "repository_name must be lowercase and use only letters, digits, '.', '_', '-' and '/' separators."
  }
}

variable "image_tag_mutability" {
  description = "IMMUTABLE prevents overwriting a tag (e.g. a git SHA) with a different image."
  type        = string
  default     = "IMMUTABLE"

  validation {
    condition     = contains(["MUTABLE", "IMMUTABLE"], var.image_tag_mutability)
    error_message = "image_tag_mutability must be MUTABLE or IMMUTABLE."
  }
}

variable "scan_on_push" {
  description = "Run ECR basic vulnerability scanning on every push (no additional charge)."
  type        = bool
  default     = true
}

variable "kms_key_arn" {
  description = "Customer-managed KMS key ARN. null = AES256 (AWS managed encryption)."
  type        = string
  default     = null
}

variable "max_image_count" {
  description = "Number of most recent images to retain."
  type        = number
  default     = 5

  validation {
    condition     = var.max_image_count >= 1 && var.max_image_count <= 1000
    error_message = "max_image_count must be between 1 and 1000."
  }
}

variable "untagged_image_expiry_days" {
  description = "Days after which untagged images expire."
  type        = number
  default     = 1

  validation {
    condition     = var.untagged_image_expiry_days >= 1
    error_message = "untagged_image_expiry_days must be >= 1."
  }
}

variable "force_delete" {
  description = "Allow terraform destroy to delete the repository even if it contains images."
  type        = bool
  default     = false
}

variable "tags" {
  description = "Additional tags."
  type        = map(string)
  default     = {}
}
