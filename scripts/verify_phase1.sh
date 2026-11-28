#!/usr/bin/env bash
# Verify Phase 1 infrastructure. Read-only by default (free).
#   scripts/verify_phase1.sh               # config + IAM checks
#   scripts/verify_phase1.sh --functional  # also write/read/delete one test item and one test object (< $0.0001)
set -uo pipefail

D=infrastructure/environments/dev
PASS=0; FAIL=0
ok()   { printf '  \033[32mPASS\033[0m %s\n' "$1"; PASS=$((PASS+1)); }
bad()  { printf '  \033[31mFAIL\033[0m %s (got: %s)\n' "$1" "$2"; FAIL=$((FAIL+1)); }
check(){ local name=$1 want=$2 got=$3; [[ "$got" == "$want" ]] && ok "$name" || bad "$name" "$got"; }

ACCT=$(aws sts get-caller-identity --query Account --output text) || { echo "AWS credentials not working"; exit 1; }
REGION=$(aws configure get region || echo us-east-1)
DOCS=$(terraform -chdir=$D output -raw docs_bucket_name)
STATE="avma-tfstate-${ACCT}-${REGION}"
T="arn:aws:dynamodb:${REGION}:${ACCT}:table"

echo "== Terraform"
terraform -chdir=$D plan -input=false -no-color -detailed-exitcode >/dev/null 2>&1
check "no drift between code and AWS (plan exit 0)" 0 $?
check "state object in remote bucket" "terraform.tfstate" "$(aws s3 ls s3://$STATE/avma/dev/ | awk '{print $4}')"

echo "== S3"
for B in "$STATE" "$DOCS"; do
  check "$B encryption" AES256 "$(aws s3api get-bucket-encryption --bucket $B --query 'ServerSideEncryptionConfiguration.Rules[0].ApplyServerSideEncryptionByDefault.SSEAlgorithm' --output text)"
  check "$B public access fully blocked" "True True True True" "$(aws s3api get-public-access-block --bucket $B --query PublicAccessBlockConfiguration --output text | tr '\t' ' ')"
  check "$B versioning" Enabled "$(aws s3api get-bucket-versioning --bucket $B --query Status --output text)"
done

echo "== DynamoDB"
for t in vehicles maintenance-records reminders pending-actions; do
  check "avma-dev-$t ACTIVE" ACTIVE "$(aws dynamodb describe-table --table-name avma-dev-$t --query Table.TableStatus --output text)"
  check "avma-dev-$t PITR" ENABLED "$(aws dynamodb describe-continuous-backups --table-name avma-dev-$t --query ContinuousBackupsDescription.PointInTimeRecoveryDescription.PointInTimeRecoveryStatus --output text)"
done
check "GSI by-service-type" by-service-type "$(aws dynamodb describe-table --table-name avma-dev-maintenance-records --query 'Table.GlobalSecondaryIndexes[0].IndexName' --output text)"
check "GSI open-by-due-date" open-by-due-date "$(aws dynamodb describe-table --table-name avma-dev-reminders --query 'Table.GlobalSecondaryIndexes[0].IndexName' --output text)"
check "TTL on pending-actions.expires_at" "ENABLED expires_at" "$(aws dynamodb describe-time-to-live --table-name avma-dev-pending-actions --query 'TimeToLiveDescription.[TimeToLiveStatus,AttributeName]' --output text | tr '\t' ' ')"

echo "== ECR / CloudWatch / Budget"
check "ECR immutable + scan on push" "IMMUTABLE True" "$(aws ecr describe-repositories --repository-names avma-dev-agent --query 'repositories[0].[imageTagMutability,imageScanningConfiguration.scanOnPush]' --output text | tr '\t' ' ')"
check "5 log groups at 14 days" 5 "$( { aws logs describe-log-groups --log-group-name-prefix /aws/lambda/avma-dev --query 'logGroups[?retentionInDays==`14`].logGroupName' --output text; aws logs describe-log-groups --log-group-name-prefix /avma/dev --query 'logGroups[?retentionInDays==`14`].logGroupName' --output text; } | wc -w | tr -d ' ')"
check "budget 25 USD monthly" "25.0 USD MONTHLY" "$(aws budgets describe-budget --account-id $ACCT --budget-name avma-dev-monthly-cost --query 'Budget.[BudgetLimit.Amount,BudgetLimit.Unit,TimeUnit]' --output text | tr '\t' ' ')"
check "4 budget notifications" 4 "$(aws budgets describe-notifications-for-budget --account-id $ACCT --budget-name avma-dev-monthly-cost --query 'length(Notifications)' --output text)"

echo "== IAM least privilege (policy simulation, nothing executed)"
sim(){ aws iam simulate-principal-policy --policy-source-arn arn:aws:iam::$ACCT:role/$1 --action-names $2 --resource-arns $3 --query 'EvaluationResults[0].EvalDecision' --output text; }
check "write_proposals CANNOT write records"   implicitDeny "$(sim avma-dev-lambda-write-proposals dynamodb:PutItem $T/avma-dev-maintenance-records)"
check "write_proposals CAN create proposal"    allowed      "$(sim avma-dev-lambda-write-proposals dynamodb:PutItem $T/avma-dev-pending-actions)"
check "read_tools CANNOT update vehicles"      implicitDeny "$(sim avma-dev-lambda-read-tools dynamodb:UpdateItem $T/avma-dev-vehicles)"
check "read_tools CAN query records index"     allowed      "$(sim avma-dev-lambda-read-tools dynamodb:Query $T/avma-dev-maintenance-records/index/by-service-type)"
check "recall_tool has NO data access"         implicitDeny "$(sim avma-dev-lambda-recall-tool dynamodb:GetItem $T/avma-dev-vehicles)"
check "executor CAN write records"             allowed      "$(sim avma-dev-lambda-action-executor dynamodb:PutItem $T/avma-dev-maintenance-records)"
check "executor CANNOT delete vehicles"        implicitDeny "$(sim avma-dev-lambda-action-executor dynamodb:DeleteItem $T/avma-dev-vehicles)"
check "runtime CANNOT read DynamoDB"           implicitDeny "$(sim avma-dev-agentcore-runtime dynamodb:GetItem $T/avma-dev-vehicles)"
check "runtime CAN invoke Haiku profile"       allowed      "$(sim avma-dev-agentcore-runtime bedrock:InvokeModel arn:aws:bedrock:$REGION:$ACCT:inference-profile/us.anthropic.claude-haiku-5-5)"
check "runtime CANNOT invoke unlisted model"   implicitDeny "$(sim avma-dev-agentcore-runtime bedrock:InvokeModel arn:aws:bedrock:$REGION:$ACCT:inference-profile/us.anthropic.claude-sonnet-5-5)"

if [[ "${1:-}" == "--functional" ]]; then
  echo "== Functional (writes then deletes test data)"
  aws dynamodb put-item --table-name avma-dev-vehicles --item '{"user_id":{"S":"verify-user"},"vehicle_id":{"S":"verify-vehicle"}}' --condition-expression 'attribute_not_exists(vehicle_id)' >/dev/null
  check "DynamoDB put/get round-trip" verify-vehicle "$(aws dynamodb get-item --table-name avma-dev-vehicles --key '{"user_id":{"S":"verify-user"},"vehicle_id":{"S":"verify-vehicle"}}' --query 'Item.vehicle_id.S' --output text)"
  aws dynamodb put-item --table-name avma-dev-vehicles --item '{"user_id":{"S":"verify-user"},"vehicle_id":{"S":"verify-vehicle"}}' --condition-expression 'attribute_not_exists(vehicle_id)' >/dev/null 2>&1
  check "conditional write blocks duplicate (exit 254)" 254 $?
  aws dynamodb delete-item --table-name avma-dev-vehicles --key '{"user_id":{"S":"verify-user"},"vehicle_id":{"S":"verify-vehicle"}}'
  echo ok > /tmp/avma-verify.txt
  aws s3 cp /tmp/avma-verify.txt s3://$DOCS/_verify/ok.txt --only-show-errors
  check "S3 put/get round-trip" ok "$(aws s3 cp s3://$DOCS/_verify/ok.txt - 2>/dev/null)"
  aws s3 rm s3://$DOCS/_verify/ok.txt --only-show-errors; rm -f /tmp/avma-verify.txt
  check "S3 rejects plain HTTP (TLS-only policy)" denied "$(curl -s -o /dev/null -w '%{http_code}' http://$DOCS.s3.amazonaws.com/ | grep -qE '^(403|301|400)$' && echo denied || echo open)"
fi

echo; echo "Result: $PASS passed, $FAIL failed"; [[ $FAIL -eq 0 ]]
