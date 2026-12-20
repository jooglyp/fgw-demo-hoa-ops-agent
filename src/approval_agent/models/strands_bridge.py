"""Lets a Strands agent run on any ``ModelAdapter``.

Strands talks to models through its own ``Model`` class and a stream of
events. This bridge turns Strands messages into the plain messages our
adapters accept and turns the adapter's reply back into Strands events. It is
what makes the retrieval specialist runnable offline with an injected model.

Two harness rules live here, so they hold for every model:

* The model sees a short digest of each tool result (chunk id, title, opening
  words). The full hits stay in the agent's message history, where the
  harness reads them. A small model needs the digest only to decide whether
  to search again, and full results would fill a 4k context in three turns.
* A tool call identical to an earlier one ends the turn. Repeating a search
  returns the same hits and only spends tokens.
"""

from __future__ import annotations

import json
from collections.abc import AsyncGenerator, AsyncIterable
from typing import Any

from strands.models.model import Model
from strands.types.content import Messages
from strands.types.streaming import StreamEvent
from strands.types.tools import ToolSpec

from .base import ModelAdapter

DIGEST_WORDS = 24
DIGEST_MAX_CHARS = 2400


def digest_tool_result(body: str) -> str:
    """What the model is shown of a tool result. Search hits become one line each."""
    try:
        data = json.loads(body)
    except (json.JSONDecodeError, TypeError):
        return body[:DIGEST_MAX_CHARS]
    hits = data.get("hits") if isinstance(data, dict) else None
    if not isinstance(hits, list):
        return body[:DIGEST_MAX_CHARS]
    lines = [f"{len(hits)} results."]
    for position, hit in enumerate(hits, start=1):
        words = str(hit.get("text", "")).split()
        opening = " ".join(words[:DIGEST_WORDS]) + (" ..." if len(words) > DIGEST_WORDS else "")
        lines.append(f"{position}. {hit.get('chunk_id', '?')} | {hit.get('title', '')} | {opening}")
    return "\n".join(lines)[:DIGEST_MAX_CHARS]


def _plain_messages(messages: Messages) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for message in messages:
        texts: list[str] = []
        calls: list[dict[str, Any]] = []
        for block in message["content"]:
            if "text" in block:
                texts.append(block["text"])
            elif "toolUse" in block:
                use = block["toolUse"]
                calls.append(
                    {"call_id": use["toolUseId"], "name": use["name"], "arguments": use["input"]}
                )
            elif "toolResult" in block:
                result = block["toolResult"]
                body = "\n".join(
                    c.get("text", json.dumps(c.get("json"))) for c in result["content"]
                )
                out.append(
                    {
                        "role": "tool",
                        "tool_call_id": result["toolUseId"],
                        "content": digest_tool_result(body),
                    }
                )
        if calls:
            out.append({"role": "assistant", "content": "", "tool_calls": calls})
        elif texts:
            out.append({"role": message["role"], "content": "\n".join(texts)})
    return out


class StrandsModelBridge(Model):
    def __init__(self, adapter: ModelAdapter, role: str, max_tool_turns: int) -> None:
        self._adapter = adapter
        self._role = role
        self._max_tool_turns = max_tool_turns
        self.tool_turns = 0
        self.repeated_calls_stopped = 0
        self._calls_made: set[str] = set()

    def update_config(self, **model_config: Any) -> None:
        return None

    def get_config(self) -> Any:
        return {"model_id": self._adapter.model_id}

    async def structured_output(
        self, output_model: Any, prompt: Messages, system_prompt: str | None = None, **kwargs: Any
    ) -> AsyncGenerator[dict[str, Any], None]:
        raise NotImplementedError(
            "structured output goes through the proposal writer, not this bridge"
        )
        yield {}  # pragma: no cover

    async def stream(
        self,
        messages: Messages,
        tool_specs: list[ToolSpec] | None = None,
        system_prompt: str | None = None,
        **kwargs: Any,
    ) -> AsyncIterable[StreamEvent]:
        tools = None
        # Once the tool-turn cap is reached the model is no longer offered tools.
        if tool_specs and self.tool_turns < self._max_tool_turns:
            tools = [
                {
                    "name": t["name"],
                    "description": t["description"],
                    "input_schema": t["inputSchema"]["json"],
                }
                for t in tool_specs
            ]
        turn = self._adapter.chat(
            role=self._role,
            system=system_prompt or "",
            messages=_plain_messages(messages),
            tools=tools,
            max_tokens=256,
        )
        yield {"messageStart": {"role": "assistant"}}
        call = turn.tool_calls[0] if turn.tool_calls and tools else None  # one tool call per turn
        if call is not None:
            fingerprint = json.dumps([call.name, call.arguments], sort_keys=True)
            if fingerprint in self._calls_made:
                self.repeated_calls_stopped += 1
                call = None
            else:
                self._calls_made.add(fingerprint)
        if call is not None:
            self.tool_turns += 1
            yield {
                "contentBlockStart": {
                    "start": {"toolUse": {"name": call.name, "toolUseId": call.call_id}}
                }
            }
            yield {
                "contentBlockDelta": {"delta": {"toolUse": {"input": json.dumps(call.arguments)}}}
            }
            yield {"contentBlockStop": {}}
            yield {"messageStop": {"stopReason": "tool_use"}}
        else:
            yield {"contentBlockStart": {"start": {}}}
            yield {"contentBlockDelta": {"delta": {"text": turn.text or "DONE"}}}
            yield {"contentBlockStop": {}}
            yield {"messageStop": {"stopReason": "end_turn"}}
        yield {
            "metadata": {
                "usage": {
                    "inputTokens": turn.input_tokens,
                    "outputTokens": turn.output_tokens,
                    "totalTokens": turn.input_tokens + turn.output_tokens,
                },
                "metrics": {"latencyMs": 0},
            }
        }
