output "dashboard_name" {
  description = "CloudWatch dashboard name."
  value       = aws_cloudwatch_dashboard.this.dashboard_name
}

output "alert_topic_arn" {
  description = "SNS topic that receives alarm notifications."
  value       = aws_sns_topic.alerts.arn
}

output "alarm_names" {
  description = "Alarm names."
  value = [
    aws_cloudwatch_metric_alarm.tool_lambda_errors.alarm_name,
    aws_cloudwatch_metric_alarm.latency_p90.alarm_name,
    aws_cloudwatch_metric_alarm.identity_overrides.alarm_name,
  ]
}
