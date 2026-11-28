locals {
  # AWS_OWNED     -> SSE with an AWS-owned key (DynamoDB default, no KMS charges)
  # AWS_MANAGED   -> SSE with the aws/dynamodb AWS-managed KMS key (visible in KMS + CloudTrail)
  # CUSTOMER_MANAGED -> SSE with var.kms_key_arn
  sse_enabled = var.encryption_mode != "AWS_OWNED"
  sse_key_arn = var.encryption_mode == "CUSTOMER_MANAGED" ? var.kms_key_arn : null
}

resource "aws_dynamodb_table" "this" {
  for_each = var.tables

  name                        = "${var.name_prefix}-${each.key}"
  billing_mode                = "PAY_PER_REQUEST"
  hash_key                    = each.value.hash_key
  range_key                   = each.value.range_key
  deletion_protection_enabled = var.deletion_protection_enabled
  table_class                 = "STANDARD"

  dynamic "attribute" {
    for_each = each.value.attributes
    content {
      name = attribute.value.name
      type = attribute.value.type
    }
  }

  dynamic "global_secondary_index" {
    for_each = each.value.global_secondary_indexes
    iterator = gsi
    content {
      name               = gsi.value.name
      projection_type    = gsi.value.projection_type
      non_key_attributes = gsi.value.projection_type == "INCLUDE" ? gsi.value.non_key_attributes : null

      # provider >= 6.x: key_schema replaces the deprecated hash_key/range_key GSI arguments.
      key_schema {
        attribute_name = gsi.value.hash_key
        key_type       = "HASH"
      }

      dynamic "key_schema" {
        for_each = gsi.value.range_key == null ? [] : [gsi.value.range_key]
        content {
          attribute_name = key_schema.value
          key_type       = "RANGE"
        }
      }
    }
  }

  dynamic "ttl" {
    for_each = each.value.ttl_attribute == null ? [] : [each.value.ttl_attribute]
    content {
      attribute_name = ttl.value
      enabled        = true
    }
  }

  point_in_time_recovery {
    enabled                 = var.point_in_time_recovery_enabled
    recovery_period_in_days = var.point_in_time_recovery_enabled ? var.point_in_time_recovery_days : null
  }

  server_side_encryption {
    enabled     = local.sse_enabled
    kms_key_arn = local.sse_key_arn
  }

  tags = merge(var.tags, {
    Name         = "${var.name_prefix}-${each.key}"
    LogicalTable = each.key
  })
}
