# Pre-creating log groups lets Terraform own retention + encryption. Otherwise Lambda
# auto-creates them on first invoke with "Never expire" retention.
resource "aws_cloudwatch_log_group" "this" {
  for_each = var.log_groups

  name              = each.value.name
  retention_in_days = coalesce(each.value.retention_in_days, var.default_retention_in_days)
  log_group_class   = each.value.log_group_class
  kms_key_id        = var.kms_key_arn

  tags = merge(var.tags, { LogicalName = each.key })
}
