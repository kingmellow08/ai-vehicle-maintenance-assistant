variable "package_path" {
  description = "Path to the deployment zip (built by scripts/build_lambda.py, not by Terraform)."
  type        = string
}

variable "runtime" {
  description = "Lambda runtime."
  type        = string
  default     = "python3.13"
}

variable "functions" {
  description = "Functions keyed by logical name."
  type = map(object({
    name        = string
    description = string
    handler     = string
    role_arn    = string
    timeout     = optional(number, 15)
    memory_size = optional(number, 256)
    environment = optional(map(string), {})
  }))

  validation {
    condition     = alltrue([for f in values(var.functions) : f.timeout >= 1 && f.timeout <= 900])
    error_message = "timeout must be 1-900 seconds."
  }
}

variable "common_environment" {
  description = "Environment variables shared by all functions (non-secret configuration only)."
  type        = map(string)
  default     = {}
}

variable "tags" {
  description = "Additional tags."
  type        = map(string)
  default     = {}
}
