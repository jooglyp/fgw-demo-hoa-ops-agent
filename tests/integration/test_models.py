"""Provider swap: the same run works on a second provider behind the same interface."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from hoa_ops_agent.errors import TransientFailure
from hoa_ops_agent.models.llamacpp import tool_choice_schema
from hoa_ops_agent.models.openai_compat import OpenAICompatModel
from hoa_ops_agent.models.scripted import ScriptedModel
from tests.conftest import DEE


def _fake_server(fail_first: int = 0) -> tuple[httpx.Client, list[dict[str, Any]]]:
    """An OpenAI-style endpoint that answers by delegating to the scripted double."""
    brain = ScriptedModel()
    seen: list[dict[str, Any]] = []
    state = {"failures": fail_first}

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body)
        if state["failures"] > 0:
            state["failures"] -= 1
            return httpx.Response(503, json={"error": "busy"})
        messages = []
        for m in body["messages"][1:]:
            if m["role"] == "tool":
                messages.append({"role": "tool", "content": m["content"]})
            elif m.get("tool_calls"):
                messages.append({"role": "assistant", "content": "", "tool_calls": []})
            else:
                messages.append({"role": m["role"], "content": m["content"]})
        role = (
            "retrieval"
            if ("tools" in body or any(m["role"] == "tool" for m in messages))
            else "proposal"
        )
        tools = [{"name": t["function"]["name"]} for t in body.get("tools", [])] or None
        turn = brain.chat(
            role=role, system=body["messages"][0]["content"], messages=messages, tools=tools
        )
        message: dict[str, Any] = {"role": "assistant", "content": turn.text or None}
        if turn.tool_calls:
            message["tool_calls"] = [
                {
                    "id": c.call_id,
                    "type": "function",
                    "function": {"name": c.name, "arguments": json.dumps(c.arguments)},
                }
                for c in turn.tool_calls
            ]
        return httpx.Response(
            200,
            json={
                "choices": [{"message": message}],
                "usage": {
                    "prompt_tokens": turn.input_tokens,
                    "completion_tokens": turn.output_tokens,
                },
            },
        )

    return httpx.Client(transport=httpx.MockTransport(handler)), seen


def test_run_completes_on_the_openai_compatible_provider(make_env: Any) -> None:
    client, seen = _fake_server()
    env = make_env(model=OpenAICompatModel("http://model.invalid/v1", "fake-model", client=client))
    run_id, view = env.run_to_review()
    assert view["harness"]["model_adapter"] == "openai-compatible/fake-model"
    assert view["proposal"]["proposer"] == "model:openai-compatible/fake-model"
    assert (
        view["proposal"]["changes"]["work_order_queue"]
        == "work-orders/common-areas/entry-gate/open"
    )
    tool_requests = [b for b in seen if "tools" in b]
    assert tool_requests and {t["function"]["name"] for t in tool_requests[0]["tools"]} == {
        "search_documents",
        "get_document",
    }
    assert "response_format" in seen[-1], "the writer call asks for JSON that matches the contract"
    assert env.service.view(run_id, DEE)["outcome"]["usage"]["model_calls"] == 3


def test_provider_errors_are_transient_and_carry_no_response_text() -> None:
    client, _seen = _fake_server(fail_first=1)
    model = OpenAICompatModel("http://model.invalid/v1", "fake-model", client=client)
    with pytest.raises(TransientFailure) as err:
        model.chat(role="proposal", system="s", messages=[{"role": "user", "content": "{}"}])
    assert err.value.code == "MODEL_HTTP_503"
    assert "busy" not in str(err.value)


def test_api_key_is_sent_only_as_a_header(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["auth"] = request.headers.get("authorization")
        captured["body"] = request.content.decode()
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}], "usage": {}})

    monkeypatch.setenv("HOA_OPS_AGENT_MODEL_API_KEY", "placeholder-value")
    model = OpenAICompatModel(
        "http://model.invalid/v1", "m", client=httpx.Client(transport=httpx.MockTransport(handler))
    )
    model.chat(role="proposal", system="s", messages=[{"role": "user", "content": "hello"}])
    assert captured["auth"] == "Bearer placeholder-value"
    assert "placeholder-value" not in captured["body"]


def test_local_model_tool_schema_offers_each_tool_or_finish() -> None:
    schema = tool_choice_schema(
        [
            {
                "name": "search_documents",
                "description": "d",
                "input_schema": {"type": "object", "properties": {"query": {"type": "string"}}},
            }
        ]
    )
    names = [option["properties"]["tool"]["const"] for option in schema["anyOf"]]
    assert names == ["search_documents", "finish"]


def test_the_retrieval_model_sees_a_digest_of_search_results_not_the_full_text() -> None:
    import json

    from hoa_ops_agent.models.strands_bridge import DIGEST_WORDS, digest_tool_result

    long_text = " ".join(f"word{i}" for i in range(200))
    body = json.dumps(
        {
            "hits": [
                {"chunk_id": "POL-0001@v1#w60o15-0", "title": "Example policy", "text": long_text}
            ]
        }
    )
    digest = digest_tool_result(body)
    assert "POL-0001@v1#w60o15-0" in digest and "Example policy" in digest
    assert f"word{DIGEST_WORDS - 1}" in digest and f"word{DIGEST_WORDS}" not in digest
    assert digest_tool_result("not json") == "not json"


def test_string_length_limits_are_removed_from_the_grammar_schema_only() -> None:
    from hoa_ops_agent.domain import ProposalDraft
    from hoa_ops_agent.models.llamacpp import grammar_schema

    schema = ProposalDraft.model_json_schema()
    assert "maxLength" in str(schema), "the contract itself keeps its limits"
    stripped = grammar_schema(schema)
    assert "maxLength" not in str(stripped) and "minLength" not in str(stripped)
    assert stripped["required"] == schema["required"]
