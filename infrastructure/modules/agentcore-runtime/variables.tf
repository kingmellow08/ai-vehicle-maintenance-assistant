variable "name" {
  description = "Agent runtime name: letters, digits, underscores (no hyphens)."
  type        = string

  validation {
    condition     = can(regex("^[a-zA-Z][a-zA-Z0-9_]{0,47}$", var.name))
    error_message = "name must start with a letter; letters, digits and underscores only; max 48 chars."
  }
}

variable "description" {
  description = "Runtime description."
  type        = string
  default     = "AI Vehicle Maintenance Assistant agent (Strands)"
}

variable "role_arn" {
  description = "Execution role ARN (iam module output agentcore_runtime_role_arn)."
  type        = string
}

variable "container_uri" {
  description = "ECR image URI with an immutable tag, e.g. <acct>.dkr.ecr.us-east-1.amazonaws.com/avma-dev-agent:<git-sha>. Must be linux/arm64."
  type        = string

  validation {
    condition     = can(regex("^[0-9]{12}\\.dkr\\.ecr\\.[a-z0-9-]+\\.amazonaws\\.com/.+:.+$", var.container_uri))
    error_message = "container_uri must be an ECR image URI with an explicit tag."
  }
}

variable "environment_variables" {
  description = "Non-secret configuration for the agent (model ID, KB ID, thresholds). Never put secrets here."
  type        = map(string)
  default     = {}
}

variable "idle_session_timeout_seconds" {
  description = "Idle session timeout. Lower = cheaper (memory is billed while a session lives)."
  type        = number
  default     = 300
}

variable "max_lifetime_seconds" {
  description = "Maximum lifetime of a runtime session in seconds."
  type        = number
  default     = 3600
}

variable "tags" {
  description = "Additional tags."
  type        = map(string)
  default     = {}
}

variable "log_retention_in_days" {
  description = "Retention for the runtime's DEFAULT-endpoint log group."
  type        = number
  default     = 14
}
