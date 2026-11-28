variable "aws_region" {
  description = "Region for the state bucket."
  type        = string
  default     = "us-east-1"
}

variable "project" {
  description = "Short project identifier used in names."
  type        = string
  default     = "avma"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,15}$", var.project))
    error_message = "project must be 2-16 lowercase letters, digits or hyphens."
  }
}

variable "owner" {
  description = "Owner tag value (a team or handle, not an email)."
  type        = string
  default     = "platform"
}

variable "state_version_retention_days" {
  description = "Days to keep noncurrent state versions."
  type        = number
  default     = 90
}
