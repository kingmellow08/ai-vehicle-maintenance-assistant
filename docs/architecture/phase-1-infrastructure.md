# Phase 1: Infrastructure Foundation

Status: **Applied and verified** (2026-11-25). Bootstrap 7 resources, dev 32 resources. See docs/progress.md for live verification results

Plans (account ID redacted): [`plans/phase-1-bootstrap-plan.txt`](plans/phase-1-bootstrap-plan.txt) (7 to add) · [`plans/phase-1-dev-plan.txt`](plans/phase-1-dev-plan.txt) (32 to add). Both were applied unchanged on 2026-11-25.

---

## 1. What we are building
The non-AI foundation every later phase plugs into:

| Module | Creates | Used from |
|---|---|---|
| `bootstrap` → `modules/s3` | Remote-state bucket (versioned, TLS-only) | All Terraform runs |
| `modules/s3` | `avma-dev-docs-<acct>-<region>`: private bucket for manuals + metadata sidecars | Phase 2 (KB data source) |
| `modules/dynamodb` | `vehicles`, `maintenance-records` (+GSI `by-service-type`), `reminders` (+sparse GSI `open-by-due-date`), `pending-actions` (TTL) | Phases 4–7 |
| `modules/ecr` | `avma-dev-agent` repo: immutable tags, scan on push, keep last 5 | Phase 3 |
| `modules/cloudwatch` | 4 Lambda log groups + `/avma/dev/application`, 14-day retention | Phases 5, 8 |
| `modules/budgets` | `avma-dev-monthly-cost`: $25, alerts at 50/80/100% actual and 100% forecast | Now |
| `modules/iam` | AgentCore Runtime execution role + 4 privilege-scoped Lambda roles | Phases 3, 5 |

## 2. The real-world problem it solves
AI features fail in production less often because of the model than because of the plumbing around it: over-broad roles that let a tricked agent write data, logs nobody can afford to keep, and surprise bills. Phase 1 settles those before any model is called. **Least privilege is built into the role layout**, retention and cost are bounded, and each piece of state has exactly one home.

## 3. Why these services
- **S3 for documents:** it is the native data source for Bedrock Knowledge Bases, and versioning gives you document history for free.
- **DynamoDB on-demand:** single-digit-ms key lookups, conditional writes and transactions (needed for idempotent writes), $0 idle cost, and per-table IAM.
- **ECR:** AgentCore Runtime pulls container artifacts only from ECR. Immutable tags make deployments reproducible.
- **CloudWatch Logs:** AgentCore, Lambda and OTel all land here. Pre-creating groups bounds retention.
- **Budgets:** the only native guard against runaway token spend. It **alerts but does not cap**.

## 4. How the services communicate (once later phases are in place)

```mermaid
flowchart LR
  subgraph Phase1["Created in Phase 1"]
    DOCS[(S3 docs bucket)]
    DDB[(DynamoDB x4)]
    ECR[(ECR agent repo)]
    LG[(Log groups)]
    RTR[[Runtime exec role]]
    LR[[4 Lambda roles]]
    BUD{{Budget $25}}
  end
  RT["AgentCore Runtime (Phase 3)"] -- assumes --> RTR
  RTR -- pull image --> ECR
  RTR -- InvokeModel (listed profiles only) --> FM["Bedrock models"]
  L["Lambdas (Phase 5)"] -- assume --> LR
  LR -- "scoped Get/Query/Put" --> DDB
  LR -- PutLogEvents (own group only) --> LG
  KB["Knowledge Base (Phase 2)"] -- reads --> DOCS
  STATE[(State bucket)] -. backend .- TF[Terraform]
```

## 5. Dependency graph inside the dev root

```mermaid
flowchart TD
  ECR[module.ecr] --> IAM[module.iam]
  DDB[module.dynamodb] --> IAM
  CW[module.cloudwatch] --> IAM
  S3[module.docs_bucket]
  BUD[module.budgets]
```
`iam` is the only module with inputs from other modules: the ECR ARN, table and index ARNs, and log-group ARNs. Everything else is independent, so Terraform creates those in parallel. Lambda function **names** are fixed in `locals` now, so log groups and IAM can be scoped to exact ARNs before the functions exist.

## 6. Implementation notes (important code sections)

**Root module has no resources.** `environments/dev/main.tf` holds only `locals` (names and table design) and `module` calls. The table *design* lives in the root because it is an application decision. The *secure defaults* (PITR, SSE, on-demand, validation) live in the module.

**GSIs use `key_schema` blocks.** In `hashicorp/aws` 6.74.0, `hash_key`/`range_key` inside `global_secondary_index` are deprecated. The module emits:
```hcl
key_schema { attribute_name = gsi.value.hash_key  key_type = "HASH" }
dynamic "key_schema" { for_each = gsi.value.range_key == null ? [] : [gsi.value.range_key] ... key_type = "RANGE" }
```

**Sparse index.** `open_due_date` is written only while a reminder is OPEN. DynamoDB indexes an item only if it has the index key, so the GSI holds *only open reminders*. Completing a reminder (`REMOVE open_due_date`) drops it from the index with no filter expression and no wasted reads.

**IAM privilege split** (`modules/iam/main.tf`):
- `write_proposals` can `GetItem` Vehicles and `PutItem` PendingActions, **nothing else**.
- `action_executor` is the only role that can `PutItem`/`UpdateItem` application data. It is never exposed to the model (ADR-0005).
- `recall_tool` has no data permissions at all.
- The Runtime role's trust policy has `aws:SourceAccount` and `aws:SourceArn` conditions (confused-deputy protection). Bedrock access lists explicit inference profiles and models, and ECR access covers only the agent repository.

**Guard rails.** `allowed_account_ids` makes the provider refuse to run against a wrong profile. `alert_emails` is `sensitive`, and the plan shows `notification { # ... sensitive }`. `allow_destroy_with_data` (dev only) flips `force_destroy` and DynamoDB deletion protection in one place.

**Encryption choice:** you chose **AWS-managed keys and no customer-managed KMS key**:

| Resource | Encryption at rest |
|---|---|
| S3 | SSE-S3 (AES256, S3-managed keys) |
| DynamoDB | AWS-owned key (default; the free, zero-config option) |
| ECR | AES256 |
| CloudWatch Logs | Service-managed |

DynamoDB has one more option, `AWS_MANAGED`, which uses the `aws/dynamodb` KMS key and makes key usage visible in CloudTrail at a small KMS request cost. It is one variable away: `encryption_mode`. See ADR-0011.

## 7. Validation performed (actual results)
| Check | Result |
|---|---|
| `terraform fmt -recursive` | Formatted 1 file (`modules/s3/main.tf`) |
| `terraform validate` (bootstrap) | `Success! The configuration is valid.` |
| `terraform validate` (dev, `-backend=false`) | `Success! The configuration is valid.` No deprecation warnings |
| `terraform plan` (bootstrap) | `Plan: 7 to add, 0 to change, 0 to destroy.` |
| `terraform plan` (dev, local-backend scratch copy, placeholder email) | `Plan: 32 to add, 0 to change, 0 to destroy.` |
| `tflint` | Not installed, not run (optional: `sudo dnf install tflint`) |

## 8. Estimated monthly cost (Phase 1 only)
| Resource | Idle cost |
|---|---|
| S3 (state + empty docs bucket) | < $0.01 |
| DynamoDB on-demand ×4, empty, PITR | $0.00 (charged per request/GB) |
| ECR (empty) | $0.00 |
| CloudWatch log groups (no ingestion) | $0.00 |
| AWS Budgets (no actions) | $0.00 (Price List: "$0.00 for Budget-days") |
| IAM | $0.00 |
| **Total** | **≈ $0.00–0.05 / month** |

## 9. Deployment instructions (run only after you approve)

```bash
cd ai-vehicle-maintenance-assistant

# 1) Remote state bucket (local state for bootstrap itself)
make bootstrap-plan          # review: 7 to add
make bootstrap-apply         # approval required
make bootstrap-backend       # writes infrastructure/environments/dev/backend.hcl (gitignored)

# 2) Dev environment
cp infrastructure/environments/dev/terraform.tfvars.example infrastructure/environments/dev/terraform.tfvars
#    edit: allowed_account_ids, owner, budget_alert_emails
make dev-init                # S3 backend with native lockfile
make dev-plan                # review: 32 to add
make dev-apply               # approval required
make dev-output
```

**Verify after apply:**
```bash
aws s3api get-bucket-encryption --bucket "$(terraform -chdir=infrastructure/environments/dev output -raw docs_bucket_name)"
aws s3api get-public-access-block --bucket "$(terraform -chdir=infrastructure/environments/dev output -raw docs_bucket_name)"
aws dynamodb describe-table --table-name avma-dev-reminders --query 'Table.GlobalSecondaryIndexes[].{n:IndexName,k:KeySchema}'
aws dynamodb describe-time-to-live --table-name avma-dev-pending-actions
aws ecr describe-repositories --repository-names avma-dev-agent --query 'repositories[0].imageTagMutability'
aws logs describe-log-groups --log-group-name-prefix /aws/lambda/avma-dev --query 'logGroups[].[logGroupName,retentionInDays]' --output table
aws budgets describe-budget --account-id "$(aws sts get-caller-identity --query Account --output text)" --budget-name avma-dev-monthly-cost --query 'Budget.BudgetLimit'
aws s3 ls "s3://$(terraform -chdir=infrastructure/bootstrap output -raw state_bucket_name)/avma/dev/"   # terraform.tfstate present
```

Expected: AES256 encryption; all four public-access blocks `true`; `open-by-due-date` with HASH `vehicle_id` and RANGE `open_due_date`; TTL `ENABLED` on `expires_at`; `IMMUTABLE`; five log groups at 14 days; budget `25.0 USD`; a state object in the bucket.

**Policy sanity check (free, no execution):**
```bash
aws iam simulate-principal-policy \
  --policy-source-arn "$(terraform -chdir=infrastructure/environments/dev output -json lambda_role_arns | jq -r .write_proposals)" \
  --action-names dynamodb:PutItem \
  --resource-arns "arn:aws:dynamodb:us-east-1:$(aws sts get-caller-identity --query Account --output text):table/avma-dev-maintenance-records" \
  --query 'EvaluationResults[0].EvalDecision'
# Expected: "implicitDeny". The proposals Lambda cannot write records.
```

## 10. Cleanup instructions
Destroy order matters: **dev first** (its state lives in the bootstrap bucket), **bootstrap last**.

```bash
# Dev: needs allow_destroy_with_data = true already applied, so buckets/repos/tables can be removed
make dev-destroy-plan        # review
make dev-destroy             # approval required

# Bootstrap: the state bucket is versioned and force_destroy=false by design. Empty all versions first:
B=$(terraform -chdir=infrastructure/bootstrap output -raw state_bucket_name)
aws s3api list-object-versions --bucket "$B" --output json \
  --query '{Objects: [Versions,DeleteMarkers][][].{Key:Key,VersionId:VersionId}}' > /tmp/versions.json
aws s3api delete-objects --bucket "$B" --delete file:///tmp/versions.json
terraform -chdir=infrastructure/bootstrap destroy
```
Also delete any leftovers created outside Terraform in later phases (ingestion jobs, images). Each phase's cleanup section will list them.

## 11. Troubleshooting
| Symptom | Cause | Fix |
|---|---|---|
| `Error: AWS account ID not allowed` | Wrong profile or `allowed_account_ids` | `aws sts get-caller-identity`; fix tfvars or `AWS_PROFILE` |
| `BucketAlreadyExists` | Name collision (unlikely with the account suffix) | Change `project` |
| `Backend initialization required` | `backend.hcl` missing or `dev-init` not run | `make bootstrap-backend && make dev-init` |
| State lock error | Previous run crashed and the `.tflock` object remains | `terraform force-unlock <ID>` after confirming no other run is active |
| `ValidationException ... deletion protection` on destroy | Applied with `allow_destroy_with_data = false` | Set it to `true`, apply, then destroy |
| Budget email never arrives | Typo, spam folder, or threshold not reached yet | Check `describe-notifications-for-budget` |
| `MalformedPolicyDocument` | A later-phase ARN was passed empty | Check the module input values in `terraform console` |

## 12. Documentation updated
`CLAUDE.md` (model default), `docs/progress.md`, ADR statuses (Accepted), new ADR-0011, `docs/learning-notes/phase-1-concepts.md`, and a README for each module.
