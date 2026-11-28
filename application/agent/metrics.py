"""Application metrics via CloudWatch Embedded Metric Format (Phase 8).

One JSON line per invocation on stdout. CloudWatch Logs turns it into metrics in the AVMA namespace when the
runtime's log events are ingested, so no cloudwatch:PutMetricData call (and no extra latency) is needed.

Privacy: only counts and timings. Never the prompt, answer, user id, vehicle id or tool arguments.
Cost: one dimension set (Service) x 9 metric names = 9 custom metrics. Per-user dimensions would multiply the
metric count by the number of users, so they're deliberately not used.
"""

from __future__ import annotations

import json
import os
import sys
import time

NAMESPACE = os.getenv("METRICS_NAMESPACE", "AVMA")
SERVICE = os.getenv("OTEL_SERVICE_NAME", "avma-agent")

METRICS = {
    "Invocations": "Count",
    "Errors": "Count",
    "LatencyMs": "Milliseconds",
    "InputTokens": "Count",
    "OutputTokens": "Count",
    "GroundingRewrites": "Count",  # deterministic number check forced a rewrite
    "RecallRewrites": "Count",  # recall framing check forced a rewrite
    "IdentityOverrides": "Count",  # the user asked for another user's / vehicle's data
    "CitationRewrites": "Count",  # manual cited without searching it
}


def metric_values(out: dict) -> dict[str, float]:
    """Counts/timings derived from a runtime.handle() result. Pure, so it is unit-tested."""
    ok = out.get("status") == "success"
    g = out.get("grounding") or {}
    usage = out.get("usage") or {}
    return {
        "Invocations": 1,
        "Errors": 0 if ok else 1,
        "LatencyMs": float(out.get("latency_ms") or 0),
        "InputTokens": float(usage.get("inputTokens") or 0),
        "OutputTokens": float(usage.get("outputTokens") or 0),
        "GroundingRewrites": 1 if g.get("rewritten") else 0,
        "RecallRewrites": 1 if "recall_overclaims_after_rewrite" in g else 0,
        "IdentityOverrides": 1 if out.get("identity_overridden") else 0,
        "CitationRewrites": 1 if "unbacked_after_rewrite" in g else 0,
    }


def emf_record(values: dict[str, float], now_ms: int | None = None) -> dict:
    return {
        "_aws": {
            "Timestamp": now_ms if now_ms is not None else int(time.time() * 1000),
            "CloudWatchMetrics": [
                {"Namespace": NAMESPACE, "Dimensions": [["Service"]], "Metrics": [{"Name": k, "Unit": METRICS[k]} for k in values]}
            ],
        },
        "Service": SERVICE,
        **values,
    }


def emit(out: dict) -> None:
    """Never raises: metrics must not break an answer."""
    try:
        sys.stdout.write(json.dumps(emf_record(metric_values(out))) + "\n")
        sys.stdout.flush()
    except Exception:  # noqa: BLE001 - deliberately swallow
        pass
