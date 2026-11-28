# 0011 — Encryption at rest with service/AWS-managed keys (no CMK in V1)

- Status: Accepted (2026-11-25), user decision
- Date: 2026-11-25

## Decision
No customer-managed KMS key in V1. S3 uses SSE-S3 (AES256), DynamoDB its AWS-owned key (default), ECR AES256, and CloudWatch Logs service-managed encryption. S3 Vectors and AgentCore Memory will use their service defaults in later phases.

## Alternatives
- **One project CMK** (~$1/month plus requests): key-policy control, the ability to revoke all data access by disabling the key, and CloudTrail visibility of every decrypt. Better for production or regulated data.
- **DynamoDB `AWS_MANAGED`** (`aws/dynamodb`): CloudTrail visibility at KMS request cost. One variable (`encryption_mode`) in the dynamodb module.

## Consequences
- $0 for encryption, with everything still encrypted at rest.
- The storage modules (s3, dynamodb, ecr, cloudwatch) already expose a `kms_key_arn` input, so a later move to a CMK is a variable change. Some resources (S3 Vectors index encryption) are force-new, so decide before Phase 2 ingestion if production-like key control matters.
