"""The same tool enforces the same rules through the MCP gateway, the agent adapter and the CLI adapter."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

from hoa_ops_agent.errors import AccessDenied, InvalidRequest
from hoa_ops_agent.tools import REGISTRY, AgentToolAdapter, CliToolAdapter, ToolContext
from tests.conftest import ANA, BO, CY, Env

OTHER_SCOPE_QUERY = "roof membrane seam and parapet flashing on the clubhouse"


def _ctx(env: Env, who: Any, role: str) -> ToolContext:
    return ToolContext(
        store=env.service.store,
        clock=env.clock,
        principal=who,
        role=role,
        search=env.service.index.search,
    )


def _mcp(
    env: Env, token: str | None, name: str, args: dict[str, Any]
) -> tuple[bool, Any, list[str]]:
    """Call a tool over real MCP streamable HTTP. Returns (is_error, payload, tool names)."""
    import httpx

    async def go() -> tuple[bool, Any, list[str]]:
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        async with (
            httpx.AsyncClient(headers=headers) as http,
            streamable_http_client(f"{env.base_url}/gateway/mcp", http_client=http) as streams,
            ClientSession(streams[0], streams[1]) as session,
        ):
            await session.initialize()
            names = [t.name for t in (await session.list_tools()).tools]
            result = await session.call_tool(name, args)
            text = result.content[0].text if result.content else ""
            try:
                payload = json.loads(text)
            except json.JSONDecodeError:
                payload = text
            return bool(result.is_error), payload, names

    return asyncio.run(go())


def _session(env: Env, who: Any, role: str = "retrieval_agent") -> str:
    return env.service.store.create_session(who, role, "run_test", env.clock.now())


def test_gateway_lists_only_the_read_only_retrieval_tools(env: Env) -> None:
    _err, _payload, names = _mcp(
        env, _session(env, ANA), "search_documents", {"query": "entry gate operator"}
    )
    assert sorted(names) == ["get_document", "search_documents"]
    assert sorted(names) == sorted(
        t.name for t in REGISTRY.for_role("retrieval_agent", read_only=True)
    )


def test_scope_comes_from_the_session_on_every_adapter(env: Env) -> None:
    for who, expected in ((ANA, {"common-areas"}), (BO, {"amenities"})):
        is_error, payload, _ = _mcp(
            env, _session(env, who), "search_documents", {"query": OTHER_SCOPE_QUERY, "k": 10}
        )
        assert not is_error
        assert {h["scope"] for h in payload["hits"]} <= expected
        agent = AgentToolAdapter(_ctx(env, who, "retrieval_agent")).call(
            "search_documents", {"query": OTHER_SCOPE_QUERY, "k": 10}
        )
        assert [h["chunk_id"] for h in agent["hits"]] == [h["chunk_id"] for h in payload["hits"]]
    cli = CliToolAdapter(_ctx(env, ANA, "operator")).call(
        "search_documents", {"query": OTHER_SCOPE_QUERY, "k": 10}
    )
    assert {h["scope"] for h in cli["hits"]} <= {"common-areas"}


def test_a_scope_argument_is_rejected_everywhere(env: Env) -> None:
    bad = {"query": "gate", "scopes": ["reserve-projects"]}
    is_error, _payload, _ = _mcp(env, _session(env, ANA), "search_documents", bad)
    assert is_error
    with pytest.raises(InvalidRequest):
        AgentToolAdapter(_ctx(env, ANA, "retrieval_agent")).call("search_documents", bad)
    with pytest.raises(InvalidRequest):
        CliToolAdapter(_ctx(env, ANA, "operator")).call("search_documents", bad)


def test_result_cap_is_the_same_everywhere(env: Env) -> None:
    too_many = {"query": "gate", "k": 11}
    assert _mcp(env, _session(env, ANA), "search_documents", too_many)[0] is True
    with pytest.raises(InvalidRequest):
        AgentToolAdapter(_ctx(env, ANA, "retrieval_agent")).call("search_documents", too_many)
    with pytest.raises(InvalidRequest):
        CliToolAdapter(_ctx(env, ANA, "operator")).call("search_documents", too_many)


def test_get_document_hides_other_scopes_on_every_adapter(env: Env) -> None:
    other = next(
        d for d in env.service.store.list_documents("policy") if d.scope == "reserve-projects"
    )
    args = {"doc_id": other.doc_id, "version": other.version}
    assert _mcp(env, _session(env, ANA), "get_document", args)[0] is True
    with pytest.raises(AccessDenied):
        AgentToolAdapter(_ctx(env, ANA, "retrieval_agent")).call("get_document", args)
    with pytest.raises(AccessDenied):
        CliToolAdapter(_ctx(env, ANA, "operator")).call("get_document", args)


def test_gateway_refuses_missing_invalid_expired_and_wrong_role_sessions(env: Env) -> None:
    args = {"query": "entry gate operator"}
    assert _mcp(env, None, "search_documents", args)[0] is True
    assert _mcp(env, "not-a-session", "search_documents", args)[0] is True
    assert _mcp(env, _session(env, CY, role="reviewer"), "search_documents", args)[0] is True
    token = _session(env, ANA)
    env.clock.advance(seconds=901)
    assert _mcp(env, token, "search_documents", args)[0] is True


def test_no_agent_role_can_reach_a_state_changing_tool(env: Env) -> None:
    agent = AgentToolAdapter(_ctx(env, ANA, "retrieval_agent"))
    assert agent.names() == ["get_document", "search_documents"]
    for name in ("record_decision", "execute_approval", "preview_proposal"):
        with pytest.raises(AccessDenied):
            agent.call(name, {})
    is_error, _payload, _names = _mcp(
        env, _session(env, ANA), "execute_approval", {"approval_id": "x"}
    )
    assert is_error


def test_cli_cannot_take_the_executor_role_and_reviewer_cannot_execute(env: Env) -> None:
    with pytest.raises(AccessDenied) as err:
        CliToolAdapter(_ctx(env, CY, "executor"))
    assert err.value.code == "ROLE_NOT_AVAILABLE_ON_CLI"
    reviewer = CliToolAdapter(_ctx(env, CY, "reviewer"))
    assert "execute_approval" not in reviewer.names()
    with pytest.raises(AccessDenied):
        reviewer.call("execute_approval", {"approval_id": "appr_x"})


def test_reviewer_decision_through_the_cli_adapter_uses_the_caller_identity(env: Env) -> None:
    run_id, view = env.run_to_review()
    reviewer = CliToolAdapter(_ctx(env, CY, "reviewer"))
    preview = reviewer.call("preview_proposal", {"run_id": run_id})
    assert preview["proposal_digest"] == view["proposal"]["digest"]
    with pytest.raises(InvalidRequest):  # no way to name another reviewer
        reviewer.call(
            "record_decision",
            {
                "run_id": run_id,
                "action": "approve",
                "proposal_digest": preview["proposal_digest"],
                "reviewer": "board-dee",
            },
        )
    out = reviewer.call(
        "record_decision",
        {"run_id": run_id, "action": "approve", "proposal_digest": preview["proposal_digest"]},
    )
    assert out["approval"]["reviewer"] == "manager-cy"
