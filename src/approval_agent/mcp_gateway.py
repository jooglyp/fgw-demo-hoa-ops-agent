"""MCP gateway: the only way the retrieval specialist reaches documents.

It serves the read-only tools the ``retrieval_agent`` role is allowed to use,
over MCP streamable HTTP. The caller's identity and scopes are looked up from
the bearer token of the session that the supervisor opened for one run. The
model never supplies them, and a tool has no argument through which it could.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.transport_security import TransportSecuritySettings

from .clock import Clock
from .domain import Hit
from .errors import AccessDenied, AgentError
from .store import Store
from .telemetry import set_attrs, span
from .tools import REGISTRY, ToolContext, ToolRegistry

GATEWAY_ROLE = "retrieval_agent"
EXPOSED = ("search_documents", "get_document")


def _context(
    ctx: Context, store: Store, clock: Clock, search: Callable[[str, list[str], int], list[Hit]]
) -> tuple[ToolContext, str | None]:
    headers = ctx.headers or {}
    auth = headers.get("authorization", "")
    if not auth.lower().startswith("bearer "):
        raise AccessDenied(code="MISSING_SESSION")
    resolved = store.resolve_session(auth[7:].strip(), clock.now())
    if resolved is None:
        raise AccessDenied(code="INVALID_SESSION")
    principal, role, run_id = resolved
    if role != GATEWAY_ROLE:
        raise AccessDenied(code="ROLE_NOT_ALLOWED_ON_GATEWAY")
    tool_ctx = ToolContext(
        store=store, clock=clock, principal=principal, role=role, search=search, run_id=run_id
    )
    return tool_ctx, headers.get("traceparent")


def build_gateway(
    store: Store,
    clock: Clock,
    search: Callable[[str, list[str], int], list[Hit]],
    registry: ToolRegistry = REGISTRY,
    allowed_hosts: list[str] | None = None,
) -> tuple[MCPServer, Any]:
    """Return the MCP server and its ASGI app (streamable HTTP at ``/mcp``)."""
    allowed = sorted(t.name for t in registry.for_role(GATEWAY_ROLE, read_only=True))
    if allowed != sorted(EXPOSED):
        raise RuntimeError(f"gateway tools {sorted(EXPOSED)} do not match the registry {allowed}")
    server = MCPServer(
        "approval-agent-gateway", instructions="Read-only policy search for one run."
    )

    def call(name: str, ctx: Context, parsed: dict[str, Any]) -> dict[str, Any]:
        # Validate the arguments exactly as the caller sent them. The MCP layer drops
        # unknown arguments before the tool function runs; the registry must see them
        # so that it rejects them here as it does on every other adapter.
        raw = (ctx.request_context.params or {}).get("arguments")
        args = dict(raw) if isinstance(raw, dict) else parsed
        try:
            tool_ctx, traceparent = _context(ctx, store, clock, search)
        except AgentError as exc:
            with span(f"mcp.tool.{name}", **{"tool.name": name}) as current:
                set_attrs(current, **{"error.code": exc.code})
            raise
        with span(
            f"mcp.tool.{name}",
            traceparent=traceparent,
            **{"tool.name": name, "run.id": tool_ctx.run_id},
        ) as current:
            result = registry.call(name, tool_ctx, args)
            if "hits" in result:
                set_attrs(
                    current,
                    **{
                        "hits.count": len(result["hits"]),
                        "hits.chunk_ids": [h["chunk_id"] for h in result["hits"]],
                    },
                )
            return result

    search_tool = registry.get("search_documents")
    get_tool = registry.get("get_document")

    @server.tool(name=search_tool.name, description=search_tool.description)
    def search_documents(query: str, ctx: Context, k: int = 8) -> dict[str, Any]:
        return call("search_documents", ctx, {"query": query, "k": k})

    @server.tool(name=get_tool.name, description=get_tool.description)
    def get_document(doc_id: str, version: int, ctx: Context) -> dict[str, Any]:
        return call("get_document", ctx, {"doc_id": doc_id, "version": version})

    security = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=allowed_hosts or ["127.0.0.1:*", "localhost:*"],
        allowed_origins=["http://127.0.0.1:*", "http://localhost:*"],
    )
    app = server.streamable_http_app(
        stateless_http=True, json_response=True, transport_security=security
    )
    return server, app
