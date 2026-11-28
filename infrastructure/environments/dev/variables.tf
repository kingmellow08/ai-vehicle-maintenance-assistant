variable "aws_region" {
  description = "AWS region for all resources."
  type        = string
  default     = "us-east-1"
}

variable "allowed_account_ids" {
  description = "Account IDs Terraform may operate on (guards against the wrong profile). Set in terraform.tfvars."
  type        = list(string)

  validation {
    condition     = length(var.allowed_account_ids) > 0 && alltrue([for a in var.allowed_account_ids : can(regex("^[0-9]{12}$", a))])
    error_message = "Provide at least one 12-digit account ID."
  }
}

variable "project" {
  description = "Short project identifier used in resource names."
  type        = string
  default     = "avma"

  validation {
    condition     = can(regex("^[a-z][a-z0-9]{1,9}$", var.project))
    error_message = "project must be 2-10 lowercase letters/digits (no hyphens; keeps names short and Runtime-compatible)."
  }
}

variable "environment" {
  description = "Environment name."
  type        = string
  default     = "dev"

  validation {
    condition     = contains(["dev", "test", "prod"], var.environment)
    error_message = "environment must be dev, test or prod."
  }
}

variable "owner" {
  description = "Owner tag (team or handle; not an email address)."
  type        = string
  default     = "platform"
}

variable "cost_center" {
  description = "CostCenter tag."
  type        = string
  default     = "learning"
}

variable "allow_destroy_with_data" {
  description = "Dev convenience: lets terraform destroy remove non-empty buckets/repos and disables DynamoDB deletion protection. Keep false outside dev."
  type        = bool
  default     = false
}

variable "log_retention_in_days" {
  description = "Default CloudWatch Logs retention."
  type        = number
  default     = 14
}

variable "ecr_max_image_count" {
  description = "Number of agent images to retain in ECR."
  type        = number
  default     = 5
}

variable "monthly_budget_usd" {
  description = "Monthly AWS cost budget (alerts only; does not cap spend)."
  type        = number
  default     = 25
}

variable "budget_alert_emails" {
  description = "Budget alert recipients. Set in terraform.tfvars (gitignored)."
  type        = list(string)
  sensitive   = true
}

variable "bedrock_inference_profile_ids" {
  description = "Inference profiles the agent may call (ADR-0008: Haiku for dev, Opus for evaluation)."
  type        = list(string)
  default = [
    "us.anthropic.claude-haiku-5-5",
    "us.anthropic.claude-opus-5-5",
    "us.amazon.nova-2-lite-v1:0", # temporary dev fallback (Claude access blocked)
  ]
}

variable "bedrock_foundation_model_ids" {
  description = "Foundation models behind the inference profiles above."
  type        = list(string)
  default = [
    "anthropic.claude-haiku-5-5",
    "anthropic.claude-opus-5-5",
    "amazon.nova-2-lite-v1:0",
  ]
}

variable "metrics_namespace" {
  description = "Custom CloudWatch metric namespace for application metrics."
  type        = string
  default     = "AVMA"
}

variable "embedding_dimensions" {
  description = "Titan Text Embeddings V2 output dimensions (256, 512 or 1024)."
  type        = number
  default     = 1024

  validation {
    condition     = contains([256, 512, 1024], var.embedding_dimensions)
    error_message = "Titan V2 supports 256, 512 or 1024 dimensions."
  }
}

variable "rag_lab_chunk_configs" {
  description = "Chunking configurations compared in the Phase 2a lab (one index each)."
  type        = list(string)
  default     = ["fixed-200", "fixed-400-overlap", "structure-500"]
}

variable "embedding_model_id" {
  description = "Bedrock embedding model ID used by the Knowledge Base."
  type        = string
  default     = "amazon.titan-embed-text-v2:0"
}

variable "agent_image_tag" {
  description = "Immutable tag of the pushed agent image (git SHA). Empty = don't create the runtime yet."
  type        = string
  default     = ""
}

variable "agent_model_id" {
  description = "Model the hosted agent uses (must be in bedrock_inference_profile_ids)."
  type        = string
  default     = "us.amazon.nova-2-lite-v1:0" # temporary fallback; intended us.anthropic.claude-haiku-5-5 (ADR-0008)
}

variable "agent_tools_mode" {
  description = "Agent data tools: local (in-process, dev) or gateway (MCP via AgentCore Gateway -> Lambda)."
  type        = string
  default     = "local"

  validation {
    condition     = contains(["local", "gateway"], var.agent_tools_mode)
    error_message = "agent_tools_mode must be local or gateway."
  }
}
