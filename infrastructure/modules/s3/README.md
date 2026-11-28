# Module: s3

A private, encrypted, versioned S3 bucket with secure defaults. It is reused for both the **Terraform state bucket** (bootstrap) and the **vehicle documentation bucket** (dev).

What you get:
- `BucketOwnerEnforced` ownership (ACLs disabled) and all four public-access-block settings on.
- SSE-S3 (AES256) by default, or SSE-KMS with a bucket key when `kms_key_arn` is set.
- Versioning, with noncurrent versions expiring after N days. Incomplete multipart uploads are aborted after 7 days.
- A bucket policy that denies non-TLS requests and TLS < 1.2. Extra statements can be merged in via `additional_policy_json`.

## Usage
```hcl
module "docs_bucket" {
  source             = "../../modules/s3"
  bucket_name_prefix = "avma-dev-docs"
  purpose            = "vehicle-documentation"
  force_destroy      = true
}
```

## Inputs
| Name | Type | Default | Description |
|---|---|---|---|
| bucket_name_prefix | string | — | Name or prefix |
| append_account_region_suffix | bool | true | Adds `-<account>-<region>` |
| purpose | string | — | Purpose tag |
| versioning_enabled | bool | true | Object versioning |
| noncurrent_version_expiration_days | number | 30 | Old-version retention |
| kms_key_arn | string | null | null = SSE-S3 |
| force_destroy | bool | false | Allow deleting non-empty bucket |
| additional_policy_json | string | null | Extra policy statements |
| tags | map(string) | {} | Extra tags |

## Outputs
`bucket_name`, `bucket_arn`, `bucket_regional_domain_name`

## IAM notes
The bucket policy only *denies* insecure access. Grants live in identity policies (e.g. the KB service role in Phase 2), which keeps least privilege in one place: the `iam` module.
