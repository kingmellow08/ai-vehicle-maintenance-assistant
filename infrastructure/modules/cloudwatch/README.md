# Module: cloudwatch

Phase 1 scope: **log groups** with explicit retention (default 14 days) and optional KMS. Dashboards, metric filters, and alarms are added to this module in Phase 8, once there are metrics to show.

Why pre-create Lambda log groups? When a function first logs, Lambda creates `/aws/lambda/<fn>` with *Never expire* retention, outside Terraform's control. Pre-creating them keeps retention bounded and lets IAM scope `logs:PutLogEvents` to exact ARNs.

AgentCore Runtime log groups (`/aws/bedrock-agentcore/runtimes/<runtime-id>-...`) are created by the service and include a generated ID, so they can't be pre-created. Their retention is handled in Phase 3.

## Inputs
`log_groups` (map of `{name, retention_in_days?, log_group_class?}`), `default_retention_in_days`, `kms_key_arn`, `tags`

## Outputs
`log_group_names`, `log_group_arns`
