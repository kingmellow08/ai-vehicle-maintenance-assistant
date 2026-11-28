output "state_bucket_name" {
  description = "Name of the Terraform state bucket."
  value       = module.state_bucket.bucket_name
}

output "backend_hcl" {
  description = "Paste into infrastructure/environments/dev/backend.hcl (gitignored)."
  value       = <<-EOT
    bucket       = "${module.state_bucket.bucket_name}"
    key          = "avma/dev/terraform.tfstate"
    region       = "${var.aws_region}"
    encrypt      = true
    use_lockfile = true
  EOT
}
