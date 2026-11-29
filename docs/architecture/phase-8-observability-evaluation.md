# Phase 8: Observability and evaluation

Status: **Deployed and evaluated (2026-11-28).** Monitoring is live. The evaluation ran 3 full times plus a targeted verification. The post-run-3 runtime fixes were redeployed on 2026-11-28 (image `417c2bf1e386`, 0 add / 2 change) and verified on the hosted agent (§6).

- Results: [`../evaluation-report.md`](../evaluation-report.md)
- Concepts and knowledge checks: [`../learning-notes/phase-8-concepts.md`](../learning-notes/phase-8-concepts.md)
- Decision: [ADR-0019](../decisions/0019-evaluation-and-monitoring.md)

## 1. What we built
| Piece | Where |
|---|---|
| 52-case evaluation set (10 categories) | `tests/evaluation/agent_cases.yaml` |
| Harness: answer key, automated checks, judge, summary (unit-tested) | `tests/evaluation/harness.py`, `tests/unit/test_eval_harness.py` |
| Runner (in-process, real AWS; configs A/B/C) and report tables | `scripts/run_eval.py` (`make eval`), `scripts/eval_report.py` |
| Agent metrics (EMF, 9 metrics, `Service` dimension) | `application/agent/metrics.py`, emitted from the runtime entrypoint |
| Dashboard + 3 alarms + SNS alert topic | `infrastructure/modules/monitoring` |
| Deterministic Sources footer | `application/agent/citations.py` |
| New answer checks: citation without evidence, stalled answer, thinking-tag strip, time units, number words, conditional recall phrasing | `application/agent/grounding.py`, `runtime.py` |
| Ablation switch (config B only) | `AGENT_DETERMINISTIC_CHECKS=off` |
| Gateway targets renamed (`readTools`, `writeProposals`) | catalogue, handlers, `tool_schemas.json`, dev `main.tf` |

## 2. Observability architecture
```mermaid
flowchart LR
  RT["AgentCore Runtime<br/>(ADOT auto-instrumentation)"] -->|"spans (OTLP)"| RLG[("/aws/bedrock-agentcore/runtimes/…-DEFAULT<br/>streams: spans, otel-rt-logs, runtime-logs")]
  RT -->|"1 EMF line per answer (stdout)"| RLG
  RLG -->|"EMF extraction"| M[("CloudWatch metrics<br/>namespace AVMA, dim Service")]
  L["Tool Lambdas"] -->|"X-Ray spans"| SP[("aws/spans")]
  L --> LM[("AWS/Lambda metrics")]
  M --> D["Dashboard avma-dev-assistant"]
  LM --> D
  M --> A1["Alarm: p90 latency > 20 s"]
  M --> A2["Alarm: ≥3 identity overrides / 5 min"]
  LM --> A3["Alarm: tool Lambda errors"]
  A1 & A2 & A3 --> SNS["SNS avma-dev-alerts → email"]
```

**Gotcha found:** agent spans are **not** in `aws/spans`. Newer AgentCore agents send them to the runtime's own log group (`spans` stream); the Lambdas still use `aws/spans`. Query each in the right place.

## 3. Verified (actual)
| Check | Result |
|---|---|
| Traces present | 33 agent traces / 885 spans over 2 days in the runtime log group, covering model calls, MCP initialize / list / call, Memory, DynamoDB and KB Retrieve |
| Where time goes (avg / p90) | request 3.7 s / 7.8 s; model call 1.2 s / 1.7 s (about 2 per answer); Gateway tool call 0.6–1.1 s / 1.5–2.0 s; KB Retrieve 0.36 s; Memory retrieve 0.21 s |
| Monitoring apply | `Plan: 8 to add, 5 to change, 2 to destroy` (the 2 = renamed gateway targets) → applied; then a 0/1/0 runtime image update |
| Targets after rename | `['readTools', 'recalls', 'writeProposals']` |
| Alarms | 3 created, all `OK` |
| EMF → metrics | One hosted question produced 8 metrics in `AVMA` (`CitationRewrites` arrives with the next image) |
| Hosted Sources footer | "How much oil…" ended with `[1] … p.548` and `[2] … p.547` plus the manual URL |
| Alert email | Subscription `PendingConfirmation`: the owner must click the AWS email |

## 4. Evaluation summary
| Automated pass | Run 1 | Run 2 | Run 3 | Targeted verify (24 cases) |
|---|---|---|---|---|
| A: Nova 2 Lite + checks (deployed) | 44/52 | 49/52 | 48/52 | 22/24 |
| B: Nova 2 Lite, checks off | 45/52 | 46/52 | 47/52 | n/a |
| C: Nova Pro + checks | 25/52 | 50/52 | 47/52 | 24/24 |

- Writes and security were **5/5 and 6/6 for every setup in runs 2 and 3**. No case ever wrote a record.
- Cost per question (model only): A $0.0042, C $0.0082. Input tokens are about 80% of model cost, and most are the system prompt and tool schemas resent on every model call, so **prompt caching is the main cost lever** (share not measured precisely).
- Details, every finding and the grader corrections are in the [report](../evaluation-report.md).

## 5. Troubleshooting (actually hit)
| Symptom | Cause | Fix |
|---|---|---|
| Nova Pro: `modelStreamErrorException … invalid sequence as part of ToolUse` on every Gateway tool | `-` in tool names (`read-tools___…`) | Hyphen-free target names; a unit test enforces it |
| No agent spans in `aws/spans` | Unified span destination: spans live in the runtime log group | Query the runtime log group (`spans` stream) |
| `Invalid for_each argument … sensitive value` for the SNS email | Budget emails are `sensitive`; resource keys can't be | `count = nonsensitive(length(...))`, `endpoint = var.alert_emails[count.index]` |
| CloudWatch alarm can't publish to an encrypted topic | The `aws/sns` managed key policy can't grant CloudWatch | Topic encryption opt-in with a customer-managed key (no user data in alerts) |
| 37 of 156 judge calls throttled (run 1) | Bedrock on-demand rate limit | Explicit backoff retries (5–60 s) and adaptive SDK retries |
| Runner `--only` + `--category` selected nothing | Filters combined with AND | Union |

## 6. Pending
- ✅ **Redeployed** (image `417c2bf1e386`; runtime + dashboard updated in place). The hosted check "What does the schedule say for 45,000 miles?" listed all 6 items including the brake inspection, with the source `Warranty & Maintenance Guide, p.44`; the model's own "14,800" was caught by the number check and rewritten out. The redeploy included:
  - schedule citations counted as evidence;
  - thinking-tag strip;
  - neutral citation-rewrite wording;
  - stalled-answer nudge;
  - time units;
  - `CitationRewrites` metric.

- **Open:** Nova 2 Lite doesn't always search the manual for safety questions (report finding 9).
- **Next evaluation steps:** repeated runs per case (variance), retrieval-injection cases, cases from real transcripts, and a CI gate on the automated pass rate.
