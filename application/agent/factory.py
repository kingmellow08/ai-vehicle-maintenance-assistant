"""Builds a per-request agent bound to a trusted (user, vehicle)."""

from __future__ import annotations

import os
from dataclasses import asdict
from datetime import date

from strands import Agent
from strands.models.bedrock import BedrockModel

from application.agent.data_tools import ReposFactory, make_data_tools
from application.agent.identity import TrustedIdentityHook
from application.agent.memory import build_session_manager
from application.agent.prompts import AGENT_SYSTEM_PROMPT
from application.agent.tools import Retriever, kb_retriever, make_search_manual
from application.agent.vehicles import corpus_vehicle, get_vehicle
from application.services.repositories import Repositories


def _data_tools(repos_factory: ReposFactory, today: date) -> list:
    """AGENT_TOOLS=local (dev): in-process tools. AGENT_TOOLS=gateway (hosted): MCP tools via AgentCore Gateway."""
    if os.getenv("AGENT_TOOLS", "local") == "gateway":
        return [gateway_tools()]
    return make_data_tools(repos_factory, today=lambda: today)


DEFAULT_MODEL = "us.amazon.nova-2-lite-v1:0"  # temporary fallback; intended: us.anthropic.claude-haiku-5-5 (ADR-0008)


def build_model(model_id: str | None = None) -> BedrockModel:
    from botocore.config import Config

    return BedrockModel(
        model_id=model_id or os.getenv("AGENT_MODEL_ID", DEFAULT_MODEL),
        region_name=os.getenv("AWS_REGION", "us-east-1"),
        max_tokens=int(os.getenv("AGENT_MAX_TOKENS", "2048")),
        boto_client_config=Config(connect_timeout=5, read_timeout=120, retries={"mode": "adaptive", "max_attempts": 3}),
    )


def gateway_tools():
    """MCP client for the AgentCore Gateway (hosted mode). Tools are discovered via MCP tools/list."""
    from strands.tools.mcp import MCPClient

    from application.agent.sigv4 import SigV4HTTPXAuth

    url = os.environ["GATEWAY_URL"]
    return MCPClient(url=url, auth_provider=SigV4HTTPXAuth(region=os.getenv("AWS_REGION", "us-east-1")), startup_timeout=30)


def build_agent(
    user_id: str,
    vehicle_id: str,
    *,
    model=None,
    retriever: Retriever = kb_retriever,
    repos_factory: ReposFactory = Repositories,
    today: date | None = None,
    session_id: str | None = None,
    session_manager=None,
) -> Agent:
    today = today or date.today()
    vehicle = get_vehicle(user_id, vehicle_id, repos_factory())  # ownership check (raises VehicleNotFound)
    trusted_state = {"user_id": user_id, "vehicle_id": vehicle_id, "vehicle": asdict(corpus_vehicle(vehicle))}
    agent = Agent(
        model=model or build_model(),
        system_prompt=AGENT_SYSTEM_PROMPT.format(vehicle=vehicle.display_name, today=today.isoformat()),
        tools=[make_search_manual(retriever), *_data_tools(repos_factory, today)],
        hooks=[TrustedIdentityHook()],
        # agent state must be JSON-serialisable; `vehicle` is the KB-filter view (make/model/year)
        state=dict(trusted_state),
        session_manager=session_manager if session_manager is not None else build_session_manager(user_id, session_id),
        callback_handler=None,
    )
    # A session manager restores agent state from earlier turns during Agent(). Re-assert the trusted identity for
    # THIS request (e.g. the user switched vehicles mid-conversation) and clear last turn's override flag.
    for key, value in trusted_state.items():
        agent.state.set(key, value)
    if agent.state.get("identity_overridden") is not None:
        agent.state.delete("identity_overridden")
    return agent
