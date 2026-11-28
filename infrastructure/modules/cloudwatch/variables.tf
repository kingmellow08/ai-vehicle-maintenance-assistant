variable "log_groups" {
  description = "Log groups keyed by logical name. retention_in_days falls back to default_retention_in_days."
  type = map(object({
    name              = string
    retention_in_days = optional(number)
    log_group_class   = optional(string, "STANDARD")
  }))

  validation {
    condition     = alltrue([for g in values(var.log_groups) : contains(["STANDARD", "INFREQUENT_ACCESS"], g.log_group_class)])
    error_message = "log_group_class must be STANDARD or INFREQUENT_ACCESS."
  }

  validation {
    condition = alltrue([for g in values(var.log_groups) : g.retention_in_days == null ? true : contains(
      [1, 3, 5, 7, 14, 30, 60, 90, 120, 150, 180, 365, 400, 545, 731, 1096, 1827, 2192, 2557, 2922, 3288, 3653],
    g.retention_in_days)])
    error_message = "retention_in_days must be a value supported by CloudWatch Logs (1, 3, 5, 7, 14, 30, 60, 90, ...)."
  }
}

variable "default_retention_in_days" {
  description = "Default log retention in days."
  type        = number
  default     = 14

  validation {
    condition = contains(
      [1, 3, 5, 7, 14, 30, 60, 90, 120, 150, 180, 365, 400, 545, 731, 1096, 1827, 2192, 2557, 2922, 3288, 3653],
    var.default_retention_in_days)
    error_message = "default_retention_in_days must be a value supported by CloudWatch Logs."
  }
}

variable "kms_key_arn" {
  description = "Optional customer-managed KMS key for log encryption. null = CloudWatch Logs service-managed encryption."
  type        = string
  default     = null
}

variable "tags" {
  description = "Additional tags."
  type        = map(string)
  default     = {}
}
