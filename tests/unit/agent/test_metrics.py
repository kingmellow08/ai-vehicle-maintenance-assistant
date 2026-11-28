import json

from application.agent import metrics


def test_values_from_a_successful_answer():
    out = {
        "status": "success",
        "latency_ms": 4200,
        "usage": {"inputTokens": 7000, "outputTokens": 120},
        "grounding": {"rewritten": True, "recall_overclaims_after_rewrite": []},
        "identity_overridden": True,
        "answer": "secret text",
        "session_id": "s",
    }
    v = metrics.metric_values(out)
    assert v == {
        "Invocations": 1,
        "Errors": 0,
        "LatencyMs": 4200.0,
        "InputTokens": 7000.0,
        "OutputTokens": 120.0,
        "GroundingRewrites": 1,
        "RecallRewrites": 1,
        "IdentityOverrides": 1,
        "CitationRewrites": 0,
    }


def test_errors_counted_and_missing_fields_tolerated():
    v = metrics.metric_values({"status": "error"})
    assert v["Errors"] == 1 and v["LatencyMs"] == 0 and v["GroundingRewrites"] == 0


def test_emf_record_shape_and_no_personal_data(capsys):
    metrics.emit({"status": "success", "answer": "Alice's Camry has 30,200 miles", "latency_ms": 10})
    line = capsys.readouterr().out.strip()
    rec = json.loads(line)
    cw = rec["_aws"]["CloudWatchMetrics"][0]
    assert cw["Namespace"] == "AVMA" and cw["Dimensions"] == [["Service"]]
    assert {m["Name"] for m in cw["Metrics"]} == set(metrics.METRICS)
    assert "30,200" not in line and "Alice" not in line  # counts only


def test_emit_never_raises():
    metrics.emit(None)  # type: ignore[arg-type]
