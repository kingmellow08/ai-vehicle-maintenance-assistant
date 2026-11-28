# Module: monitoring

One CloudWatch dashboard, three alarms and an SNS alert topic for the assistant.

| Alarm | Fires when | Why |
|---|---|---|
| `<prefix>-tool-lambda-errors` | Any tool Lambda errors in 5 min (sum of all functions, metric math) | Tools failing = wrong or missing answers |
| `<prefix>-answer-latency-p90` | p90 answer latency > 20 s for 15 min | Slow model / NHTSA / Gateway |
| `<prefix>-identity-override-spike` | ≥ 3 cross-user/vehicle requests in 5 min | Possible probing for other users' data |

**Dashboard:** questions and errors, latency p50/p90, tokens (the cost driver), guardrails fired (number-check, recall-framing and citation rewrites, identity overrides), and Lambda errors and duration.

**Metrics source:** the agent writes one CloudWatch Embedded Metric Format (EMF) JSON line per answer (`application/agent/metrics.py`). These are counts and timings only, with one `Service` dimension, so there are 9 custom metrics. No `PutMetricData` permission is needed.

**Encryption note:** CloudWatch alarms can't publish to an SNS topic encrypted with the AWS-managed `aws/sns` key. Encryption is therefore opt-in via `kms_key_arn` (a customer-managed key whose policy allows `cloudwatch.amazonaws.com`). Alert messages contain no user data.

**Email:** each address in `alert_emails` gets an AWS confirmation email. Alerts are delivered only after the link is clicked.

## Inputs
`name_prefix`, `region`, `metrics_namespace`, `service_name`, `lambda_function_names`, `alert_emails`, `latency_p90_threshold_ms`, `identity_override_threshold`, `lambda_error_threshold`, `kms_key_arn`, `tags`

## Outputs
`dashboard_name`, `alert_topic_arn`, `alarm_names`
