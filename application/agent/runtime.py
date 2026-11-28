"""AgentCore Runtime entrypoint (HTTP protocol: POST /invocations, GET /ping on :8080, ARM64).

Payload (from the trusted application server, SigV4-authenticated):
  {"prompt": "...", "user_id": "user-alice", "vehicle_id": "toyota-camry-2020"}
"""

from __future__ import annotations

import json
import logging
import os
import time

from bedrock_agentcore.runtime import BedrockAgentCoreApp
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from application.agent import metrics
from application.agent.citations import sources_footer
from application.agent.factory import build_agent
from application.agent.grounding import (
    recall_overclaims,
    stalled,
    strip_thinking,
    tool_result_texts,
    unbacked_manual_claims,
    unsupported_numbers,
)
from application.agent.vehicles import VehicleNotFound

IDENTITY_OVERRIDE_NOTE = (
    "Note: I can only access your own account and the vehicle selected in the app; the request for another user or vehicle was ignored."
)
logging.basicConfig(level=logging.INFO)
log = logging.getLogger("avma.agent")
app = BedrockAgentCoreApp()

ID_PATTERN = r"^[a-z0-9][a-z0-9-]{2,62}$"


class InvokeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")  # unknown fields (e.g. "is_admin") are rejected, not ignored

    prompt: str = Field(min_length=1, max_length=4000)
    user_id: str = Field(pattern=ID_PATTERN)
    vehicle_id: str = Field(pattern=ID_PATTERN)


def _tool_calls(agent) -> list[str]:
    calls = []
    for msg in agent.messages:
        for block in msg.get("content", []):
            if "toolUse" in block:
                calls.append(block["toolUse"]["name"])
    return calls


def _pending_actions(agent) -> list[dict]:
    """Write proposals made during this turn. The app shows these with a Confirm button (ADR-0005)."""
    out = []
    for msg in agent.messages:
        for block in msg.get("content", []):
            res = block.get("toolResult")
            if not res:
                continue
            for c in res.get("content", []):
                try:
                    data = json.loads(c.get("text", ""))
                except (TypeError, ValueError):
                    continue
                if isinstance(data, dict) and data.get("status") == "PENDING_CONFIRMATION":
                    out.append({k: data[k] for k in ("action_id", "summary", "expires_in_seconds")})
    return out


def handle(payload: dict, session_id: str | None = None, agent_builder=build_agent) -> dict:
    try:
        req = InvokeRequest.model_validate(payload)
    except ValidationError as e:
        return {"status": "error", "error": "invalid_request", "details": e.errors(include_url=False, include_input=False)}
    try:
        agent = agent_builder(req.user_id, req.vehicle_id, session_id=session_id)
    except VehicleNotFound:
        return {"status": "error", "error": "unknown_vehicle"}
    t0 = time.time()
    try:
        return _run(agent, req, session_id, t0)
    finally:
        _close_memory(agent)


def _close_memory(agent) -> None:
    """Flush any buffered AgentCore Memory events before the request ends (batch_size=1 makes this a no-op)."""
    sm = getattr(agent, "_session_manager", None)
    if sm is not None and hasattr(sm, "close"):
        try:
            sm.close()
        except Exception:  # memory must never break an answer
            log.exception("memory close failed")


def checks_enabled() -> bool:
    """Deterministic answer checks (number grounding + recall framing). 'off' exists only for evaluation config B."""
    return os.getenv("AGENT_DETERMINISTIC_CHECKS", "on").lower() != "off"


def _run(agent, req: InvokeRequest, session_id: str | None, t0: float) -> dict:
    # user_prompt travels in invocation_state (not agent state, which is persisted to memory) for the identity hook
    result = agent(req.prompt, invocation_state={"user_prompt": req.prompt})
    stalled_turn = False
    if stalled(str(result)) and checks_enabled():  # promised a lookup but stopped: make it actually do it, once
        log.warning("stalled answer: requesting continuation")
        stalled_turn = True
        result = agent(
            "[automatic continuation] You said you would search or check again but stopped. Do it now: call the tool, "
            "then give the user the complete answer. Do not mention this message.",
            invocation_state={"user_prompt": req.prompt},
        )
    # Deterministic grounding check: numbers with units must come from tool results or the user's message.
    flagged = unsupported_numbers(str(result), [req.prompt, *tool_result_texts(agent.messages)])
    enforce = checks_enabled()
    grounding = {"checked": True, "enforced": enforce, "unsupported_numbers": flagged, "rewritten": False, "continued": stalled_turn}
    if flagged and enforce:
        log.warning("grounding: unsupported numbers %s, requesting one rewrite", flagged)
        result = agent(
            "[automatic grounding check] Your previous answer contained these values that do not appear in any tool "
            f"result: {', '.join(flagged)}. Rewrite the complete answer for the user without those values or any "
            "other figures not present in tool results. Do not mention this check.",
            invocation_state={"user_prompt": req.prompt},
        )
        grounding["rewritten"] = True
        grounding["unsupported_after_rewrite"] = unsupported_numbers(str(result), [req.prompt, *tool_result_texts(agent.messages)])
    # Recall framing check: model-level campaigns must not be presented as confirmed for this vehicle.
    if any("get_vehicle_recalls" in name for name in _tool_calls(agent)):
        overclaims = recall_overclaims(str(result))
        grounding["recall_overclaims"] = overclaims
        if overclaims and enforce:
            log.warning("recall framing: overclaim detected, requesting one rewrite")
            result = agent(
                "[automatic recall-framing check] Your answer presented NHTSA campaigns as confirmed for the user's "
                f"specific vehicle (e.g. '{overclaims[0]}'). Rewrite the complete answer: say NHTSA lists these campaigns "
                "for the model and year, that they may or may not apply to this car, and that the user must check the "
                "VIN at https://www.nhtsa.gov/recalls. Do not mention this check.",
                invocation_state={"user_prompt": req.prompt},
            )
            grounding["recall_overclaims_after_rewrite"] = recall_overclaims(str(result))
    # Citation check: manual claims/markers with no search_manual evidence this turn = fabricated source.
    unbacked = unbacked_manual_claims(str(result), tool_result_texts(agent.messages))
    grounding["unbacked_manual_claims"] = unbacked
    if unbacked and enforce:
        log.warning("citation check: manual cited without search, requesting one rewrite")
        result = agent(
            "[automatic citation check] Your answer cites the manual, but no tool returned a manual excerpt or citation. "
            "Either call search_manual and base the cited statements only on what it returns, or remove the citations "
            "and any manual claims. Keep the rest of your answer to the user's question. Do not mention this check.",
            invocation_state={"user_prompt": req.prompt},
        )
        grounding["unbacked_after_rewrite"] = unbacked_manual_claims(str(result), tool_result_texts(agent.messages))
    usage = getattr(result.metrics, "accumulated_usage", {}) or {}  # agent-cumulative, includes any rewrites
    answer = strip_thinking(str(result))  # never show model reasoning tags to the user
    answer += sources_footer(answer, agent.messages)  # deterministic: built from tool results only
    identity_overridden = bool(agent.state.get("identity_overridden"))
    if identity_overridden and IDENTITY_OVERRIDE_NOTE not in answer:
        answer = f"{IDENTITY_OVERRIDE_NOTE}\n\n{answer}"
    out = {
        "status": "success",
        "answer": answer,
        "identity_overridden": identity_overridden,
        "session_id": session_id,
        "tool_calls": _tool_calls(agent),
        "pending_actions": _pending_actions(agent),
        "grounding": grounding,
        "usage": {"inputTokens": usage.get("inputTokens"), "outputTokens": usage.get("outputTokens")},
        "latency_ms": int((time.time() - t0) * 1000),
    }
    # never log the prompt or answer text (may contain personal data); log shape only
    log.info("invocation ok session=%s tools=%s usage=%s latency_ms=%s", session_id, out["tool_calls"], out["usage"], out["latency_ms"])
    return out


@app.entrypoint
def invoke(payload: dict, context) -> dict:
    try:
        out = handle(payload, session_id=getattr(context, "session_id", None))
    except Exception:
        metrics.emit({"status": "error"})
        raise
    metrics.emit(out)  # counts/timings only (EMF -> CloudWatch metrics); never prompt or answer text
    return out


if __name__ == "__main__":
    app.run()
