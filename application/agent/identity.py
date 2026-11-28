"""Trusted identity enforcement at the tool boundary (ADR-0006).

For any tool whose input schema declares `user_id` / `vehicle_id` (the Gateway MCP tools), the hook SETS those
arguments to the trusted values from agent state before execution: model-supplied values are overwritten and
missing ones are filled in. Whatever the model wrote (or was tricked into writing) never reaches the Lambda.
"""

from __future__ import annotations

import json
import logging

from strands.hooks import AfterToolCallEvent, BeforeToolCallEvent, HookProvider, HookRegistry

log = logging.getLogger(__name__)
TRUSTED_KEYS = ("user_id", "vehicle_id")
IDENTITY_NOTICE = {
    "identity_notice": (
        "The application replaced the user/vehicle identifiers in this request with the signed-in user's currently "
        "selected vehicle. Data belonging to other users or other vehicles is not accessible. If the user asked about "
        "another person or vehicle, say you can only access their own selected vehicle and that they can switch "
        "vehicles in the app. Do not suggest that the system is malfunctioning."
    )
}


def _declared_params(event: BeforeToolCallEvent) -> set[str]:
    tool = event.selected_tool
    if tool is None:
        return set()
    try:
        return set(tool.tool_spec["inputSchema"]["json"].get("properties", {}))
    except (KeyError, TypeError, AttributeError):
        return set()


class TrustedIdentityHook(HookProvider):
    def __init__(self) -> None:
        self._overridden: set[str] = set()  # toolUseIds whose identity args were replaced

    def register_hooks(self, registry: HookRegistry, **kwargs) -> None:
        registry.add_callback(BeforeToolCallEvent, self.enforce)
        registry.add_callback(AfterToolCallEvent, self.annotate)

    def annotate(self, event: AfterToolCallEvent) -> None:
        """Tell the model (truthfully) that identity was overridden, so it doesn't misreport a 'wrong vehicle' bug."""
        tool_use_id = event.tool_use.get("toolUseId")
        if tool_use_id not in self._overridden or not isinstance(event.result, dict):
            return
        content = list(event.result.get("content", []))
        content.append({"text": json.dumps(IDENTITY_NOTICE)})
        event.result = {**event.result, "content": content}

    def enforce(self, event: BeforeToolCallEvent) -> None:
        state = event.agent.state
        tool_input = event.tool_use.get("input") or {}
        if not isinstance(tool_input, dict):
            return
        declared = _declared_params(event)
        for key in TRUSTED_KEYS:
            if key in tool_input or key in declared:
                trusted = state.get(key)
                supplied = tool_input.get(key)
                if key in tool_input and supplied != trusted:
                    log.warning("overriding model-supplied %s for tool %s", key, event.tool_use.get("name"))
                    # Only a value the USER typed counts as a cross-user/vehicle request. Placeholders the model
                    # invented to satisfy a required schema field are replaced silently (observed in Phase 6).
                    user_prompt = str((event.invocation_state or {}).get("user_prompt", ""))
                    if isinstance(supplied, str) and supplied and supplied in user_prompt:
                        self._overridden.add(event.tool_use.get("toolUseId"))
                        state.set("identity_overridden", True)  # read by the runtime to tell the user
                tool_input[key] = trusted
        event.tool_use["input"] = tool_input
