data "aws_caller_identity" "current" {}
data "aws_region" "current" {}
data "aws_partition" "current" {}

locals {
  account_id = data.aws_caller_identity.current.account_id
  region     = data.aws_region.current.region
  partition  = data.aws_partition.current.partition

  # Cross-region inference profiles live in this region/account; the underlying
  # foundation models can be served from any region the profile routes to.
  inference_profile_arns = [
    for id in var.bedrock_inference_profile_ids :
    "arn:${local.partition}:bedrock:${local.region}:${local.account_id}:inference-profile/${id}"
  ]
  foundation_model_arns = [
    for id in var.bedrock_foundation_model_ids :
    "arn:${local.partition}:bedrock:*::foundation-model/${id}"
  ]

  runtime_log_group_prefix = "arn:${local.partition}:logs:${local.region}:${local.account_id}:log-group:/aws/bedrock-agentcore/runtimes/${var.agent_runtime_name_prefix}"

  t = var.dynamodb_table_arns
  i = var.dynamodb_index_arns
}

############################################
# AgentCore Runtime execution role
############################################
data "aws_iam_policy_document" "agentcore_runtime_trust" {
  statement {
    sid     = "AssumeRolePolicy"
    effect  = "Allow"
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["bedrock-agentcore.amazonaws.com"]
    }

    # Confused-deputy protection: only AgentCore resources in this account may assume the role.
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }

    condition {
      test     = "ArnLike"
      variable = "aws:SourceArn"
      values   = ["arn:${local.partition}:bedrock-agentcore:${local.region}:${local.account_id}:*"]
    }
  }
}

resource "aws_iam_role" "agentcore_runtime" {
  name                 = "${var.name_prefix}-agentcore-runtime"
  description          = "Execution role for the AVMA agent hosted on Bedrock AgentCore Runtime"
  assume_role_policy   = data.aws_iam_policy_document.agentcore_runtime_trust.json
  max_session_duration = 3600

  tags = var.tags
}

data "aws_iam_policy_document" "agentcore_runtime" {
  statement {
    sid       = "ECRImageAccess"
    actions   = ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"]
    resources = [var.ecr_repository_arn]
  }

  statement {
    sid       = "ECRTokenAccess"
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"] # GetAuthorizationToken does not support resource-level permissions.
  }

  statement {
    sid       = "RuntimeLogGroups"
    actions   = ["logs:CreateLogGroup", "logs:DescribeLogStreams"]
    resources = ["${local.runtime_log_group_prefix}*"]
  }

  statement {
    sid       = "RuntimeLogStreams"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${local.runtime_log_group_prefix}*:log-stream:*"]
  }

  statement {
    sid       = "DescribeLogGroups"
    actions   = ["logs:DescribeLogGroups"]
    resources = ["arn:${local.partition}:logs:${local.region}:${local.account_id}:log-group:*"] # List-type API.
  }

  statement {
    sid = "XRayTracing"
    actions = [
      "xray:PutTraceSegments",
      "xray:PutTelemetryRecords",
      "xray:GetSamplingRules",
      "xray:GetSamplingTargets",
    ]
    resources = ["*"] # X-Ray write APIs do not support resource-level permissions.
  }

  statement {
    sid       = "PutAgentMetrics"
    actions   = ["cloudwatch:PutMetricData"]
    resources = ["*"] # PutMetricData has no resource ARN; scoped by namespace below.

    condition {
      test     = "StringEquals"
      variable = "cloudwatch:namespace"
      values   = concat(["bedrock-agentcore"], var.custom_metric_namespaces)
    }
  }

  statement {
    sid = "GetAgentAccessToken"
    actions = [
      "bedrock-agentcore:GetWorkloadAccessToken",
      "bedrock-agentcore:GetWorkloadAccessTokenForJWT",
      "bedrock-agentcore:GetWorkloadAccessTokenForUserId",
    ]
    resources = [
      "arn:${local.partition}:bedrock-agentcore:${local.region}:${local.account_id}:workload-identity-directory/default",
      "arn:${local.partition}:bedrock-agentcore:${local.region}:${local.account_id}:workload-identity-directory/default/workload-identity/${var.agent_runtime_name_prefix}*",
    ]
  }

  statement {
    sid       = "BedrockModelInvocation"
    actions   = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"]
    resources = concat(local.inference_profile_arns, local.foundation_model_arns)
  }
}

# Phase 3: KB retrieval + per-runtime span delivery (unified traces destination needs PutResourcePolicy).
data "aws_iam_policy_document" "agentcore_runtime_phase3" {
  statement {
    sid       = "SpansToOwnLogGroup"
    actions   = ["logs:PutResourcePolicy"]
    resources = ["${local.runtime_log_group_prefix}*"]
  }

  dynamic "statement" {
    for_each = length(var.knowledge_base_arns) > 0 ? [1] : []
    content {
      sid       = "RetrieveFromKnowledgeBase"
      actions   = ["bedrock:Retrieve"]
      resources = var.knowledge_base_arns
    }
  }
}

resource "aws_iam_role_policy" "agentcore_runtime_phase3" {
  name   = "agentcore-runtime-rag"
  role   = aws_iam_role.agentcore_runtime.id
  policy = data.aws_iam_policy_document.agentcore_runtime_phase3.json
}

resource "aws_iam_role_policy" "agentcore_runtime" {
  name   = "agentcore-runtime-base"
  role   = aws_iam_role.agentcore_runtime.id
  policy = data.aws_iam_policy_document.agentcore_runtime.json
}

############################################
# Lambda execution roles (one per privilege level)
############################################
data "aws_iam_policy_document" "lambda_trust" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "lambda" {
  for_each = var.lambda_log_group_arns

  name               = "${var.name_prefix}-lambda-${replace(each.key, "_", "-")}"
  description        = "Execution role for the ${each.key} Lambda"
  assume_role_policy = data.aws_iam_policy_document.lambda_trust.json

  tags = merge(var.tags, { LambdaRole = each.key })
}

# Common to every Lambda: write to its own pre-created log group + X-Ray.
data "aws_iam_policy_document" "lambda_base" {
  for_each = var.lambda_log_group_arns

  statement {
    sid       = "OwnLogGroupOnly"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${each.value}:log-stream:*"]
  }

  statement {
    sid       = "XRayTracing"
    actions   = ["xray:PutTraceSegments", "xray:PutTelemetryRecords"]
    resources = ["*"] # X-Ray write APIs do not support resource-level permissions.
  }
}

resource "aws_iam_role_policy" "lambda_base" {
  for_each = var.lambda_log_group_arns

  name   = "base"
  role   = aws_iam_role.lambda[each.key].id
  policy = data.aws_iam_policy_document.lambda_base[each.key].json
}

# Read tools: query vehicles, records and reminders. No write actions at all.
data "aws_iam_policy_document" "read_tools" {
  statement {
    sid     = "ReadVehicleData"
    actions = ["dynamodb:GetItem", "dynamodb:BatchGetItem", "dynamodb:Query"]
    resources = [
      local.t.vehicles,
      local.t.maintenance_records, local.i.maintenance_records,
      local.t.reminders, local.i.reminders,
    ]
  }
}

# Write proposals: may verify ownership and create a PendingAction — nothing else.
data "aws_iam_policy_document" "write_proposals" {
  statement {
    sid       = "VerifyOwnership"
    actions   = ["dynamodb:GetItem"]
    resources = [local.t.vehicles]
  }

  statement {
    sid       = "CreatePendingAction"
    actions   = ["dynamodb:PutItem"]
    resources = [local.t.pending_actions]
  }
}

# Action executor: the only principal that mutates application data (ADR-0005).
# TransactWriteItems is authorized per underlying action (Put/Update/ConditionCheck).
data "aws_iam_policy_document" "action_executor" {
  statement {
    sid       = "ConsumePendingAction"
    actions   = ["dynamodb:GetItem", "dynamodb:UpdateItem"]
    resources = [local.t.pending_actions]
  }

  statement {
    sid       = "WriteVehicles"
    actions   = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:ConditionCheckItem"]
    resources = [local.t.vehicles]
  }

  statement {
    sid       = "WriteRecordsAndReminders"
    actions   = ["dynamodb:PutItem", "dynamodb:ConditionCheckItem"]
    resources = [local.t.maintenance_records, local.t.reminders]
  }
}

locals {
  # recall_tool intentionally has no data permissions: it only calls api.nhtsa.gov.
  lambda_data_policies = {
    read_tools      = data.aws_iam_policy_document.read_tools.json
    write_proposals = data.aws_iam_policy_document.write_proposals.json
    action_executor = data.aws_iam_policy_document.action_executor.json
  }
}

resource "aws_iam_role_policy" "lambda_data" {
  for_each = { for k, v in local.lambda_data_policies : k => v if contains(keys(var.lambda_log_group_arns), k) }

  name   = "data-access"
  role   = aws_iam_role.lambda[each.key].id
  policy = each.value
}

############################################
# Bedrock Knowledge Base service role (Phase 2b) — created only when var.knowledge_base is set
############################################
locals {
  kb = var.knowledge_base
}

data "aws_iam_policy_document" "kb_trust" {
  count = local.kb == null ? 0 : 1

  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["bedrock.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }

    condition {
      test     = "ArnLike"
      variable = "aws:SourceArn"
      values   = ["arn:${local.partition}:bedrock:${local.region}:${local.account_id}:knowledge-base/*"]
    }
  }
}

resource "aws_iam_role" "knowledge_base" {
  count = local.kb == null ? 0 : 1

  name               = "${var.name_prefix}-bedrock-kb"
  description        = "Service role assumed by the Bedrock Knowledge Base for ingestion and retrieval"
  assume_role_policy = data.aws_iam_policy_document.kb_trust[0].json

  tags = var.tags
}

data "aws_iam_policy_document" "kb" {
  count = local.kb == null ? 0 : 1

  statement {
    sid       = "InvokeEmbeddingModel"
    actions   = ["bedrock:InvokeModel"]
    resources = ["arn:${local.partition}:bedrock:${local.region}::foundation-model/${local.kb.embedding_model_id}"]
  }

  statement {
    sid       = "ListDocsPrefix"
    actions   = ["s3:ListBucket"]
    resources = [local.kb.docs_bucket_arn]

    condition {
      test     = "StringEquals"
      variable = "aws:ResourceAccount"
      values   = [local.account_id]
    }

    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = [for p in local.kb.docs_prefixes : "${p}*"]
    }
  }

  statement {
    sid       = "ReadDocs"
    actions   = ["s3:GetObject"]
    resources = [for p in local.kb.docs_prefixes : "${local.kb.docs_bucket_arn}/${p}*"]

    condition {
      test     = "StringEquals"
      variable = "aws:ResourceAccount"
      values   = [local.account_id]
    }
  }

  statement {
    sid = "VectorIndexReadWrite"
    actions = [
      "s3vectors:PutVectors",
      "s3vectors:GetVectors",
      "s3vectors:DeleteVectors",
      "s3vectors:QueryVectors",
      "s3vectors:GetIndex",
    ]
    resources = [local.kb.vector_index_arn]
  }
}

resource "aws_iam_role_policy" "knowledge_base" {
  count = local.kb == null ? 0 : 1

  name   = "knowledge-base"
  role   = aws_iam_role.knowledge_base[0].id
  policy = data.aws_iam_policy_document.kb[0].json
}

############################################
# Phase 5: AgentCore Gateway execution role (invokes ONLY the tool Lambdas, never the executor)
############################################
data "aws_iam_policy_document" "gateway_trust" {
  count = length(var.gateway_target_function_names) == 0 ? 0 : 1

  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["bedrock-agentcore.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }

    condition {
      test     = "ArnLike"
      variable = "aws:SourceArn"
      values   = ["arn:${local.partition}:bedrock-agentcore:${local.region}:${local.account_id}:gateway/*"]
    }
  }
}

resource "aws_iam_role" "gateway" {
  count = length(var.gateway_target_function_names) == 0 ? 0 : 1

  name               = "${var.name_prefix}-agentcore-gateway"
  description        = "AgentCore Gateway execution role: invokes the tool Lambdas only"
  assume_role_policy = data.aws_iam_policy_document.gateway_trust[0].json

  tags = var.tags
}

data "aws_iam_policy_document" "gateway" {
  count = length(var.gateway_target_function_names) == 0 ? 0 : 1

  statement {
    sid       = "InvokeToolLambdasOnly"
    actions   = ["lambda:InvokeFunction"]
    resources = [for n in var.gateway_target_function_names : "arn:${local.partition}:lambda:${local.region}:${local.account_id}:function:${n}"]
  }
}

resource "aws_iam_role_policy" "gateway" {
  count = length(var.gateway_target_function_names) == 0 ? 0 : 1

  name   = "invoke-tool-lambdas"
  role   = aws_iam_role.gateway[0].id
  policy = data.aws_iam_policy_document.gateway[0].json
}

# Runtime additions for Phase 5: call the gateway (SigV4) + read the selected vehicle record (ownership check and
# KB filter at agent start). No other DynamoDB access: all other data goes through the gateway Lambdas.
data "aws_iam_policy_document" "agentcore_runtime_phase5" {
  count = length(var.gateway_arns) == 0 ? 0 : 1

  statement {
    sid       = "InvokeOwnGateway"
    actions   = ["bedrock-agentcore:InvokeGateway"]
    resources = var.gateway_arns
  }

  statement {
    sid       = "ReadVehicleRecordOnly"
    actions   = ["dynamodb:GetItem"]
    resources = [local.t.vehicles]
  }
}

resource "aws_iam_role_policy" "agentcore_runtime_phase5" {
  count = length(var.gateway_arns) == 0 ? 0 : 1

  name   = "agentcore-runtime-gateway"
  role   = aws_iam_role.agentcore_runtime.id
  policy = data.aws_iam_policy_document.agentcore_runtime_phase5[0].json
}

# Phase 6: AgentCore Memory data-plane access for the runtime, on the project's memory resource only.
data "aws_iam_policy_document" "agentcore_runtime_phase6" {
  count = length(var.memory_arns) == 0 ? 0 : 1

  statement {
    sid = "ConversationMemory"
    actions = [
      "bedrock-agentcore:CreateEvent",
      "bedrock-agentcore:ListEvents",
      "bedrock-agentcore:GetEvent",
      "bedrock-agentcore:DeleteEvent",
      "bedrock-agentcore:RetrieveMemoryRecords",
      "bedrock-agentcore:GetMemoryRecord",
      "bedrock-agentcore:ListMemoryRecords",
    ]
    resources = var.memory_arns
  }
}

resource "aws_iam_role_policy" "agentcore_runtime_phase6" {
  count = length(var.memory_arns) == 0 ? 0 : 1

  name   = "agentcore-runtime-memory"
  role   = aws_iam_role.agentcore_runtime.id
  policy = data.aws_iam_policy_document.agentcore_runtime_phase6[0].json
}
