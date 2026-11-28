variable "name" {
  description = "Memory name (letters, digits, underscores)."
  type        = string

  validation {
    condition     = can(regex("^[a-zA-Z][a-zA-Z0-9_]{0,47}$", var.name))
    error_message = "name must start with a letter; letters, digits and underscores only."
  }
}

variable "description" {
  description = "Memory description."
  type        = string
  default     = "Conversation memory: per-user preferences and session summaries (not vehicle facts)"
}

variable "event_expiry_days" {
  description = "Days before short-term conversation events expire (7-365)."
  type        = number
  default     = 30

  validation {
    condition     = var.event_expiry_days >= 7 && var.event_expiry_days <= 365
    error_message = "event_expiry_days must be between 7 and 365."
  }
}

variable "kms_key_arn" {
  description = "Customer-managed KMS key. null = AWS managed encryption."
  type        = string
  default     = null
}

variable "strategies" {
  description = "Built-in long-term strategies keyed by strategy name. Templates must contain {actorId} (per-user isolation)."
  type = map(object({
    type               = string
    description        = string
    namespace_template = string
  }))

  validation {
    condition     = alltrue([for s in values(var.strategies) : contains(["USER_PREFERENCE", "SUMMARIZATION", "SEMANTIC", "EPISODIC"], s.type)])
    error_message = "Only built-in strategy types are supported by this module."
  }

  validation {
    condition     = alltrue([for s in values(var.strategies) : strcontains(s.namespace_template, "{actorId}")])
    error_message = "Every namespace template must include {actorId} so long-term records are isolated per user."
  }
}

variable "tags" {
  description = "Additional tags."
  type        = map(string)
  default     = {}
}
