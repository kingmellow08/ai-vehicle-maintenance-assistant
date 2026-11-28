variable "resource_policy_name" {
  description = "Name of the account-level CloudWatch Logs resource policy that lets X-Ray write spans."
  type        = string
  default     = "avma-transaction-search"
}
