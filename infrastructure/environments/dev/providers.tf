provider "aws" {
  region = var.aws_region

  # Guard rail: refuse to run against an unexpected account.
  allowed_account_ids = var.allowed_account_ids

  default_tags {
    tags = {
      Project     = var.project
      Environment = var.environment
      ManagedBy   = "terraform"
      Owner       = var.owner
      CostCenter  = var.cost_center
      Repository  = "ai-vehicle-maintenance-assistant"
    }
  }
}
