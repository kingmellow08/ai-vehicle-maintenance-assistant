"""Phase 6 memory wiring: isolation by actor id, disabled modes, trusted identity re-asserted after restore."""

from __future__ import annotations

import pytest
from strands.session.session_manager import SessionManager

from application.agent import memory
from tests.unit.agent.test_agent import ScriptedModel, _agent

SESSION = "avma-session-0b0f7c3e-6a7d-4d3e-9b1e-1234567890ab"


def test_memory_disabled_without_memory_id_or_real_session(monkeypatch):
    monkeypatch.delenv("MEMORY_ID", raising=False)
    assert memory.build_session_manager("user-alice", SESSION) is None
    monkeypatch.setenv("MEMORY_ID", "mem-123")
    assert memory.build_session_manager("user-alice", "local") is None  # short/local ids never hit AgentCore Memory


def test_config_scopes_everything_to_the_trusted_actor(monkeypatch):
    monkeypatch.setenv("MEMORY_ID", "mem-123")
    cfg = memory.build_memory_config("user-alice", SESSION)
    assert cfg.actor_id == "user-alice" and cfg.session_id == SESSION and cfg.filter_restored_tool_context is True
    assert set(cfg.retrieval_config) == {"/users/{actorId}/preferences", "/users/{actorId}/summaries/{sessionId}"}
    resolved = {ns.format(actorId=cfg.actor_id, sessionId=cfg.session_id) for ns in cfg.retrieval_config}
    assert all(r.startswith("/users/user-alice/") for r in resolved)


@pytest.mark.parametrize("bad", ["", "User Alice", "user-alice/../user-bob", "../../x"])
def test_actor_id_must_be_a_safe_id(monkeypatch, bad):
    monkeypatch.setenv("MEMORY_ID", "mem-123")
    with pytest.raises(ValueError):
        memory.build_memory_config(bad, SESSION)


class RestoringSessionManager(SessionManager):
    """Simulates a session restored from an earlier turn where the user had another vehicle selected."""

    def initialize(self, agent, **kwargs):
        agent.state.set("vehicle_id", "veh-old-selection")
        agent.state.set("user_id", "user-mallory")
        agent.state.set("identity_overridden", True)

    def append_message(self, message, agent, **kwargs):
        pass

    def redact_latest_message(self, redact_message, agent, **kwargs):
        pass

    def sync_agent(self, agent, **kwargs):
        pass


def test_trusted_identity_reasserted_after_session_restore(repos, alice_camry):
    from application.agent.factory import build_agent

    agent = build_agent(
        "user-alice",
        "veh-alice-camry",
        model=ScriptedModel("x", {}),
        retriever=lambda q, v, k: [],
        repos_factory=lambda: repos,
        session_manager=RestoringSessionManager(),
    )
    assert agent.state.get("user_id") == "user-alice"
    assert agent.state.get("vehicle_id") == "veh-alice-camry"
    assert agent.state.get("identity_overridden") is None  # last turn's flag does not leak into this turn


def test_prompt_says_memories_are_not_facts(repos, alice_camry):
    agent = _agent(repos, ScriptedModel("x", {}))
    assert "NOT facts about the vehicle" in agent.system_prompt
