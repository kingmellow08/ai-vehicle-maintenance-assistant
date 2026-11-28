# Module: lambda

Creates any number of **arm64 / python3.13** Lambda functions from one shared deployment package, with X-Ray active tracing and per-function role, handler, timeout, memory and environment.

- The package is built **outside Terraform** by `scripts/build_lambda.py` (deterministic zip: Terraform redeploys only when code or deps change).
- Log groups `/aws/lambda/<name>` are pre-created by the `cloudwatch` module (bounded retention), and each role can only write to its own group.
- Each function gets its own least-privilege role from the `iam` module (read-tools, write-proposals, recall-tool, action-executor).

## Inputs
`package_path`, `runtime`, `functions` (map of `{name, description, handler, role_arn, timeout, memory_size, environment}`), `common_environment`, `tags`

## Outputs
`function_arns`, `function_names`
