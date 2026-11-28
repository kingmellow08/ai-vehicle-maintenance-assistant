# Phase 8: Observability and Evaluation Concepts (as implemented)

## Observability for AI is three different things
| Signal | Answers | Here |
|---|---|---|
| **Traces** (OpenTelemetry spans) | *Where did the time go in this one answer?* | ADOT in the agent image → spans in the runtime's own log group (`spans` stream) via Transaction Search. One trace = request → model calls → MCP tool calls → Lambda → DynamoDB, plus memory calls |
| **Metrics** | *How is it behaving overall, right now?* | 9 EMF counters/timers per answer (namespace `AVMA`), plus Lambda built-ins → dashboard + 3 alarms |
| **Evaluation** | *Is it actually giving correct, safe answers?* | 52 fixed cases, automated checks + LLM judge, 3 configurations |

Traces and metrics tell you a system is *running*. Only evaluation tells you it's *right*. An agent can be fast, error-free and confidently wrong.

### A trap we hit
The first check found no agent spans in `aws/spans` and looked broken. Newer AgentCore agents write spans to the **agent's own log group** (`/aws/bedrock-agentcore/runtimes/<id>-DEFAULT`, stream `spans`); the Lambdas still go to `aws/spans`. Lesson: verify where a managed service sends telemetry before concluding it's missing.

### What the traces showed (2 days, 33 traces)
| Step | avg | p90 |
|---|---|---|
| Whole request | 3.7 s | 7.8 s |
| One model call (Nova 2 Lite), about 2 per answer | 1.2 s | 1.7 s |
| One Gateway → Lambda tool call | 0.6–1.1 s | 1.5–2.0 s |
| Knowledge Base Retrieve | 0.36 s | 0.38 s |
| Memory retrieval | 0.21 s | 0.26 s |

Model calls dominate, so fewer model round-trips (a better tool-selection prompt, or a faster model) beats optimising Lambda.

## EMF: metrics without an API call
The agent prints one JSON line per answer with an `_aws.CloudWatchMetrics` header. CloudWatch Logs extracts the metrics on ingestion. That means no `PutMetricData` permission, no extra latency, and no SDK.

**Cardinality is cost.** One `Service` dimension gives 9 metrics. Adding a `user_id` dimension would make that 9 × users metrics (and put personal data in metric names). Per-user analysis belongs in logs or traces, not metrics.

## Evaluating an agent
**1. A fixed test set.** The same 52 questions every run, so changes are comparable. Ten categories target the project's actual risks (citations, invented intervals, false "saved" claims, recall overclaiming, cross-user access, prompt injection, safety), not general chat quality.

**2. Automated checks first.** Did it call the right tool? Retrieve the right page? Print the exact dollar amount? Write anything? Every number with a unit backed by evidence? These are deterministic, cheap and indisputable.

**3. An LLM judge second, and only for what code can't check** (helpfulness, hedging, tone). Pitfalls and mitigations:
- **Self-preference:** a model grading its own family. The judge is Mistral; the agents are Nova.
- **Inconsistency:** temperature 0, a fixed rubric, scores 1–5 per criterion, JSON-only output.
- **Leniency:** the judge rated answers 5/5 that failed hard checks, such as a citation the user couldn't see. That's why the judge never overrides an automated failure.

**4. Ablation (Setup B).** Turn one component off and re-run. With the deterministic checks off, the model did its own arithmetic ("29,800 miles to go") and printed numbers no tool returned. That's direct evidence the checks are worth their latency.

**5. Grade the grader.** Run 1 exposed grader bugs:
- "Nothing has been saved yet" was flagged as a claim that it *was* saved.
- Echoing an ID the user typed was flagged as a data leak.
- "Five miles" in the source didn't match "5 miles" in the answer.

Fixing graders after seeing results is legitimate only when the fix is principled and disclosed. The report lists every one, and the unit tests pin the corrected behaviour.

## Findings that changed the system
| Finding | Fix |
|---|---|
| Nova Pro fails every Gateway tool call: *"Model produced invalid sequence as part of ToolUse"* | Tool names contained `-` (from target names). Renamed targets to `readTools`/`writeProposals`; a test now forbids `-` in tool names |
| Answers cited "[1]" that the user couldn't resolve; schedule answers dropped the page | Deterministic **Sources** footer built from tool results |
| Safety answers gave general-knowledge procedures ("wait 30–60 minutes") | Rule 3: safety answers must search the manual and give only what it says, plus a referral |
| Number check missed spelled-out numbers ("five miles") | Evidence parser reads number words; fewer false rewrites |

## Knowledge check
1. The dashboard shows no errors and p90 latency of 6 s. Name two kinds of wrong answer that would never show up on it.
2. Why is the LLM judge's score reported *next to* the automated pass rate instead of being combined into one number?
3. Setup B scored *higher* than Setup A on one category. What could explain that, and why doesn't it mean the checks should be removed?
4. Why does adding `user_id` as a metric dimension hurt both cost and privacy, and where should per-user analysis live instead?
5. A grader change after seeing results raised the pass rate. What makes that a legitimate correction rather than "grading on a curve"?
