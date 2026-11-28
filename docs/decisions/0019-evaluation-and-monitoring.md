# 0019 — Evaluation method, monitoring scope, and the changes it drove

- Status: Accepted (2026-11-28)

## Context
By Phase 7 the assistant worked in demos. CLAUDE.md §8 requires a 40+ case evaluation in three configurations, automated assertions first and an LLM judge second, with limitations documented. Phase 8 also adds production-style monitoring.

## Decision
**Evaluation**
- 52 cases in 10 risk-based categories (`tests/evaluation/agent_cases.yaml`). The answer key is computed at run time from the same deterministic functions the tools use, because dev data changes.
- Cases run **in-process** through `runtime.handle` against the real KB, Gateway, Lambdas, DynamoDB and Memory. That's the same code as the hosted agent, with no redeploy per configuration. Nothing is ever confirmed, and every case asserts that no record was written.
- **Configurations:**
  - A: Nova 2 Lite with deterministic checks (the deployed setup).
  - B: Nova 2 Lite without the checks (ablation).
  - C: Nova Pro with the checks.

  Claude Haiku 5.5 and GPT-5.5 are not enabled for the account; the Llama 3.3/4 and Nova Premier versions listed are legacy or end-of-life.
- **Judge:** Mistral Pixtral Large (a different family from the agents), temperature 0, three 1–5 criteria, JSON output. It's reported separately and never overrides an automated failure.
- Grader corrections after run 1 are listed in the report and pinned by unit tests.

**Monitoring**
- **Metrics:** EMF from the runtime entrypoint (8 metrics, one `Service` dimension, counts and timings only).
- **Alarms:** tool Lambda errors (metric math sum), p90 latency over 20 s for 15 minutes, and 3 or more identity overrides in 5 minutes. They notify an SNS email topic.
- **SNS encryption:** opt-in with a customer-managed key. CloudWatch alarms can't publish to `aws/sns`-encrypted topics, and the messages contain no user data.

**Changes adopted from findings**
- Gateway target names without `-` (`readTools`, `writeProposals`). Nova Pro can't emit hyphenated tool names. A unit test enforces this.
- A deterministic **Sources** footer, because the model's "[1]" markers weren't resolvable by the user.
- Safety rule: search the manual and quote it, then refer to a technician. No general-knowledge procedures.
- The number check reads spelled-out numbers in evidence.

## Alternatives
- **Bedrock model evaluation jobs / AgentCore Evaluations:** managed, but less control over agent-specific assertions (no-write checks, identity override, recall framing). Possible later for scale.
- **Judge-only scoring:** cheaper to write, but run 1 showed the judge passing answers that failed hard requirements.
- **Per-user metric dimensions:** rejected for cost (cardinality) and privacy.

## Consequences
- The pass rate is comparable across runs only while the case file is unchanged. Case or grader changes are versioned in git and disclosed.
- 52 cases written by the builder share the builder's blind spots. Real-user transcripts (with consent) would be the next source of cases.
- Ongoing cost about $3.30/month at list price: 9 custom metrics × $0.30 + 6 alarm metrics × $0.10 (AWS Price List API, us-east-1). Evaluation runs cost about $1–1.50 each including the judge.
