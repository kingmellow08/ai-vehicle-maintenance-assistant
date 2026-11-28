# Module: budgets

A monthly **cost** budget with email alerts at configurable ACTUAL thresholds (default 50/80/100%) and FORECASTED thresholds (default 100%).

Notes:
- Budgets **alert, they do not cap spend**. Bedrock token usage can run past the limit between alert evaluations, which happen several times a day.
- Without `cost_filters` the budget covers the whole account. Filtering by the `Project` tag requires activating it as a cost allocation tag in the Billing console first.
- `alert_emails` is marked `sensitive`. Keep it in `terraform.tfvars` (gitignored).

## Inputs
`name_prefix`, `monthly_limit_usd`, `alert_emails`, `actual_thresholds_percent`, `forecasted_thresholds_percent`, `cost_filters`, `tags`

## Outputs
`budget_name`, `budget_arn`
