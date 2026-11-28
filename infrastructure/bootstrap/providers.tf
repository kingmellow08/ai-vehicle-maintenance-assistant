provider "aws" {
  region = var.aws_region

  default_tags {
    tags = {
      Project     = var.project
      Environment = "shared"
      ManagedBy   = "terraform"
      Component   = "bootstrap"
      Owner       = var.owner
    }
  }
}
