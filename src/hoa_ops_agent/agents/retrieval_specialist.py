"""Retrieval specialist: a Strands agent whose only tools come from the MCP gateway.

The specialist decides what to search for. It cannot widen its own access:
the gateway resolves scopes from the session token, and the tool-turn cap is
enforced by the model bridge, not by asking the model to stop.
"""

from __future__ import annotations

import json
from typing import Any

from strands import Agent
from strands.tools.mcp import MCPClient
from strands.types.exceptions import EventLoopException, MCPClientInitializationError

from ..domain import Hit, RepairRequest
from ..errors import AgentError, TransientFailure
from ..harness import RunBudget, load_prompt
from ..models.base import ModelAdapter
from ..models.strands_bridge import StrandsModelBridge
from ..telemetry import current_traceparent


def _hits_from_messages(messages: list[Any]) -> list[Hit]:
    """Collect search hits from tool results, keeping the first position each chunk appeared at."""
    seen: dict[str, Hit] = {}
    for message in messages:
        for block in message["content"]:
            result = block.get("toolResult") if isinstance(block, dict) else None
            if not result or result.get("status") != "success":
                continue
            for content in result["content"]:
                try:
                    data = json.loads(content.get("text", ""))
                except (json.JSONDecodeError, TypeError):
                    continue
                for raw in data.get("hits", []) if isinstance(data, dict) else []:
                    hit = Hit.model_validate(raw)
                    seen.setdefault(hit.chunk_id, hit)
    return [
        hit.model_copy(update={"rank": rank}) for rank, hit in enumerate(seen.values(), start=1)
    ]


def run_retrieval(
    model: ModelAdapter,
    budget: RunBudget,
    *,
    gateway_url: str,
    session_token: str,
    request: RepairRequest,
    prompt: str = "retrieval_v1",
) -> tuple[list[Hit], int]:
    """Run the specialist once. Returns the hits it gathered and the number of tool calls."""
    headers = {"Authorization": f"Bearer {session_token}"}
    traceparent = current_traceparent()
    if traceparent:
        headers["traceparent"] = traceparent
    bridge = StrandsModelBridge(
        model, role="retrieval", max_tool_turns=budget.limits.max_tool_calls
    )
    client = MCPClient(url=gateway_url, headers=headers, startup_timeout=15)
    try:
        with client:
            agent = Agent(
                model=bridge,
                tools=client.list_tools_sync(),
                system_prompt=load_prompt(prompt),
                callback_handler=None,
            )
            agent(json.dumps({"summary": request.summary, "site": request.site}))
            hits = _hits_from_messages(agent.messages)
    except EventLoopException as exc:
        # Strands wraps errors raised inside its loop. Budget stops must keep their own type.
        cause = exc.__cause__ or getattr(exc, "original_exception", None)
        if isinstance(cause, AgentError):
            raise cause from None
        # The message carries the error class only. Error text can quote the prompt.
        raise TransientFailure(
            type(cause).__name__ if cause else "", code="RETRIEVAL_AGENT_ERROR"
        ) from exc
    except (MCPClientInitializationError, ConnectionError, TimeoutError, OSError) as exc:
        raise TransientFailure(code="GATEWAY_UNREACHABLE") from exc
    for _ in range(bridge.tool_turns):
        budget.tool_call()
    return hits, bridge.tool_turns
