# Manual setup guide: every AWS service in this project

This project builds everything with Terraform (see the [README](../README.md)). This guide is for when you want to **understand each AWS service by setting it up yourself**, or check that the Terraform built what you expect.

For every service it explains:
- **What it is**, in plain words
- **Why this project needs it**
- **How to create it by hand** in the AWS Console
- **The exact settings this project uses**
- **How to check it** with a read-only AWS CLI command

> **Before you start**
> - **Region:** everything lives in **us-east-1 (N. Virginia)**. Pick it in the top-right of the Console before each step.
> - **Names:** replace `avma-dev` with your own `<project>-<environment>` if you changed them.
> - **Console labels change over time.** If a button has moved, the *settings* in each section are what matter. The Terraform module named at the end of each section is the authoritative version.
> - **Cost:** a few services cost money while they exist (see [Costs](#costs-and-cleanup)). Delete what you create when you're done.

## Contents

| # | Service | What it does here | Order |
|---|---|---|---|
| 0 | [Bedrock model access](#0-bedrock-model-access) | Lets your account use the AI models | First |
| 1 | [S3 state bucket](#1-s3-state-bucket-terraform-only) | Stores Terraform's memory of what it built | Terraform only |
| 2 | [AWS Budgets](#2-aws-budgets) | Emails you before spending gets out of hand | Early |
| 3 | [S3 docs bucket](#3-s3-documents-bucket) | Holds the owner's manuals | |
| 4 | [DynamoDB](#4-dynamodb-tables) | The database: vehicles, service records, reminders | |
| 5 | [ECR](#5-ecr-container-registry) | Stores the agent's container image | |
| 6 | [CloudWatch Logs](#6-cloudwatch-log-groups) | Keeps logs for a limited time | |
| 7 | [IAM roles](#7-iam-roles) | Permissions: who may do what | Before 8-13 |
| 8 | [S3 Vectors](#8-s3-vectors) | Stores "meaning fingerprints" of manual text | |
| 9 | [Bedrock Knowledge Base](#9-bedrock-knowledge-base) | Finds the right manual pages for a question | After 3, 8 |
| 10 | [Lambda functions](#10-lambda-functions) | Small programs the agent can call (tools) | After 4 |
| 11 | [AgentCore Gateway](#11-agentcore-gateway) | One front door for all the tools (MCP) | After 10 |
| 12 | [AgentCore Memory](#12-agentcore-memory) | Remembers preferences across conversations | |
| 13 | [AgentCore Runtime](#13-agentcore-runtime) | Hosts the AI agent itself | Last |
| 14 | [Observability](#14-observability-transaction-search) | Lets you see each step the agent took | Any time |
| 15 | [Monitoring](#15-monitoring-dashboard-alarms-alerts) | Dashboard, alarms and alert emails | After 10, 13 |

---

## 0. Bedrock model access
**What:** Amazon Bedrock is AWS's service for using AI models through an API. Some models need a one-time access step.
**Why:** The agent "thinks" with a chat model. The search uses an *embedding* model, which turns text into numbers so similar meanings can be found.

**Steps (Console → Amazon Bedrock):**
1. Open the **model catalog**. Find **Amazon Titan Text Embeddings V2** and **Amazon Nova 2 Lite**.
2. If a model shows a request, enable, or agreement step, complete it.
3. Optional: do the same for **Anthropic Claude Haiku 5.5 / Opus 5.5**. In this account Claude was still refused after accepting the agreement; see [troubleshooting](troubleshooting/bedrock-claude-access-denied.md).

**Settings used:**
- Embedding model: `amazon.titan-embed-text-v2:0`, 1024 dimensions.
- Chat model: `us.amazon.nova-2-lite-v1:0`. The intended model is `us.anthropic.claude-haiku-5-5` ([ADR-0008](decisions/0008-model-selection.md)).

**Check:** `aws bedrock list-foundation-models --region us-east-1 --query "modelSummaries[?contains(modelId,'titan-embed-text-v2')].modelId"`

## 1. S3 state bucket (Terraform only)
**What:** Terraform records what it created in a "state file". This bucket keeps that file safe and shared, and the state file's lock stops two people changing things at once.
**Why:** You only need this if you use Terraform. If you're building everything by hand, skip it.
**Settings:**
- Name `avma-tfstate-<account-id>-us-east-1`
- Versioning on
- Encryption on (SSE-S3)
- All public access blocked
- Locking uses S3's native lock file (`use_lockfile`), with no DynamoDB lock table ([ADR-0009](decisions/0009-remote-state-s3-native-locking.md))

**Built by:** `infrastructure/bootstrap/`.

## 2. AWS Budgets
**What:** A spending alarm. It emails you when actual or forecast spend crosses a limit.
**Why:** AI models and always-on services can cost money quietly. Set this up before anything else that bills.

**Steps (Console → Billing and Cost Management → Budgets → Create budget):**
1. Choose a **Cost budget**, monthly.
2. Set the amount to **$25**.
3. Add alerts at **50%, 80% and 100% of actual** spend, plus **100% of forecasted** spend. Enter your email.

**Check:** `aws budgets describe-budgets --account-id <your-account-id>`
**Built by:** `infrastructure/modules/budgets`.

## 3. S3 documents bucket
**What:** S3 is AWS file storage. This bucket holds the owner's manual PDFs, plus a small `.metadata.json` file next to each PDF that says which make, model and year it's for.
**Why:** The Knowledge Base (step 9) reads the manuals from here.

**Steps (Console → S3 → Create bucket):**
1. Name it `avma-dev-docs-<something-unique>`. Bucket names are global.
2. Keep **Block all public access** on.
3. Turn **Versioning** on.
4. Keep default encryption (SSE-S3).
5. Optional: add a lifecycle rule that deletes old (noncurrent) versions after **30 days**.

**About the manuals:** they're copyrighted, so they're **not** in this repo. Download them yourself from the URLs in `data/metadata/manuals-manifest.yaml` and place them under `data/manuals/<vehicle>/`. Then run `make kb-sync`, which uploads them with the right metadata and starts indexing.

**Built by:** `infrastructure/modules/s3`.

## 4. DynamoDB tables
**What:** DynamoDB is AWS's serverless database. It's fast, pay-per-request, and has no servers to manage.
**Why:** It's the **single source of truth** for each user's vehicles, mileage, service history, costs and reminders. The AI never makes these up; it reads them from here.

**Steps (Console → DynamoDB → Create table), four times.** Use **On-demand** capacity for all four, and turn on **Point-in-time recovery** (7 days).

| Table | Partition key | Sort key | Extra |
|---|---|---|---|
| `avma-dev-vehicles` | `user_id` (String) | `vehicle_id` (String) | |
| `avma-dev-maintenance-records` | `vehicle_id` (String) | `record_sk` (String) | Index `by-service-type`: partition `vehicle_service`, sort `service_date` |
| `avma-dev-reminders` | `vehicle_id` (String) | `reminder_id` (String) | Index `open-by-due-date`: partition `vehicle_id`, sort `open_due_date` |
| `avma-dev-pending-actions` | `action_id` (String) | | **TTL** on attribute `expires_at` |

Why each design choice:
- **`vehicles` is keyed by `user_id` first**, so a user can only ever look up their own cars.
- **`record_sk` is `<date>#<id>`**, so service history comes back in date order for free.
- **`pending-actions` uses TTL**, so a change the user never confirmed deletes itself after 15 minutes.

Full reasoning: [ADR-0004](decisions/0004-dynamodb-multi-table-design.md).

**Sample data:** `make seed-dev` adds two test users. Alice has a 2020 Camry and Bob has a 2020 Civic.
**Check:** `aws dynamodb describe-table --table-name avma-dev-vehicles --query "Table.KeySchema"`
**Built by:** `infrastructure/modules/dynamodb`.

## 5. ECR (container registry)
**What:** Elastic Container Registry stores Docker images, the packaged form of an app.
**Why:** AgentCore Runtime (step 13) runs the agent from an image stored here.

**Steps (Console → ECR → Create repository):**
1. Name it `avma-dev-agent` and make it **Private**.
2. Set **Tag immutability** to on, so a tag always means the same image.
3. Turn on **scan on push**.
4. Add a lifecycle rule to keep the last **5** images (and expire untagged ones).

**Push an image:** `make agent-push`. It builds for ARM64 (the chip type Runtime uses) and prints `AGENT_IMAGE_TAG=...`.
**Check:** `aws ecr describe-images --repository-name avma-dev-agent --query "imageDetails[].imageTags"`
**Built by:** `infrastructure/modules/ecr`.

## 6. CloudWatch log groups
**What:** CloudWatch Logs collects the text output of your programs.
**Why:** It's for debugging. Retention is set so logs don't pile up and cost money forever.

**Steps (Console → CloudWatch → Log groups → Create):**
- Create `/aws/lambda/<function-name>` for each Lambda in step 10, plus `/avma/dev/application`.
- Set **retention to 14 days**.

**Built by:** `infrastructure/modules/cloudwatch`.

## 7. IAM roles
**What:** IAM controls permissions. A *role* is a set of permissions that a service (not a person) uses.
**Why:** Each part of the system gets **only the permissions it needs**. That's called "least privilege". If something goes wrong, the damage stays small.

**Roles this project creates:**

| Role | Used by | Allowed to | Not allowed to |
|---|---|---|---|
| Agent runtime role | AgentCore Runtime | Call the chat model, search the Knowledge Base, call the Gateway, read the `vehicles` table, read/write its own Memory | Write any table |
| Read-tools role | Lambda | Read (Get/Query) vehicles, records and reminders | Write anything |
| Write-proposals role | Lambda | Check vehicle ownership; create items in `pending-actions` | Change real records |
| Recall-tool role | Lambda | Write its own logs (it only calls the public NHTSA API) | Touch any table |
| Action-executor role | Lambda | Write records, **but only after the user clicks Confirm** | Be called by the AI |
| Gateway role | AgentCore Gateway | Invoke the 3 tool Lambdas | Invoke the executor |
| Knowledge Base role | Bedrock KB | Read the docs bucket, use the vector index, call the embedding model | Anything else |

**Steps (Console → IAM → Roles → Create role):**
1. Choose **Custom trust policy**.
2. Set the service that may use the role: `lambda.amazonaws.com` for Lambdas, `bedrock-agentcore.amazonaws.com` for Runtime and Gateway, `bedrock.amazonaws.com` for the KB.
3. Add an **inline policy** that names specific resource ARNs, never `*`.

The exact policies are in `infrastructure/modules/iam/main.tf`. Copying them is the most reliable way to build these by hand.

## 8. S3 Vectors
**What:** A special kind of S3 bucket that stores **vectors**. A vector is a list of numbers that captures the meaning of a piece of text, so "how much oil does it take?" can find the "oil capacity" page even when the words differ.
**Why:** It's the search index behind the Knowledge Base. It's much cheaper than a dedicated vector database for a project this size ([ADR-0001](decisions/0001-s3-vectors-as-vector-store.md)).

**Steps (Console → S3 → Vector buckets → Create):**
1. Create a vector bucket, `avma-dev-kb-<unique>`.
2. Create an index in it:
   - **Dimension:** `1024`, matching the embedding model.
   - **Distance metric:** **Cosine**.
   - **Non-filterable metadata keys:** `AMAZON_BEDROCK_TEXT` and `AMAZON_BEDROCK_METADATA`. Bedrock needs these exact two names.

**Check:** `aws s3vectors list-indexes --vector-bucket-name <bucket>`
**Built by:** `infrastructure/modules/s3-vectors`.

## 9. Bedrock Knowledge Base
**What:** A managed **RAG** pipeline (Retrieval-Augmented Generation). It splits the manuals into small chunks, turns each into a vector, stores the vectors, and returns the best-matching chunks for a question.
**Why:** The AI answers manual questions from **real manual pages, with page citations**, instead of from its general training.

**Steps (Console → Amazon Bedrock → Knowledge Bases → Create → Knowledge Base with vector store):**
1. Name it `avma-dev-manuals` and use the KB role from step 7.
2. Data source: **S3**, pointing at the docs bucket from step 3.
3. Chunking: **Fixed size**, **200 tokens**, **10% overlap**. This setting won a measured comparison ([ADR-0014](decisions/0014-chunking-and-guard-threshold.md)).
4. Embedding model: **Titan Text Embeddings V2**, 1024 dimensions.
5. Vector store: **S3 Vectors**, using the bucket and index from step 8.
6. After creating it, press **Sync** (or run `make kb-sync`) to index the manuals.

**Filtering:** each manual's `.metadata.json` says its `make`, `model` and `model_year`. The agent filters every search by the **selected vehicle from the database**, so a Camry owner never gets Civic pages.

**Check:** `aws bedrock-agent list-knowledge-bases`
**Built by:** `infrastructure/modules/bedrock-knowledge-base`.

## 10. Lambda functions
**What:** Lambda runs small pieces of code on demand, with no servers.
**Why:** These are the agent's **tools**. Each has its own narrow permissions (step 7).

| Function | What it does |
|---|---|
| `avma-dev-vehicle-read-tools` | Vehicle profile, service history, last service, expense totals, what's due next |
| `avma-dev-vehicle-write-proposals` | *Proposes* a change (e.g. "log an oil change"). It does **not** save it. |
| `avma-dev-recall-tool` | Looks up NHTSA recalls for the make, model and year |
| `avma-dev-action-executor` | Saves a proposed change, **only** after the user confirms. The AI can't call it. |

**Steps (Console → Lambda → Create function), for each:**
1. Runtime **Python 3.13**, architecture **arm64**.
2. Use the matching role from step 7.
3. Upload `dist/lambda-tools.zip`, which you build with `make lambda-build`.
4. Set the handler to `application.tools.handlers.<read_tools | write_proposals | recalls | action_executor>`.
5. Set the timeout to **15 s**, or **60 s** for the recall tool, because the NHTSA site can be slow. Give the recall tool `NHTSA_TIMEOUT_SECONDS=25` and `NHTSA_MAX_RETRIES=1`.
6. Add the table-name environment variables: `VEHICLES_TABLE`, `MAINTENANCE_RECORDS_TABLE`, `REMINDERS_TABLE` and `PENDING_ACTIONS_TABLE`.

**Check:** `aws lambda get-function-configuration --function-name avma-dev-recall-tool --query "[Runtime,Architectures,Timeout]"`
**Built by:** `infrastructure/modules/lambda`.

## 11. AgentCore Gateway
**What:** A single, secure front door that turns your Lambdas into tools any AI agent can discover and call using **MCP** (Model Context Protocol, an open standard for connecting AI to tools).
**Why:** The agent doesn't need to know about Lambda. It asks the Gateway "what tools do you have?" and calls them by name.

**Steps (Console → Amazon Bedrock AgentCore → Gateways → Create):**
1. Name it `avma-dev-tools`, protocol **MCP**.
2. Set **Inbound auth** to **AWS IAM**, so only callers with AWS credentials and permission get in ([ADR-0007](decisions/0007-gateway-inbound-auth-aws-iam.md)).
3. Set the **service role** to the Gateway role from step 7.
4. Add three **targets**, all of type Lambda: `readTools`, `writeProposals` and `recalls`. Use letters only, no hyphens: some models (e.g. Nova Pro) fail on tool names containing `-`. Each target uses the gateway's IAM role as its outbound credential.
5. Give each target its tool definitions. These are generated for you in `infrastructure/environments/dev/tool_schemas.json` by `make tool-schemas`.

**Do not** add the action-executor as a target. Keeping it off the Gateway is what stops the AI from saving changes on its own.

**Check:** `aws bedrock-agentcore-control list-gateways`, then `aws bedrock-agentcore-control list-gateway-targets --gateway-identifier <id>`
**Built by:** `infrastructure/modules/agentcore-gateway`.

## 12. AgentCore Memory
**What:** Managed memory for agents. **Short-term** memory keeps the turns of the current conversation. **Long-term** memory automatically pulls useful things out of conversations, like "prefers short answers".
**Why:** The assistant remembers **preferences**. It does *not* remember vehicle facts; those always come fresh from DynamoDB ([ADR-0017](decisions/0017-memory-scope-and-authority.md)).

**Steps (Console → Amazon Bedrock AgentCore → Memory → Create):**
1. Name it `avma_dev_memory`. Only letters, numbers and underscores are allowed.
2. Set **event expiry** to **30 days**.
3. Add two built-in strategies:
   - **User preferences**, namespace `/users/{actorId}/preferences`
   - **Summarization**, namespace `/users/{actorId}/summaries/{sessionId}`
4. **Don't** add the "semantic facts" strategy, on purpose.

The `{actorId}` part is what keeps each user's memories separate. The agent always fills it with the trusted user ID.

**Check:** `aws bedrock-agentcore-control list-memories`
**Built by:** `infrastructure/modules/agentcore-memory`.

## 13. AgentCore Runtime
**What:** Serverless hosting for AI agents. Each conversation gets its own isolated micro-VM. It scales automatically and you pay per use.
**Why:** It runs our agent (Python + Strands Agents) without you managing servers or containers.

**Steps (Console → Amazon Bedrock AgentCore → Runtime → Create agent):**
1. Name it `avma_dev_agent`.
2. Set the **container image** to the ECR image from step 5, using the tag printed by `make agent-push`.
3. Use the runtime role from step 7.
4. Network: **Public** (AWS-managed). It's still only callable with AWS IAM credentials; there's no open URL.
5. Add these environment variables (values from your other resources):
   - `AWS_REGION`
   - `AGENT_MODEL_ID`
   - `KNOWLEDGE_BASE_ID`
   - `KB_MAX_DISTANCE=0.34`
   - `AGENT_TOOLS=gateway`
   - `GATEWAY_URL`
   - `VEHICLES_TABLE`
   - `MEMORY_ID`
   - `OTEL_SERVICE_NAME`

**Try it:** `make agent-invoke VEHICLE=veh-alice-camry PROMPT="How much oil does my car take?"`
**Check:** `aws bedrock-agentcore-control list-agent-runtimes`
**Built by:** `infrastructure/modules/agentcore-runtime`.

## 14. Observability (Transaction Search)
**What:** Tracing. Each question becomes a timeline: model call → tool call → database read, with timings.
**Why:** When an answer is wrong or slow, you can see exactly which step caused it.

**Steps (Console → CloudWatch → Settings → Transaction Search → Enable):**
- Send X-Ray traces to CloudWatch Logs. This creates a log resource policy that lets X-Ray write spans.

**Check:** `aws xray get-trace-segment-destination`. It should say `CloudWatchLogs`.

**Where to find the agent's traces:** the agent's own log group, `/aws/bedrock-agentcore/runtimes/<agent-id>-DEFAULT`, in the `spans` stream. They are *not* in `aws/spans`, which only receives the Lambda traces.
**Built by:** `infrastructure/modules/agentcore-observability`.

## 15. Monitoring (dashboard, alarms, alerts)
**What:** a one-page dashboard, three alarms, and an SNS topic that emails you when an alarm fires.
**Why:** so you hear about broken tools, slow answers, or someone probing for other users' data without having to watch logs.

**Metrics source:** the agent prints one small JSON line per answer in CloudWatch's *Embedded Metric Format*, which CloudWatch turns into metrics automatically. It's namespace `AVMA`, dimension `Service = avma-dev-agent`, with 9 metrics such as `LatencyMs`, `InputTokens` and `GroundingRewrites`. Nothing to set up by hand.

**Steps (Console):**
1. **SNS → Topics → Create topic**: Standard, named `avma-dev-alerts`. Add an **email** subscription and click the confirmation link AWS sends you. Leave encryption off, or use your *own* KMS key: alarms can't publish to a topic encrypted with the default `aws/sns` key.
2. **CloudWatch → Alarms → Create alarm**, three times:
   - **Tool Lambda errors:** metric math `m0+m1+m2+m3` over `AWS/Lambda Errors` for the 4 functions, Sum, 5 min, ≥ 1.
   - **Answer latency:** `AVMA LatencyMs` (Service = avma-dev-agent), statistic p90, 5 min, > 20,000 for 3 periods.
   - **Identity overrides:** `AVMA IdentityOverrides`, Sum, 5 min, ≥ 3.

   For each, set **treat missing data** to *not breaching* and the action to the topic.
3. **CloudWatch → Dashboards → Create**: `avma-dev-assistant`, with line graphs of the metrics above plus Lambda errors and duration.

**Check:** `aws cloudwatch describe-alarms --alarm-name-prefix avma-dev --query "MetricAlarms[].[AlarmName,StateValue]"`
**Built by:** `infrastructure/modules/monitoring`.

---

## Costs and cleanup

| Costs money while it exists | Costs money only when used |
|---|---|
| ECR image storage (cents), S3 storage (cents), DynamoDB point-in-time recovery (cents), 3 alarms watching 6 metrics (~$0.60/month at $0.10 per alarm metric), 9 custom metrics (~$2.70/month at $0.30 each; prices from the AWS Price List API, 2026-11-28) | Bedrock model calls, embeddings, AgentCore Runtime, Gateway and Memory requests, Lambda, NHTSA calls (free API) |

Nothing in this project runs a server around the clock. Most cost comes from **model calls while you test**.

**To delete everything built with Terraform:**
1. Run `make dev-destroy-plan` and read the plan.
2. Run `make dev-destroy`.

**If you built by hand,** delete in reverse order: 13 → 0. Empty the S3 and vector buckets before deleting them.
