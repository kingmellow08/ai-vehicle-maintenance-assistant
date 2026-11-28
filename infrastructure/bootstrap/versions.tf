terraform {
  required_version = ">= 1.10.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.74"
    }
  }

  # Bootstrap intentionally uses LOCAL state: it creates the bucket that every
  # other configuration uses as its backend (chicken-and-egg).
}
