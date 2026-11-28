variable "name" {
  description = "Gateway name."
  type        = string

  validation {
    condition     = can(regex("^[a-zA-Z0-9-]{1,48}$", var.name))
    error_message = "name: letters, digits and hyphens, max 48 chars."
  }
}

variable "description" {
  description = "Gateway description."
  type        = string
  default     = "Vehicle maintenance tools (MCP)"
}

variable "role_arn" {
  description = "Gateway execution role (may invoke only the target Lambdas)."
  type        = string
}

variable "targets" {
  description = "Targets keyed by target name: Lambda ARN + MCP tool definitions (name, description, inputSchema)."
  type = map(object({
    description = string
    lambda_arn  = string
    tools       = any
  }))
}

variable "tags" {
  description = "Additional tags."
  type        = map(string)
  default     = {}
}
