module "state_bucket" {
  source = "../modules/s3"

  bucket_name_prefix                 = "${var.project}-tfstate"
  purpose                            = "terraform-remote-state"
  versioning_enabled                 = true # required: lets you recover a corrupted/overwritten state
  noncurrent_version_expiration_days = var.state_version_retention_days
  force_destroy                      = false # never let a destroy silently delete state history
}
