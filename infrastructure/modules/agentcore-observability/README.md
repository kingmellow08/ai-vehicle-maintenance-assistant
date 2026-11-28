# Module: agentcore-observability

Enables **CloudWatch Transaction Search**, the prerequisite for AgentCore Observability (GenAI dashboards, agent and tool spans):
1. `aws_cloudwatch_log_resource_policy`: `xray.amazonaws.com` may `logs:PutLogEvents` into `aws/spans` and `/aws/application-signals/data`, limited to this account (SourceArn/SourceAccount conditions).
2. `aws_xray_trace_segment_destination` = `CloudWatchLogs`.

These are **account- and region-wide** settings: they affect all X-Ray traces in the region, not only this project. On `destroy` the destination resource is removed from state; check whether you want X-Ray traces to go back to the X-Ray store.

The agent side is the ADOT distro (`aws-opentelemetry-distro>=0.18.0`), started with `opentelemetry-instrument`. AgentCore Runtime sets the `OTEL_*` variables itself. Indexing (sampling) stays at the X-Ray default rule; set it with `aws xray update-indexing-rule` if you need more indexed spans (extra cost).

Phase 8 adds dashboards and alarms (cloudwatch module).
