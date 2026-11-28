# Module: ecr

A private ECR repository for the AgentCore Runtime agent image (ARM64).

- `IMMUTABLE` tags: images are pushed with the git SHA, so a tag always means one exact image and AgentCore points at a reproducible artifact.
- Scan on push (basic scanning), AES256 encryption by default, optional KMS.
- Lifecycle policy: untagged images expire after 1 day, and only the newest `max_image_count` images are kept.

Building and pushing images is done by `scripts/` and the `Makefile`, **not** by Terraform.

## Inputs
`repository_name`, `image_tag_mutability`, `scan_on_push`, `kms_key_arn`, `max_image_count`, `untagged_image_expiry_days`, `force_delete`, `tags`

## Outputs
`repository_name`, `repository_arn`, `repository_url`
