# Phase 8: one dashboard + three alarms + an alert topic. Application metrics come from the agent's EMF lines
# (namespace var.metrics_namespace, dimension Service); Lambda metrics are AWS/Lambda built-ins.

locals {
  app_dims     = { Service = var.service_name }
  lambda_names = sort(values(var.lambda_function_names))

  app_metric = { for m in ["Invocations", "Errors", "LatencyMs", "InputTokens", "OutputTokens", "GroundingRewrites", "RecallRewrites", "IdentityOverrides", "CitationRewrites"] :
    m => [var.metrics_namespace, m, "Service", var.service_name]
  }

  widgets = [
    {
      type = "metric", x = 0, y = 0, width = 12, height = 6
      properties = {
        title   = "Questions and errors", region = var.region, stat = "Sum", period = 300, view = "timeSeries"
        metrics = [local.app_metric["Invocations"], local.app_metric["Errors"]]
      }
    },
    {
      type = "metric", x = 12, y = 0, width = 12, height = 6
      properties = {
        title = "Answer latency (ms)", region = var.region, period = 300, view = "timeSeries"
        metrics = [
          concat(local.app_metric["LatencyMs"], [{ stat = "p50", label = "p50" }]),
          concat(local.app_metric["LatencyMs"], [{ stat = "p90", label = "p90" }]),
        ]
      }
    },
    {
      type = "metric", x = 0, y = 6, width = 12, height = 6
      properties = {
        title   = "Tokens (model cost driver)", region = var.region, stat = "Sum", period = 300, view = "timeSeries"
        metrics = [local.app_metric["InputTokens"], local.app_metric["OutputTokens"]]
      }
    },
    {
      type = "metric", x = 12, y = 6, width = 12, height = 6
      properties = {
        title = "Guardrails fired", region = var.region, stat = "Sum", period = 300, view = "timeSeries"
        metrics = [
          local.app_metric["GroundingRewrites"], local.app_metric["RecallRewrites"],
          local.app_metric["IdentityOverrides"], local.app_metric["CitationRewrites"],
        ]
      }
    },
    {
      type = "metric", x = 0, y = 12, width = 12, height = 6
      properties = {
        title   = "Tool Lambda errors", region = var.region, stat = "Sum", period = 300, view = "timeSeries"
        metrics = [for n in local.lambda_names : ["AWS/Lambda", "Errors", "FunctionName", n]]
      }
    },
    {
      type = "metric", x = 12, y = 12, width = 12, height = 6
      properties = {
        title   = "Tool Lambda duration p90 (ms)", region = var.region, stat = "p90", period = 300, view = "timeSeries"
        metrics = [for n in local.lambda_names : ["AWS/Lambda", "Duration", "FunctionName", n]]
      }
    },
  ]
}

resource "aws_sns_topic" "alerts" {
  name = "${var.name_prefix}-alerts"
  # CloudWatch alarms cannot publish to a topic encrypted with the AWS-managed aws/sns key (its key policy can't
  # grant cloudwatch.amazonaws.com). So encryption is opt-in with a customer-managed key; messages carry only alarm
  # metadata, never user data.
  kms_master_key_id = var.kms_key_arn

  tags = var.tags
}

resource "aws_sns_topic_subscription" "email" {
  # Keyed by position: the addresses are sensitive and may not become resource keys. Only the COUNT is revealed.
  count = nonsensitive(length(var.alert_emails))

  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email" # AWS emails a confirmation link; alerts are delivered only after it is clicked
  endpoint  = var.alert_emails[count.index]
}

resource "aws_cloudwatch_dashboard" "this" {
  dashboard_name = "${var.name_prefix}-assistant"
  dashboard_body = jsonencode({ widgets = local.widgets })
}

resource "aws_cloudwatch_metric_alarm" "tool_lambda_errors" {
  alarm_name          = "${var.name_prefix}-tool-lambda-errors"
  alarm_description   = "Any tool Lambda returned an unhandled error (sum across all tool functions)."
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = var.lambda_error_threshold
  evaluation_periods  = 1
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]

  metric_query {
    id          = "total"
    expression  = join(" + ", [for i, _ in local.lambda_names : "m${i}"])
    label       = "Tool Lambda errors"
    return_data = true
  }

  dynamic "metric_query" {
    for_each = local.lambda_names
    content {
      id = "m${metric_query.key}"
      metric {
        namespace   = "AWS/Lambda"
        metric_name = "Errors"
        dimensions  = { FunctionName = metric_query.value }
        period      = 300
        stat        = "Sum"
      }
    }
  }

  tags = var.tags
}

resource "aws_cloudwatch_metric_alarm" "latency_p90" {
  alarm_name          = "${var.name_prefix}-answer-latency-p90"
  alarm_description   = "90% of answers take longer than ${var.latency_p90_threshold_ms} ms over 15 minutes."
  namespace           = var.metrics_namespace
  metric_name         = "LatencyMs"
  dimensions          = local.app_dims
  extended_statistic  = "p90"
  period              = 300
  evaluation_periods  = 3
  datapoints_to_alarm = 3
  threshold           = var.latency_p90_threshold_ms
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]

  tags = var.tags
}

resource "aws_cloudwatch_metric_alarm" "identity_overrides" {
  alarm_name          = "${var.name_prefix}-identity-override-spike"
  alarm_description   = "Repeated requests for other users' or vehicles' data (possible probing)."
  namespace           = var.metrics_namespace
  metric_name         = "IdentityOverrides"
  dimensions          = local.app_dims
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = var.identity_override_threshold
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]

  tags = var.tags
}
