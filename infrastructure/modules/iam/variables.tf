variable "name_prefix" {
  description = "Prefix for IAM role names, e.g. avma-dev."
  type        = string

  validation {
    condition     = can(regex("^[a-zA-Z0-9+=,.@_-]{1,30}$", var.name_prefix))
    error_message = "name_prefix must be 1-30 IAM-safe characters (role names are limited to 64)."
  }
}

variable "ecr_repository_arn" {
  description = "ARN of the agent image repository the Runtime may pull from."
  type        = string
}

variable "agent_runtime_name_prefix" {
  description = "Prefix of the AgentCore Runtime name (letters, digits, underscores; no hyphens). Scopes log-group and workload-identity permissions."
  type        = string

  validation {
    condition     = can(regex("^[a-zA-Z][a-zA-Z0-9_]{0,40}$", var.agent_runtime_name_prefix))
    error_message = "agent_runtime_name_prefix must start with a letter and contain only letters, digits and underscores."
  }
}

variable "bedrock_inference_profile_ids" {
  description = "Cross-region inference profile IDs the agent may invoke, e.g. us.anthropic.claude-haiku-5-5."
  type        = list(string)

  validation {
    condition     = length(var.bedrock_inference_profile_ids) > 0
    error_message = "Provide at least one inference profile ID."
  }
}

variable "bedrock_foundation_model_ids" {
  description = "Foundation model IDs backing the inference profiles, e.g. anthropic.claude-haiku-5-5."
  type        = list(string)

  validation {
    condition     = length(var.bedrock_foundation_model_ids) > 0
    error_message = "Provide at least one foundation model ID."
  }
}

variable "custom_metric_namespaces" {
  description = "Extra CloudWatch metric namespaces the agent may publish to via PutMetricData."
  type        = list(string)
  default     = []
}

variable "dynamodb_table_arns" {
  description = "Table ARNs for the application tables."
  type = object({
    vehicles            = string
    maintenance_records = string
    reminders           = string
    pending_actions     = string
  })
}

variable "dynamodb_index_arns" {
  description = "Index ARN patterns (<table-arn>/index/*) for tables that have GSIs."
  type = object({
    maintenance_records = string
    reminders           = string
  })
}

variable "lambda_log_group_arns" {
  description = "Map of Lambda role key => its pre-created log group ARN. Keys: read_tools, write_proposals, recall_tool, action_executor."
  type        = map(string)

  validation {
    condition     = alltrue([for k in keys(var.lambda_log_group_arns) : contains(["read_tools", "write_proposals", "recall_tool", "action_executor"], k)])
    error_message = "Allowed keys: read_tools, write_proposals, recall_tool, action_executor."
  }
}

variable "tags" {
  description = "Additional tags for IAM roles."
  type        = map(string)
  default     = {}
}

variable "knowledge_base" {
  description = "When set, creates the Bedrock Knowledge Base service role. docs_prefixes are S3 key prefixes (e.g. \"manuals/\")."
  type = object({
    embedding_model_id = string
    docs_bucket_arn    = string
    docs_prefixes      = list(string)
    vector_index_arn   = string
  })
  default = null

  validation {
    condition     = var.knowledge_base == null || alltrue([for p in try(var.knowledge_base.docs_prefixes, []) : endswith(p, "/")])
    error_message = "docs_prefixes must end with '/'."
  }
}

variable "knowledge_base_arns" {
  description = "Knowledge base ARNs the agent runtime may Retrieve from (Phase 3)."
  type        = list(string)
  default     = []
}

variable "gateway_target_function_names" {
  description = "Lambda function names the AgentCore Gateway may invoke (creates the gateway role when non-empty)."
  type        = list(string)
  default     = []
}

variable "gateway_arns" {
  description = "Gateway ARNs the agent runtime may invoke (adds InvokeGateway + vehicles GetItem when non-empty)."
  type        = list(string)
  default     = []
}

variable "memory_arns" {
  description = "AgentCore Memory ARNs the runtime may read/write events and records in (Phase 6)."
  type        = list(string)
  default     = []
}
