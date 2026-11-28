# 0002 — Use native `hashicorp/aws` resources for AgentCore (no `awscc`)

- Status: Accepted (2026-11-25)
- Date: 2026-11-25

## Context
The brief requires Terraform for everything supported and an AWSCC fallback evaluation.

## Decision
Pin `hashicorp/aws ~> 6.74`. Verified in provider source at `v6.74.0`: `aws_bedrockagentcore_agent_runtime`, `_agent_runtime_endpoint`, `_gateway`, `_gateway_target`, `_memory`, `_memory_strategy`, `aws_s3vectors_*`, `aws_bedrockagent_knowledge_base` (S3_VECTORS storage), `aws_xray_trace_segment_destination`. `awscc` is not needed. Re-evaluate only if a specific argument turns out to be missing.

## Consequences
- A single provider, consistent `default_tags`, and no Cloud Control quirks.
- These resources are new and evolve quickly. Pin the minor version and read the changelog before bumping.
