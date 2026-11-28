variable "name_prefix" {
  description = "Prefix for table names, e.g. avma-dev. Table name = <name_prefix>-<map key>."
  type        = string

  validation {
    condition     = can(regex("^[a-zA-Z0-9_.-]{1,200}$", var.name_prefix))
    error_message = "name_prefix may contain only letters, digits, '_', '-', '.'."
  }
}

variable "tables" {
  description = <<-EOT
    Tables keyed by logical name. Only key attributes (table + GSI keys) belong in `attributes`;
    DynamoDB is schemaless for every other attribute.
  EOT
  type = map(object({
    hash_key  = string
    range_key = optional(string)
    attributes = list(object({
      name = string
      type = string
    }))
    global_secondary_indexes = optional(list(object({
      name               = string
      hash_key           = string
      range_key          = optional(string)
      projection_type    = optional(string, "ALL")
      non_key_attributes = optional(list(string), [])
    })), [])
    ttl_attribute = optional(string)
  }))

  validation {
    condition = alltrue(flatten([
      for t in values(var.tables) : [for a in t.attributes : contains(["S", "N", "B"], a.type)]
    ]))
    error_message = "Attribute types must be S, N or B."
  }

  validation {
    condition = alltrue([
      for t in values(var.tables) : alltrue(concat(
        [contains([for a in t.attributes : a.name], t.hash_key)],
        t.range_key == null ? [] : [contains([for a in t.attributes : a.name], t.range_key)],
        flatten([for g in t.global_secondary_indexes : concat(
          [contains([for a in t.attributes : a.name], g.hash_key)],
          g.range_key == null ? [] : [contains([for a in t.attributes : a.name], g.range_key)]
        )])
      ))
    ])
    error_message = "Every table and GSI key must be declared in that table's attributes."
  }

  validation {
    condition = alltrue(flatten([
      for t in values(var.tables) : [for g in t.global_secondary_indexes : contains(["ALL", "KEYS_ONLY", "INCLUDE"], g.projection_type)]
    ]))
    error_message = "projection_type must be ALL, KEYS_ONLY or INCLUDE."
  }
}

variable "encryption_mode" {
  description = "AWS_OWNED (default, free), AWS_MANAGED (aws/dynamodb KMS key) or CUSTOMER_MANAGED (requires kms_key_arn)."
  type        = string
  default     = "AWS_OWNED"

  validation {
    condition     = contains(["AWS_OWNED", "AWS_MANAGED", "CUSTOMER_MANAGED"], var.encryption_mode)
    error_message = "encryption_mode must be AWS_OWNED, AWS_MANAGED or CUSTOMER_MANAGED."
  }
}

variable "kms_key_arn" {
  description = "Customer-managed KMS key ARN; required only when encryption_mode = CUSTOMER_MANAGED."
  type        = string
  default     = null

  validation {
    condition     = var.encryption_mode != "CUSTOMER_MANAGED" || var.kms_key_arn != null
    error_message = "kms_key_arn is required when encryption_mode = CUSTOMER_MANAGED."
  }
}

variable "point_in_time_recovery_enabled" {
  description = "Enable continuous backups (PITR)."
  type        = bool
  default     = true
}

variable "point_in_time_recovery_days" {
  description = "PITR recovery window in days (1-35)."
  type        = number
  default     = 7

  validation {
    condition     = var.point_in_time_recovery_days >= 1 && var.point_in_time_recovery_days <= 35
    error_message = "point_in_time_recovery_days must be between 1 and 35."
  }
}

variable "deletion_protection_enabled" {
  description = "Block DeleteTable (recommended outside dev)."
  type        = bool
  default     = true
}

variable "tags" {
  description = "Additional tags for every table."
  type        = map(string)
  default     = {}
}
