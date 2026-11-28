"""AWS Lambda entry points (Phase 5). One function per privilege level (ADR-0005, iam module):

  read_tools       -> avma-dev-vehicle-read-tools        (DynamoDB Get/Query only)
  write_proposals  -> avma-dev-vehicle-write-proposals   (GetItem vehicles + PutItem pending-actions only)
  recalls          -> avma-dev-recall-tool               (no data access; HTTPS to NHTSA)
  action_executor  -> avma-dev-action-executor           (the only data writer; NOT a Gateway target)

Gateway contract (AWS docs): `event` is the tool's arguments object; the tool name is in
context.client_context.custom["bedrockAgentCoreToolName"] as "<target>___<tool>".
Each handler only serves the tools of its own target; anything else is rejected.
"""

from __future__ import annotations

import json
import logging
import os

from application.services.actions import ActionRejected, execute_action
from application.services.repositories import Repositories
from application.tools import functions as fn
from application.tools.catalog import BY_NAME, gateway_tool_name

log = logging.getLogger()
log.setLevel(os.getenv("LOG_LEVEL", "INFO"))
_repos: Repositories | None = None  # reused across warm invocations


def _r() -> Repositories:
    global _repos
    if _repos is None:
        _repos = Repositories()
    return _repos


def _tool_name(context) -> str:
    custom = getattr(getattr(context, "client_context", None), "custom", None) or {}
    return gateway_tool_name(str(custom.get("bedrockAgentCoreToolName", "")))


def _args(tool: str, event: dict) -> dict:
    """Keep only declared parameters (unknown keys are dropped, not passed through)."""
    allowed = {p.name for p in BY_NAME[tool].params}
    return {k: v for k, v in (event or {}).items() if k in allowed}


def _dispatch(event: dict, context, target: str) -> dict:
    name = _tool_name(context)
    tool = BY_NAME.get(name)
    if tool is None or tool.target != target:
        log.warning("rejected tool=%r on target=%s", name, target)
        return {"error": "unknown_tool", "message": f"'{name}' is not served by {target}"}
    a = _args(name, event)
    log.info(json.dumps({"tool": name, "target": target, "arg_keys": sorted(a)}))  # never log values (PII)
    if target == "read-tools":
        if name == "get_vehicle_profile":
            return fn.get_vehicle_profile(_r(), a["user_id"], a["vehicle_id"])
        if name == "get_maintenance_history":
            return fn.get_maintenance_history(_r(), **a)
        if name == "get_last_service":
            return fn.get_last_service(_r(), **a)
        if name == "calculate_maintenance_expenses":
            return fn.calculate_maintenance_expenses(_r(), **a)
        if name == "calculate_upcoming_maintenance":
            return fn.calculate_upcoming_maintenance(_r(), **a)
    if target == "write-proposals":
        return fn.propose(_r(), name, a.get("user_id"), a.get("vehicle_id"), a)
    if target == "recalls":
        return fn.get_vehicle_recalls(a["make"], a["model"], a["model_year"])
    return {"error": "unknown_tool"}


def read_tools(event, context):
    return _dispatch(event, context, "read-tools")


def write_proposals(event, context):
    return _dispatch(event, context, "write-proposals")


def recalls(event, context):
    return _dispatch(event, context, "recalls")


def action_executor(event, context):
    """Invoked by the application server after the user clicks Confirm (never via Gateway / the model).
    event: {"user_id": "...", "action_id": "act-..."}"""
    user_id, action_id = (event or {}).get("user_id"), (event or {}).get("action_id")
    if not isinstance(user_id, str) or not isinstance(action_id, str) or not action_id.startswith("act-"):
        return {"status": "REJECTED", "message": "invalid request"}
    try:
        result = execute_action(_r(), user_id, action_id)
    except ActionRejected as e:
        log.info(json.dumps({"executor": "rejected", "reason": str(e)}))
        return {"status": "REJECTED", "message": str(e)}
    log.info(json.dumps({"executor": result["status"]}))
    return result
