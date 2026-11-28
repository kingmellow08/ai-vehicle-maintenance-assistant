"""Agent-side tools (ADR-0003). The vehicle is read from agent *state* (set from the trusted request),
never from model-generated arguments: `search_manual` has no vehicle parameter the model could fill in."""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Callable

from strands import ToolContext, tool

from application.rag.corpus import Vehicle
from application.rag.retrieval import Hit, guard

log = logging.getLogger(__name__)

KB_MAX_DISTANCE = float(os.getenv("KB_MAX_DISTANCE", "0.34"))  # on (1 - KB score); ADR-0014 addendum
Retriever = Callable[[str, Vehicle, int], list[Hit]]


def kb_retriever(question: str, vehicle: Vehicle, top_k: int) -> list[Hit]:
    """Bedrock KB Retrieve with the trusted metadata filter."""
    import boto3
    from botocore.config import Config

    from application.rag.kb import kb_filter, to_hit

    client = boto3.client(
        "bedrock-agent-runtime",
        region_name=os.getenv("AWS_REGION", "us-east-1"),
        config=Config(connect_timeout=5, read_timeout=30, retries={"mode": "adaptive", "max_attempts": 3}),
    )
    resp = client.retrieve(
        knowledgeBaseId=os.environ["KNOWLEDGE_BASE_ID"],
        retrievalQuery={"text": question},
        retrievalConfiguration={"vectorSearchConfiguration": {"numberOfResults": top_k, "filter": kb_filter(vehicle)}},
    )
    return [to_hit(r) for r in resp["retrievalResults"]]


def search_manual_impl(query: str, vehicle: Vehicle, retriever: Retriever, top_k: int = 5) -> dict:
    """Pure function behind the tool (unit-testable without Strands or AWS)."""
    hits = retriever(query, vehicle, top_k)
    res = guard(hits, vehicle, KB_MAX_DISTANCE)
    log.info("search_manual vehicle=%s hits=%d kept=%d", vehicle.vehicle_id, len(hits), len(res.kept))
    if not res.found:
        return {
            "found": False,
            "vehicle": vehicle.display_name,
            "message": "No relevant documentation found for this vehicle. Do not answer from general knowledge.",
        }
    return {
        "found": True,
        "vehicle": vehicle.display_name,
        "excerpts": [
            {"id": i, "citation": h.citation, "source_url": h.metadata.get("source_url", ""), "text": h.metadata["text"]}
            for i, h in enumerate(res.kept, start=1)
        ],
    }


def make_search_manual(retriever: Retriever = kb_retriever):
    @tool(context=True)
    def search_manual(query: str, tool_context: ToolContext) -> str:
        """Search the manufacturer documentation (owner's manual, warranty & maintenance guide) of the user's
        currently selected vehicle. Returns numbered excerpts with citations, or found=false.

        Args:
            query: A focused search question, e.g. "engine oil capacity with filter" or "tire pressure warning light".
        """
        raw = tool_context.agent.state.get("vehicle")
        if not raw:  # should be impossible: set by the factory from the trusted request
            return json.dumps({"found": False, "message": "No vehicle selected."})
        return json.dumps(search_manual_impl(query, Vehicle(**raw), retriever))

    return search_manual
