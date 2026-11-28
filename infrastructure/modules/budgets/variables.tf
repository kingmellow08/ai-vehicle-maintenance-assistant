variable "name_prefix" {
  description = "Prefix for the budget name."
  type        = string
}

variable "monthly_limit_usd" {
  description = "Monthly cost budget in USD."
  type        = number

  validation {
    condition     = var.monthly_limit_usd > 0
    error_message = "monthly_limit_usd must be greater than 0."
  }
}

variable "alert_emails" {
  description = "Email addresses notified on threshold breach."
  type        = list(string)
  sensitive   = true

  validation {
    condition     = length(var.alert_emails) >= 1 && length(var.alert_emails) <= 10 && alltrue([for e in var.alert_emails : can(regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$", e))])
    error_message = "Provide 1-10 valid email addresses."
  }
}

variable "actual_thresholds_percent" {
  description = "Percent-of-budget thresholds for ACTUAL spend alerts."
  type        = list(number)
  default     = [50, 80, 100]
}

variable "forecasted_thresholds_percent" {
  description = "Percent-of-budget thresholds for FORECASTED spend alerts."
  type        = list(number)
  default     = [100]
}

variable "cost_filters" {
  description = "Optional cost filters, e.g. { Service = [\"Amazon Bedrock\"] }. Empty = whole account."
  type        = map(list(string))
  default     = {}
}

variable "tags" {
  description = "Additional tags."
  type        = map(string)
  default     = {}
}
