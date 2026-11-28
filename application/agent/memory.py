"""AgentCore Memory wiring (Phase 6, ADR-0017).

- actor_id = trusted user_id (from the app server, never from the model): every long-term namespace resolves to
  /users/<that user>/..., which is what isolates one user's memories from another's.
- session_id = the AgentCore Runtime session id (one per conversation): short-term memory = this conversation's turns.
- Long-term retrieval: the user's preferences + this session's summary, injected as <user_context> hints.
- filter_restored_tool_context=True: old tool results (mileage, costs…) are NOT replayed from memory, so the agent
  must call the tools again and DynamoDB stays authoritative.
"""

from __future__ import annotations

import os
import re

PREFERENCES_NS = "/users/{actorId}/preferences"
SUMMARIES_NS = "/users/{actorId}/summaries/{sessionId}"
MIN_SESSION_ID_LEN = 33  # AgentCore runtime session ids are >= 33 chars; "local"/test ids disable memory


def memory_enabled(session_id: str | None) -> bool:
    return bool(os.getenv("MEMORY_ID")) and bool(session_id) and len(session_id) >= MIN_SESSION_ID_LEN


def build_memory_config(user_id: str, session_id: str):
    from bedrock_agentcore.memory.integrations.strands.config import AgentCoreMemoryConfig, RetrievalConfig

    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{2,62}", user_id):
        raise ValueError("invalid actor id")  # same pattern as the runtime payload validation
    return AgentCoreMemoryConfig(
        memory_id=os.environ["MEMORY_ID"],
        session_id=session_id,
        actor_id=user_id,
        retrieval_config={
            PREFERENCES_NS: RetrievalConfig(top_k=5, relevance_score=0.3),
            SUMMARIES_NS: RetrievalConfig(top_k=2, relevance_score=0.3),
        },
        filter_restored_tool_context=True,
    )


def build_session_manager(user_id: str, session_id: str | None):
    """AgentCoreMemorySessionManager for (user, session), or None when memory is disabled."""
    if not memory_enabled(session_id):
        return None
    from bedrock_agentcore.memory.integrations.strands.session_manager import AgentCoreMemorySessionManager

    return AgentCoreMemorySessionManager(build_memory_config(user_id, session_id), region_name=os.getenv("AWS_REGION", "us-east-1"))
