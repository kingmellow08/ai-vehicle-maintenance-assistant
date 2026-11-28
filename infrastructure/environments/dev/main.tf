# Root module: wiring only. No resource blocks here (CLAUDE.md §4).

locals {
  name_prefix = "${var.project}-${var.environment}"
  # AgentCore Runtime names allow letters, digits and underscores only.
  agent_runtime_name_prefix = replace(local.name_prefix, "-", "_")

  # Lambda function names are fixed here so log groups and IAM can be scoped
  # before the functions themselves exist (Phase 5).
  lambda_functions = {
    read_tools      = "${local.name_prefix}-vehicle-read-tools"
    write_proposals = "${local.name_prefix}-vehicle-write-proposals"
    recall_tool     = "${local.name_prefix}-recall-tool"
    action_executor = "${local.name_prefix}-action-executor"
  }

  # Access-pattern-driven table design — see docs/architecture/phase-0-architecture.md §6.
  dynamodb_tables = {
    vehicles = {
      hash_key  = "user_id"
      range_key = "vehicle_id"
      attributes = [
        { name = "user_id", type = "S" },
        { name = "vehicle_id", type = "S" },
      ]
    }

    maintenance-records = {
      hash_key  = "vehicle_id"
      range_key = "record_sk" # "<service_date>#<maintenance_id>" => chronological order
      attributes = [
        { name = "vehicle_id", type = "S" },
        { name = "record_sk", type = "S" },
        { name = "vehicle_service", type = "S" }, # "<vehicle_id>#<service_type>"
        { name = "service_date", type = "S" },
      ]
      global_secondary_indexes = [
        {
          name      = "by-service-type"
          hash_key  = "vehicle_service"
          range_key = "service_date"
        },
      ]
    }

    reminders = {
      hash_key  = "vehicle_id"
      range_key = "reminder_id"
      attributes = [
        { name = "vehicle_id", type = "S" },
        { name = "reminder_id", type = "S" },
        { name = "open_due_date", type = "S" }, # present only while status = OPEN (sparse index)
      ]
      global_secondary_indexes = [
        {
          name      = "open-by-due-date"
          hash_key  = "vehicle_id"
          range_key = "open_due_date"
        },
      ]
    }

    pending-actions = {
      hash_key      = "action_id"
      attributes    = [{ name = "action_id", type = "S" }]
      ttl_attribute = "expires_at" # epoch seconds; unconfirmed proposals disappear automatically
    }
  }
}

module "docs_bucket" {
  source = "../../modules/s3"

  bucket_name_prefix                 = "${local.name_prefix}-docs"
  purpose                            = "vehicle-documentation"
  versioning_enabled                 = true
  noncurrent_version_expiration_days = 30
  force_destroy                      = var.allow_destroy_with_data
}

module "dynamodb" {
  source = "../../modules/dynamodb"

  name_prefix                    = local.name_prefix
  tables                         = local.dynamodb_tables
  encryption_mode                = "AWS_OWNED"
  point_in_time_recovery_enabled = true
  point_in_time_recovery_days    = 7
  deletion_protection_enabled    = !var.allow_destroy_with_data
}

module "ecr" {
  source = "../../modules/ecr"

  repository_name = "${local.name_prefix}-agent"
  max_image_count = var.ecr_max_image_count
  force_delete    = var.allow_destroy_with_data
}

module "cloudwatch" {
  source = "../../modules/cloudwatch"

  default_retention_in_days = var.log_retention_in_days
  log_groups = merge(
    { for k, fn in local.lambda_functions : "lambda_${k}" => { name = "/aws/lambda/${fn}" } },
    { application = { name = "/${var.project}/${var.environment}/application" } },
  )
}

module "budgets" {
  source = "../../modules/budgets"

  name_prefix                   = local.name_prefix
  monthly_limit_usd             = var.monthly_budget_usd
  alert_emails                  = var.budget_alert_emails
  actual_thresholds_percent     = [50, 80, 100]
  forecasted_thresholds_percent = [100]
}

module "iam" {
  source = "../../modules/iam"

  name_prefix                   = local.name_prefix
  ecr_repository_arn            = module.ecr.repository_arn
  agent_runtime_name_prefix     = local.agent_runtime_name_prefix
  bedrock_inference_profile_ids = var.bedrock_inference_profile_ids
  bedrock_foundation_model_ids  = var.bedrock_foundation_model_ids
  custom_metric_namespaces      = [var.metrics_namespace]

  dynamodb_table_arns = {
    vehicles            = module.dynamodb.table_arns["vehicles"]
    maintenance_records = module.dynamodb.table_arns["maintenance-records"]
    reminders           = module.dynamodb.table_arns["reminders"]
    pending_actions     = module.dynamodb.table_arns["pending-actions"]
  }
  dynamodb_index_arns = {
    maintenance_records = module.dynamodb.table_index_arns["maintenance-records"]
    reminders           = module.dynamodb.table_index_arns["reminders"]
  }

  lambda_log_group_arns = { for k in keys(local.lambda_functions) : k => module.cloudwatch.log_group_arns["lambda_${k}"] }

  knowledge_base_arns = [module.knowledge_base.knowledge_base_arn]

  # Phase 5: the gateway may invoke only the three tool Lambdas (not the executor);
  # the runtime may invoke only this gateway (+ GetItem on vehicles).
  gateway_target_function_names = [for k in ["read_tools", "write_proposals", "recall_tool"] : local.lambda_functions[k]]
  gateway_arns                  = [module.gateway.gateway_arn]
  memory_arns                   = [module.memory.memory_arn]

  knowledge_base = {
    embedding_model_id = var.embedding_model_id
    docs_bucket_arn    = module.docs_bucket.bucket_arn
    docs_prefixes      = ["manuals/"]
    vector_index_arn   = module.kb_vectors.index_arns["kb-manuals"]
  }
}

# Phase 2a: RAG lab — one index per chunking configuration (ADR-0010).
# Data is written by scripts/rag_ingest.py; Terraform owns only the containers.
module "rag_lab_vectors" {
  source = "../../modules/s3-vectors"

  bucket_name_prefix = "${local.name_prefix}-rag-lab"
  force_destroy      = var.allow_destroy_with_data

  indexes = {
    for cfg in var.rag_lab_chunk_configs : "lab-${cfg}" => {
      dimension                    = var.embedding_dimensions
      distance_metric              = "cosine"
      non_filterable_metadata_keys = ["text", "source_url", "section", "publication"]
      purpose                      = "rag-lab-${cfg}"
    }
  }
}

# Phase 2b: managed Bedrock Knowledge Base (separate vector store per KB, as AWS recommends)
module "kb_vectors" {
  source = "../../modules/s3-vectors"

  bucket_name_prefix = "${local.name_prefix}-kb"
  force_destroy      = var.allow_destroy_with_data

  indexes = {
    "kb-manuals" = {
      dimension                    = var.embedding_dimensions
      distance_metric              = "cosine"
      non_filterable_metadata_keys = ["AMAZON_BEDROCK_TEXT", "AMAZON_BEDROCK_METADATA"] # required by Bedrock KB
      purpose                      = "bedrock-kb"
    }
  }
}

module "knowledge_base" {
  source = "../../modules/bedrock-knowledge-base"

  name                     = "${local.name_prefix}-manuals"
  role_arn                 = module.iam.knowledge_base_role_arn
  embedding_model_id       = var.embedding_model_id
  embedding_dimensions     = var.embedding_dimensions
  vector_index_arn         = module.kb_vectors.index_arns["kb-manuals"]
  docs_bucket_arn          = module.docs_bucket.bucket_arn
  inclusion_prefixes       = ["manuals/"]
  chunk_max_tokens         = 200
  chunk_overlap_percentage = 10
}

# Phase 3: AgentCore Observability prerequisite + the agent runtime.
module "agentcore_observability" {
  source = "../../modules/agentcore-observability"

  resource_policy_name = "${local.name_prefix}-transaction-search"
}

# Created only once an image has been pushed (scripts/build_push_agent.sh) and agent_image_tag is set.
module "agent_runtime" {
  source = "../../modules/agentcore-runtime"
  count  = var.agent_image_tag == "" ? 0 : 1

  name          = "${local.agent_runtime_name_prefix}_agent"
  role_arn      = module.iam.agentcore_runtime_role_arn
  container_uri = "${module.ecr.repository_url}:${var.agent_image_tag}"

  environment_variables = {
    AWS_REGION        = var.aws_region
    AGENT_MODEL_ID    = var.agent_model_id
    KNOWLEDGE_BASE_ID = module.knowledge_base.knowledge_base_id
    KB_MAX_DISTANCE   = "0.34"
    AGENT_TOOLS       = var.agent_tools_mode
    GATEWAY_URL       = module.gateway.gateway_url
    VEHICLES_TABLE    = module.dynamodb.table_names["vehicles"]
    MEMORY_ID         = module.memory.memory_id
    METRICS_NAMESPACE = var.metrics_namespace
    OTEL_SERVICE_NAME = "${local.name_prefix}-agent"
  }

  idle_session_timeout_seconds = 300
  log_retention_in_days        = var.log_retention_in_days

  depends_on = [module.agentcore_observability]
}

# Phase 5: tool Lambdas (one package, four handlers, four least-privilege roles) + MCP gateway.
module "tool_lambdas" {
  source = "../../modules/lambda"

  package_path = "${path.root}/../../../dist/lambda-tools.zip"
  common_environment = {
    VEHICLES_TABLE            = module.dynamodb.table_names["vehicles"]
    MAINTENANCE_RECORDS_TABLE = module.dynamodb.table_names["maintenance-records"]
    REMINDERS_TABLE           = module.dynamodb.table_names["reminders"]
    PENDING_ACTIONS_TABLE     = module.dynamodb.table_names["pending-actions"]
    LOG_LEVEL                 = "INFO"
  }

  functions = {
    read_tools = {
      name        = local.lambda_functions.read_tools
      description = "Gateway target: read-only vehicle/maintenance tools"
      handler     = "application.tools.handlers.read_tools"
      role_arn    = module.iam.lambda_role_arns["read_tools"]
    }
    write_proposals = {
      name        = local.lambda_functions.write_proposals
      description = "Gateway target: write PROPOSALS only (pending actions)"
      handler     = "application.tools.handlers.write_proposals"
      role_arn    = module.iam.lambda_role_arns["write_proposals"]
    }
    recall_tool = {
      name        = local.lambda_functions.recall_tool
      description = "Gateway target: NHTSA recalls by make/model/year"
      handler     = "application.tools.handlers.recalls"
      role_arn    = module.iam.lambda_role_arns["recall_tool"]
      timeout     = 60 # NHTSA measured at 12.5-18.7 s to first byte
      environment = { NHTSA_TIMEOUT_SECONDS = "25", NHTSA_MAX_RETRIES = "1" }
    }
    action_executor = {
      name        = local.lambda_functions.action_executor
      description = "Executes CONFIRMED pending actions; invoked by the app server only (not a gateway target)"
      handler     = "application.tools.handlers.action_executor"
      role_arn    = module.iam.lambda_role_arns["action_executor"]
    }
  }

  depends_on = [module.cloudwatch] # pre-created log groups (bounded retention)
}

locals {
  tool_schemas = jsondecode(file("${path.module}/tool_schemas.json")) # generated from application/tools/catalog.py
}

module "gateway" {
  source = "../../modules/agentcore-gateway"

  name     = "${local.name_prefix}-tools"
  role_arn = module.iam.gateway_role_arn

  targets = {
    "readTools" = {
      description = "Read-only vehicle, history, expense and schedule tools"
      lambda_arn  = module.tool_lambdas.function_arns["read_tools"]
      tools       = local.tool_schemas["readTools"]
    }
    "writeProposals" = {
      description = "Write proposals (pending actions); execution needs user confirmation in the app"
      lambda_arn  = module.tool_lambdas.function_arns["write_proposals"]
      tools       = local.tool_schemas["writeProposals"]
    }
    "recalls" = {
      description = "NHTSA recall campaigns by make/model/year"
      lambda_arn  = module.tool_lambdas.function_arns["recall_tool"]
      tools       = local.tool_schemas["recalls"]
    }
  }
}

# Phase 6: AgentCore Memory. Short-term events per (user, session); long-term preferences + summaries per user.
module "memory" {
  source = "../../modules/agentcore-memory"

  name              = "${local.agent_runtime_name_prefix}_memory"
  event_expiry_days = 30

  strategies = {
    user_preferences = {
      type               = "USER_PREFERENCE"
      description        = "Owner preferences (answer style, preferred shop, units, reminders)"
      namespace_template = "/users/{actorId}/preferences"
    }
    session_summaries = {
      type               = "SUMMARIZATION"
      description        = "Summaries of past conversations"
      namespace_template = "/users/{actorId}/summaries/{sessionId}"
    }
  }
}

# Phase 8: dashboard + alarms on the agent's EMF metrics and the tool Lambdas.
module "monitoring" {
  source = "../../modules/monitoring"

  name_prefix           = local.name_prefix
  region                = var.aws_region
  metrics_namespace     = var.metrics_namespace
  service_name          = "${local.name_prefix}-agent" # = OTEL_SERVICE_NAME of the runtime
  lambda_function_names = local.lambda_functions
  alert_emails          = var.budget_alert_emails
}
