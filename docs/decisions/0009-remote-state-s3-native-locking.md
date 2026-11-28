# 0009 — Remote state: S3 backend with native lockfile

- Status: Accepted (2026-11-25)
- Date: 2026-11-25

## Decision
`infrastructure/bootstrap` (local state) creates a versioned, SSE-encrypted, public-access-blocked S3 bucket with TLS-only policy. `environments/dev` uses `backend "s3" { use_lockfile = true }`. S3 native state locking (Terraform ≥ 1.10) removes the need for a DynamoDB lock table.

## Alternatives
- Local state: simplest, but easy to lose.
- DynamoDB lock table: legacy pattern, now deprecated in favour of `use_lockfile`.
