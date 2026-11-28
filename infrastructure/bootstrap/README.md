# Bootstrap: remote state bucket

Creates the S3 bucket that stores Terraform state for every environment (ADR-0009). It reuses `modules/s3`: versioned, SSE-S3, private, and TLS-only.

Locking uses **S3 native lockfiles** (`use_lockfile = true`, Terraform ≥ 1.10), so no DynamoDB lock table is needed.

```bash
cd infrastructure/bootstrap
terraform init
terraform plan -out=tfplan      # review
terraform apply tfplan          # only after approval
terraform output -raw backend_hcl > ../environments/dev/backend.hcl
```

This configuration keeps its own state **locally** (`terraform.tfstate`, gitignored). Back it up, or import the bucket again if it's lost: `terraform import module.state_bucket.aws_s3_bucket.this <bucket>`.
