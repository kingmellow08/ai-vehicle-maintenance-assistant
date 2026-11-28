# Module: iam

All IAM roles and least-privilege inline policies for the project. Each phase adds the permissions it needs, so a role never holds access to resources that don't exist yet.

## Phase 1 roles
| Role | Trusted by | Can do | Cannot do |
|---|---|---|---|
| `<prefix>-agentcore-runtime` | `bedrock-agentcore.amazonaws.com` (SourceAccount + SourceArn conditions) | Pull from **one** ECR repo; write runtime logs under `/aws/bedrock-agentcore/runtimes/<runtime_prefix>*`; X-Ray; `PutMetricData` in allowed namespaces; workload access tokens for its own identity; invoke **listed** inference profiles and models | Touch DynamoDB or invoke the action executor (later phases add KB Retrieve, Gateway invoke, and Memory only) |
| `<prefix>-lambda-read-tools` | Lambda | `GetItem`/`BatchGetItem`/`Query` on Vehicles, MaintenanceRecords (+GSI), Reminders (+GSI) | Any write |
| `<prefix>-lambda-write-proposals` | Lambda | `GetItem` Vehicles (ownership check), `PutItem` PendingActions | Write vehicles, records, or reminders |
| `<prefix>-lambda-recall-tool` | Lambda | Logs and X-Ray only | Any data access |
| `<prefix>-lambda-action-executor` | Lambda | Consume PendingActions; Put/Update Vehicles; Put Records and Reminders; ConditionCheck | Read history, delete anything |

The privilege split puts ADR-0005 into IAM terms: even if prompt injection convinced the agent to call a write tool, the Lambda behind that tool **cannot** modify application data. Only the executor can, and only the Streamlit server invokes it after a human click.

## Wildcards (each one is unavoidable)
- `ecr:GetAuthorizationToken`, `xray:Put*`, `cloudwatch:PutMetricData`: these APIs have no resource-level permissions. `PutMetricData` is restricted by a `cloudwatch:namespace` condition.
- `logs:DescribeLogGroups`: a list API.
- `foundation-model/<id>` in `bedrock:*` regions: cross-region inference profiles route to the model in several regions.

## Inputs
`name_prefix`, `ecr_repository_arn`, `agent_runtime_name_prefix`, `bedrock_inference_profile_ids`, `bedrock_foundation_model_ids`, `custom_metric_namespaces`, `dynamodb_table_arns`, `dynamodb_index_arns`, `lambda_log_group_arns`, `tags`

## Outputs
`agentcore_runtime_role_arn`, `agentcore_runtime_role_name`, `lambda_role_arns`, `lambda_role_names`

## Phase 2b: Knowledge Base service role (`knowledge_base` input)
| Role | Trusted by | Can do |
|---|---|---|
| `<prefix>-bedrock-kb` | `bedrock.amazonaws.com` (SourceAccount + `knowledge-base/*` SourceArn) | Invoke **only** the embedding model; List/Get only the `docs_prefixes` of the docs bucket (same-account condition); Put/Get/Delete/Query vectors + GetIndex on **one** vector index |

The `knowledge_base_role_arn` output `depends_on` the inline policy: Bedrock validates the role's access when the KB is created, so the KB must not be created before the policy exists.

## Phase 5 additions
| Role | Trusted by | Can do |
|---|---|---|
| `<prefix>-agentcore-gateway` | `bedrock-agentcore.amazonaws.com` (SourceAccount + `gateway/*` SourceArn) | `lambda:InvokeFunction` on the **three tool Lambdas only** (read-tools, write-proposals, recall-tool). **Not** the action executor |
| Runtime role (added) | | `bedrock-agentcore:InvokeGateway` on this gateway; `dynamodb:GetItem` on the **vehicles** table only (ownership check + KB filter at agent start) |

## Phase 6 additions
Runtime role: `bedrock-agentcore:{Create,List,Get,Delete}Event`, `RetrieveMemoryRecords`, `GetMemoryRecord`, `ListMemoryRecords` on **this project's memory only**. Per-user isolation inside the memory is enforced by the agent (actorId = trusted user_id); the role itself serves all users, so IAM can't scope by user in V1 (production: JWT identity, ADR-0006).
