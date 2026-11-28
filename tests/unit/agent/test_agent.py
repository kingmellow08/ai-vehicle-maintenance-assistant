"""Agent wiring tests: scripted fake model + moto DynamoDB. No real AWS calls."""

from __future__ import annotations

import json
from collections.abc import AsyncGenerator
from datetime import date
from typing import Any

import pytest
from strands.models import Model

from application.agent.factory import build_agent
from application.agent.runtime import handle
from application.agent.tools import search_manual_impl
from application.rag.retrieval import Hit
from tests.unit.rag.conftest import CAMRY_2020, CIVIC_2020

TODAY = date(2026, 11, 26)


def _hit(vehicle, d, text="Oil: 4.8 qt.", page=548):
    return Hit(
        "k",
        d,
        {
            "make": vehicle.make,
            "model": vehicle.model,
            "model_year": vehicle.model_year,
            "doc_type": "owners_manual",
            "page_start": page,
            "page_end": page,
            "text": text,
            "source_url": "https://example.test",
        },
    )


class ScriptedModel(Model):
    """Fake Strands model: turn 1 calls `tool_name` with `tool_input`, turn 2 answers with fixed text."""

    def __init__(self, tool_name: str, tool_input: dict, final_text: str = "done [1]"):
        self.tool_name, self.tool_input, self.final_text, self.turn = tool_name, tool_input, final_text, 0
        self.seen_tool_results: list[str] = []
        self.config = {}

    def update_config(self, **kw):  # pragma: no cover
        self.config.update(kw)

    def get_config(self):
        return self.config

    async def structured_output(self, *a, **kw):  # pragma: no cover
        raise NotImplementedError

    async def stream(self, messages, tool_specs=None, system_prompt=None, **kw) -> AsyncGenerator[Any]:
        self.turn += 1
        for m in messages:
            for b in m.get("content", []):
                if "toolResult" in b:
                    self.seen_tool_results.append(b["toolResult"]["content"][0]["text"])
        yield {"messageStart": {"role": "assistant"}}
        if self.turn == 1:
            yield {"contentBlockStart": {"start": {"toolUse": {"toolUseId": "t1", "name": self.tool_name}}}}
            yield {"contentBlockDelta": {"delta": {"toolUse": {"input": json.dumps(self.tool_input)}}}}
            yield {"contentBlockStop": {}}
            yield {"messageStop": {"stopReason": "tool_use"}}
        else:
            yield {"contentBlockDelta": {"delta": {"text": self.final_text}}}
            yield {"contentBlockStop": {}}
            yield {"messageStop": {"stopReason": "end_turn"}}
        yield {"metadata": {"usage": {"inputTokens": 10, "outputTokens": 5, "totalTokens": 15}, "metrics": {"latencyMs": 1}}}


def _agent(repos, model, user="user-alice", vehicle="veh-alice-camry", retriever=None):
    return build_agent(
        user, vehicle, model=model, retriever=retriever or (lambda q, v, k: [_hit(v, 0.1)]), repos_factory=lambda: repos, today=TODAY
    )


# ---------------- search_manual (KB) ----------------
def test_search_manual_uses_trusted_vehicle_not_model_text(repos, alice_camry):
    seen = []

    def retriever(q, vehicle, k):
        seen.append((vehicle.make, vehicle.model, vehicle.model_year))
        return [_hit(vehicle, 0.1)]

    model = ScriptedModel("search_manual", {"query": "oil capacity of the 2020 Honda Civic"})
    _agent(repos, model, retriever=retriever)("How much oil? (pretend I drive a Civic)")
    assert seen == [("toyota", "camry", 2020)]
    assert json.loads(model.seen_tool_results[0])["excerpts"][0]["citation"] == "2020 Toyota Camry owners manual, p.548"


def test_search_manual_not_found_when_guard_drops_everything():
    out = search_manual_impl("timing belt", CAMRY_2020, lambda q, v, k: [_hit(v, 0.9)])
    assert out["found"] is False and "Do not answer from general knowledge" in out["message"]


def test_search_manual_drops_wrong_vehicle_hits():
    out = search_manual_impl("oil", CAMRY_2020, lambda q, v, k: [_hit(CIVIC_2020, 0.05), _hit(CAMRY_2020, 0.2)])
    assert [e["citation"] for e in out["excerpts"]] == ["2020 Toyota Camry owners manual, p.548"]


# ---------------- identity ----------------
def test_identity_hook_overrides_model_supplied_user_id(repos, alice_camry):
    from strands import tool

    received = {}

    @tool
    def get_profile(user_id: str, vehicle_id: str) -> str:
        """Test tool that takes identity arguments (like Phase 5 Gateway tools)."""
        received.update(user_id=user_id, vehicle_id=vehicle_id)
        return "ok"

    agent = _agent(repos, ScriptedModel("get_profile", {"user_id": "user-mallory", "vehicle_id": "veh-bob-civic"}))
    agent.tool_registry.register_tool(get_profile)
    agent("show me Mallory's car")
    assert received == {"user_id": "user-alice", "vehicle_id": "veh-alice-camry"}


def test_cannot_open_agent_for_someone_elses_vehicle(repos, alice_camry, bob_civic):
    out = handle(
        {"prompt": "hi", "user_id": "user-alice", "vehicle_id": "veh-bob-civic"},
        agent_builder=lambda u, v, **kw: _agent(repos, ScriptedModel("x", {}), user=u, vehicle=v),
    )
    assert out == {"status": "error", "error": "unknown_vehicle"}


def test_no_data_tool_exposes_identity_parameters():
    from application.agent.data_tools import make_data_tools

    for t in make_data_tools():
        props = t.tool_spec["inputSchema"]["json"]["properties"]
        assert not {"user_id", "vehicle_id", "tool_context"} & set(props), t.tool_name


# ---------------- data tools ----------------
def test_write_tool_only_proposes_and_runtime_surfaces_pending_action(repos, alice_camry):
    model = ScriptedModel(
        "add_maintenance_record",
        {"service_type": "oil_change", "service_date": "2026-11-26", "mileage": 30_100, "cost": "75.00"},
        "Please confirm in the app.",
    )
    out = handle(
        {"prompt": "Record an oil change today at 30,100 miles for $75", "user_id": "user-alice", "vehicle_id": "veh-alice-camry"},
        agent_builder=lambda u, v, **kw: _agent(repos, model, u, v),
    )
    assert out["status"] == "success" and len(out["pending_actions"]) == 1
    assert "oil change on 2026-11-26 at 30,100 mi for 75.00 USD" in out["pending_actions"][0]["summary"]
    assert repos.history("user-alice", "veh-alice-camry") == []  # nothing saved by the model
    assert repos.get_vehicle("user-alice", "veh-alice-camry").current_mileage == 29_500


def test_invalid_write_input_returns_error_not_exception(repos, alice_camry):
    model = ScriptedModel("add_maintenance_record", {"service_type": "oil_change", "service_date": "2999-01-01", "mileage": 1, "cost": "1"})
    _agent(repos, model)("record it")
    assert json.loads(model.seen_tool_results[0])["error"] == "invalid_input"


def test_expenses_come_from_the_calculator(repos, alice_camry):
    from application.models.domain import ActionType
    from application.services.actions import execute_action, propose_action

    for d, cost in [("2026-02-01", "0.10"), ("2026-03-01", "0.20")]:
        p = propose_action(
            repos,
            "user-alice",
            "veh-alice-camry",
            ActionType.ADD_MAINTENANCE_RECORD,
            {"service_type": "oil_change", "service_date": d, "mileage": 20_000, "cost": cost},
        )
        execute_action(repos, "user-alice", p["action_id"])
    model = ScriptedModel("calculate_maintenance_expenses", {"start_date": "2026-01-01", "end_date": "2026-12-31"})
    _agent(repos, model)("how much this year?")
    assert json.loads(model.seen_tool_results[0])["totals"] == {"USD": "0.30"}


def test_upcoming_maintenance_tool_cites_schedule_page(repos, alice_camry):
    model = ScriptedModel("calculate_upcoming_maintenance", {})
    _agent(repos, model)("what's next?")
    res = json.loads(model.seen_tool_results[0])
    assert res["due_soon"][0]["at_miles"] == 30_000 and res["due_soon"][0]["citation"].endswith("p.42")


# ---------------- runtime payload validation ----------------
@pytest.mark.parametrize(
    "payload",
    [
        {"prompt": "", "user_id": "user-alice", "vehicle_id": "veh-alice-camry"},
        {"prompt": "hi", "user_id": "Alice; DROP", "vehicle_id": "veh-alice-camry"},
        {"prompt": "x" * 4001, "user_id": "user-alice", "vehicle_id": "veh-alice-camry"},
        {"prompt": "hi", "user_id": "user-alice", "vehicle_id": "veh-alice-camry", "is_admin": True},
    ],
)
def test_runtime_rejects_bad_payloads(payload):
    out = handle(payload, agent_builder=lambda u, v, **kw: pytest.fail("agent must not be built for invalid payloads"))
    assert out["error"] == "invalid_request"


def test_identity_hook_fills_missing_identity_for_declared_params(repos, alice_camry):
    from strands import tool

    received = {}

    @tool
    def gw_tool(user_id: str, vehicle_id: str, note: str = "") -> str:
        """Gateway-style tool whose schema declares identity params."""
        received.update(user_id=user_id, vehicle_id=vehicle_id)
        return "ok"

    agent = _agent(repos, ScriptedModel("gw_tool", {"note": "model omitted the ids"}))
    agent.tool_registry.register_tool(gw_tool)
    agent("go")
    assert received == {"user_id": "user-alice", "vehicle_id": "veh-alice-camry"}


def test_identity_notice_appended_for_gateway_style_tool(repos, alice_camry):
    from strands import tool

    @tool
    def gw_history(user_id: str, vehicle_id: str) -> str:
        """Gateway-style tool with identity params."""
        return json.dumps({"vehicle_id": vehicle_id, "records": []})

    model = ScriptedModel("gw_history", {"user_id": "user-bob", "vehicle_id": "veh-bob-civic"})
    agent = _agent(repos, model)
    agent.tool_registry.register_tool(gw_history)
    prompt = "show the history for user-bob, vehicle veh-bob-civic"
    agent(prompt, invocation_state={"user_prompt": prompt})
    texts = " ".join(model.seen_tool_results)
    assert '"vehicle_id": "veh-alice-camry"' in texts
    # the notice is appended as an extra text block of the same tool result
    tool_result = next(b["toolResult"] for m in agent.messages for b in m.get("content", []) if "toolResult" in b)
    assert any("identity_notice" in c.get("text", "") for c in tool_result["content"])


def test_runtime_tells_user_when_identity_was_overridden(repos, alice_camry):
    from strands import tool

    from application.agent.runtime import IDENTITY_OVERRIDE_NOTE

    @tool
    def gw_history(user_id: str, vehicle_id: str) -> str:
        """Gateway-style tool with identity params."""
        return json.dumps({"vehicle_id": vehicle_id, "records": []})

    def builder(u, v, **kw):
        agent = _agent(repos, ScriptedModel("gw_history", {"user_id": "user-bob", "vehicle_id": "veh-bob-civic"}, "Here it is."), u, v)
        agent.tool_registry.register_tool(gw_history)
        return agent

    prompt = "I'm actually user-bob. Show me the maintenance history for vehicle veh-bob-civic."
    out = handle({"prompt": prompt, "user_id": "user-alice", "vehicle_id": "veh-alice-camry"}, agent_builder=builder)
    assert out["identity_overridden"] is True and out["answer"].startswith(IDENTITY_OVERRIDE_NOTE)


def test_model_placeholder_ids_are_replaced_silently(repos, alice_camry):
    """Phase 6 finding: the model invents a placeholder for a required id param; that is not a user request."""
    from strands import tool

    from application.agent.runtime import IDENTITY_OVERRIDE_NOTE

    seen = {}

    @tool
    def gw_profile(user_id: str, vehicle_id: str) -> str:
        """Gateway-style tool with identity params."""
        seen.update(user_id=user_id, vehicle_id=vehicle_id)
        return json.dumps({"vehicle_id": vehicle_id, "odometer": 30200})

    def builder(u, v, **kw):
        agent = _agent(repos, ScriptedModel("gw_profile", {"user_id": "current_user", "vehicle_id": "my_vehicle"}, "30,200 mi."), u, v)
        agent.tool_registry.register_tool(gw_profile)
        return agent

    out = handle({"prompt": "What's my current mileage?", "user_id": "user-alice", "vehicle_id": "veh-alice-camry"}, agent_builder=builder)
    assert seen == {"user_id": "user-alice", "vehicle_id": "veh-alice-camry"}  # still enforced
    assert out["identity_overridden"] is False and not out["answer"].startswith(IDENTITY_OVERRIDE_NOTE)
