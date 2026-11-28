# 0008 — Foundation model selection (configurable)

- Status: Accepted (2026-11-25), user decision
- Date: 2026-11-25

## Decision
- **Development iterations:** `us.anthropic.claude-haiku-5-5` (≈ $0.003 per question).
- **Evaluation runs and final comparison:** `us.anthropic.claude-opus-5-5` (≈ $0.11 per question).
- **LLM judge in evaluation:** `us.anthropic.claude-haiku-5-5`.
- Everything reads the model ID from configuration (`AGENT_MODEL_ID`, `JUDGE_MODEL_ID`). The Runtime IAM role allows exactly these two inference profiles and their foundation models (`bedrock_inference_profile_ids` / `bedrock_foundation_model_ids` in Terraform).

## Notes
- Prices (us-east-1, `us.` profile, per 1M tokens): Haiku 5.5 $0.11/$0.55 (≤100K-token prompts); Opus 5.5 $4.40/$22. The `global.` profiles are about 10% cheaper but may route outside the US.
- Phase 8 measures whether Haiku's quality on the eval set is acceptable for production, or whether Opus is required. That is a measured decision, not an assumption.
- Opus 5.5 always uses adaptive thinking (it cannot be disabled), with depth controlled by effort (default `medium`). Haiku 5.5 thinking is on by default. Neither accepts forced `tool_choice` on current models, so use `auto` with instructions. Verify how Strands' `BedrockModel` passes these via Converse `additionalModelRequestFields` in Phase 3.

## Update 2026-11-26: temporary dev fallback
Claude invocation is denied for this account even after the Marketplace agreements were accepted (docs/troubleshooting/bedrock-claude-access-denied.md). Until that's resolved, dev generation defaults to **Amazon Nova 2 Lite** (`us.amazon.nova-2-lite-v1:0`), and it's added to the Runtime role's allow-list. Haiku 5.5 / Opus 5.5 remain the intended models; switching back is `AGENT_MODEL_ID` plus removing Nova from the allow-list. Any Nova-based results are labelled as such and are not used for the Phase 8 model comparison.
