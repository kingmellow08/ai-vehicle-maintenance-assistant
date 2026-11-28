# Module: dynamodb

Creates any number of on-demand DynamoDB tables from a typed `tables` map. Key design (partition key, sort key, GSIs, TTL) is passed in by the caller, so the access-pattern decisions stay visible in the environment's root module. This module only holds the secure, consistent defaults.

Defaults: `PAY_PER_REQUEST`, point-in-time recovery on (7 days), deletion protection on (override in dev), encryption at rest always on. Choose the key type with `encryption_mode`:

| Mode | Key | Cost | When |
|---|---|---|---|
| `AWS_OWNED` (default) | DynamoDB-owned key | free | Most workloads |
| `AWS_MANAGED` | `aws/dynamodb` in your KMS | KMS request charges | You want key usage in CloudTrail |
| `CUSTOMER_MANAGED` | your CMK | $1/key-month + requests | You need key-policy control or revocation |

GSIs use the provider ≥ 6.x `key_schema` blocks. The older GSI `hash_key`/`range_key` arguments are deprecated.

## Usage
```hcl
module "dynamodb" {
  source      = "../../modules/dynamodb"
  name_prefix = "avma-dev"
  tables = {
    vehicles = {
      hash_key   = "user_id"
      range_key  = "vehicle_id"
      attributes = [{ name = "user_id", type = "S" }, { name = "vehicle_id", type = "S" }]
    }
  }
}
```

## Inputs
`name_prefix`, `tables`, `encryption_mode`, `kms_key_arn`, `point_in_time_recovery_enabled`, `point_in_time_recovery_days`, `deletion_protection_enabled`, `tags`. See `variables.tf` for types and validation.

## Outputs
`table_names`, `table_arns`, `table_index_arns` (each a map keyed by logical name).
