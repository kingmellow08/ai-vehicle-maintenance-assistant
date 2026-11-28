# Bedrock: Claude invocation denied ("not available for this account")

_Observed 2026-11-26, Phase 2a generation step. Status: **open**._

## Symptom
```
botocore.errorfactory.AccessDeniedException: An error occurred (AccessDeniedException) when calling the
Converse operation: anthropic.claude-haiku-5-5 is not available for this account. You can explore other
available models on Amazon Bedrock. For additional access options, contact AWS Sales ...
```
This happens for every Anthropic model, via both `us.` and `global.` inference profiles. Amazon Nova (`us.amazon.nova-2-lite-v1:0`) works with the same credentials, so IAM, credentials and network are **not** the cause.

## Timeline
| Time (local) | Event |
|---|---|
| 2026-11-25 (Phase 0) | `get-foundation-model-availability` showed `agreementAvailability: NOT_AVAILABLE` for all Claude models; flagged as prerequisite P5 |
| 2026-11-26 10:40 | First generation demos fail with the error above |
| 11:06 | With the user's explicit approval, `create-foundation-model-agreement` accepted the Marketplace offers for **Haiku 5.5** (`offer-u3aih6zr7uw5u`) and **Opus 5.5** (`offer-7sp77cpl4rveu`). Pay-per-token, no upfront fee, "No refunds" |
| 11:07 | Both report `agreementAvailability: AVAILABLE`, `authorizationStatus: AUTHORIZED`, `entitlementAvailability: AVAILABLE` |
| 11:07–11:13 | 12 retries of a 16-token Converse call: still `AccessDeniedException` |
| 11:13 | `global.` profile also denied; Nova 2 Lite OK |

The Anthropic use-case form (`get-use-case-for-model-access`) had already been submitted.

## Likely causes (not yet confirmed)
1. **Activation lag after the Marketplace subscription.** AWS documents that new model access can take some time to become usable after the agreement is created.
2. **An account-level restriction.** The wording "not available for this account … contact AWS Sales" is used when an account isn't eligible for a model yet. Common reasons: new or low-history accounts, a missing or unverified payment method for AWS Marketplace, or an account under review.

## What to do
1. Wait and retry later (the same 16-token test):
   ```bash
   .venv/bin/python -I -c "import boto3;print(boto3.client('bedrock-runtime',region_name='us-east-1').converse(modelId='us.anthropic.claude-haiku-5-5',messages=[{'role':'user','content':[{'text':'Reply OK'}]}],inferenceConfig={'maxTokens':16})['usage'])"
   ```
2. Check the **Bedrock console → Model access** page for any extra prompt or status message.
3. Check **AWS Marketplace → Manage subscriptions** for the two Anthropic subscriptions, and that the account has a valid payment method.
4. If it still fails after a few hours, open an **AWS Support case** (Account and billing, which is free) quoting the error and the offer IDs above.

## Workaround
Use an available model for development generation, e.g. **Amazon Nova 2 Lite** (`us.amazon.nova-2-lite-v1:0`), switched by configuration (`AGENT_MODEL_ID`) plus the IAM allow-list. ADR-0008's model choice stays; only the dev default changes until Claude works.
