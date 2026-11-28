# Generic function factory: one shared, deterministic deployment package (scripts/build_lambda.py), many handlers.
# Log groups (/aws/lambda/<name>) are pre-created by the cloudwatch module with bounded retention.
resource "aws_lambda_function" "this" {
  for_each = var.functions

  function_name    = each.value.name
  description      = each.value.description
  role             = each.value.role_arn
  handler          = each.value.handler
  runtime          = var.runtime
  architectures    = ["arm64"]
  filename         = var.package_path
  source_code_hash = filebase64sha256(var.package_path)
  timeout          = each.value.timeout
  memory_size      = each.value.memory_size

  environment {
    variables = merge(var.common_environment, each.value.environment)
  }

  tracing_config {
    mode = "Active"
  }

  tags = merge(var.tags, { Function = each.key })
}
