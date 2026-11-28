variable "name_prefix" {
  description = "Prefix for resource names, e.g. avma-dev."
  type        = string
}

variable "region" {
  description = "Region shown in dashboard widgets."
  type        = string
}

variable "metrics_namespace" {
  description = "Namespace of the agent's EMF metrics (application/agent/metrics.py)."
  type        = string
  default     = "AVMA"
}

variable "service_name" {
  description = "Value of the Service dimension (the runtime's OTEL_SERVICE_NAME)."
  type        = string
}

variable "lambda_function_names" {
  description = "Tool / executor Lambda names, keyed by role."
  type        = map(string)

  validation {
    condition     = length(var.lambda_function_names) > 0 && length(var.lambda_function_names) <= 10
    error_message = "Provide 1-10 Lambda function names (metric math alarms allow at most 10 metrics here)."
  }
}

variable "alert_emails" {
  description = "Addresses subscribed to alarm notifications (each must click the AWS confirmation email)."
  type        = list(string)
  default     = []
  sensitive   = true
}

variable "latency_p90_threshold_ms" {
  description = "Alarm when p90 answer latency exceeds this for 15 minutes."
  type        = number
  default     = 20000
}

variable "identity_override_threshold" {
  description = "Alarm when this many identity overrides happen within 5 minutes."
  type        = number
  default     = 3
}

variable "lambda_error_threshold" {
  description = "Alarm when tool Lambda errors in 5 minutes reach this number."
  type        = number
  default     = 1
}

variable "kms_key_arn" {
  description = "Customer-managed KMS key for the alert topic. null = no topic encryption (see main.tf for why)."
  type        = string
  default     = null
}

variable "tags" {
  description = "Additional tags."
  type        = map(string)
  default     = {}
}
