"""One typed tool registry, version ``tools/1``.

Every tool is defined once here with its argument model, the roles allowed to
call it and whether it changes state. The MCP gateway, the in-process agent
adapter and the command line all call ``ToolRegistry.call``, so argument
validation, role checks and scope checks are the same on every path.

Who is calling comes from ``ToolContext`` (built from the session), never
from tool arguments. No tool takes a scope, a principal or a role as an argument.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import approvals
from .clock import Clock
from .domain import Hit, Principal
from .errors import AccessDenied, InvalidRequest, NotFound
from .store import Store

ROLES = ("retrieval_agent", "requester", "reviewer", "operator", "executor")
MAX_K = 10


@dataclass
class ToolContext:
    store: Store
    clock: Clock
    principal: Principal
    role: str
    search: Callable[[str, list[str], int], list[Hit]]
    run_id: str | None = None
    approval_ttl_seconds: int = 900


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SearchArgs(_Args):
    query: str = Field(
        min_length=1, max_length=500, description="Words that describe the equipment and the fault."
    )
    k: int = Field(default=8, ge=1, le=MAX_K, description="How many chunks to return (1 to 10).")


class GetDocumentArgs(_Args):
    doc_id: str = Field(min_length=1, max_length=40)
    version: int = Field(ge=1)


class RunArgs(_Args):
    run_id: str = Field(min_length=1, max_length=40)


class DecisionArgs(_Args):
    run_id: str = Field(min_length=1, max_length=40)
    action: Literal["approve", "reject"]
    proposal_digest: str = Field(min_length=64, max_length=64)


class ExecuteArgs(_Args):
    approval_id: str = Field(min_length=1, max_length=40)


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    args: type[BaseModel]
    roles: frozenset[str]
    read_only: bool
    handler: Callable[[ToolContext, Any], dict[str, Any]]


def _search(ctx: ToolContext, args: SearchArgs) -> dict[str, Any]:
    hits = ctx.search(args.query, list(ctx.principal.scopes), args.k)
    return {"hits": [h.model_dump(mode="json") for h in hits]}


def _get_document(ctx: ToolContext, args: GetDocumentArgs) -> dict[str, Any]:
    # Same answer for "not yours" and "not there", so the tool does not reveal what exists.
    try:
        doc = ctx.store.get_document(args.doc_id, args.version)
    except NotFound:
        raise AccessDenied(code="DOCUMENT_NOT_AVAILABLE") from None
    if doc.kind != "policy" or doc.scope not in ctx.principal.scopes:
        raise AccessDenied(code="DOCUMENT_NOT_AVAILABLE")
    return {"document": doc.model_dump(mode="json")}


def _preview(ctx: ToolContext, args: RunArgs) -> dict[str, Any]:
    found = ctx.store.proposal_for_run(args.run_id)
    if found is None:
        raise InvalidRequest(code="PROPOSAL_NOT_FOUND")
    proposal, _packet = found
    return {
        "proposal": proposal.model_dump(mode="json"),
        "proposal_digest": proposal.digest(),
        "diff": approvals.preview_diff(proposal, ctx.store).model_dump(mode="json"),
    }


def _decide(ctx: ToolContext, args: DecisionArgs) -> dict[str, Any]:
    approval = approvals.record_decision(
        ctx.store,
        ctx.clock,
        run_id=args.run_id,
        reviewer=ctx.principal,
        action=args.action,
        proposal_digest=args.proposal_digest,
        ttl_seconds=ctx.approval_ttl_seconds,
    )
    return {"approval": approval.model_dump(mode="json")}


def _execute(ctx: ToolContext, args: ExecuteArgs) -> dict[str, Any]:
    effect = approvals.execute(ctx.store, ctx.clock, args.approval_id)
    return {"effect": effect.model_dump(mode="json")}


class ToolRegistry:
    def __init__(self, tools: list[Tool]) -> None:
        self._tools = {t.name: t for t in tools}

    def get(self, name: str) -> Tool:
        if name not in self._tools:
            raise InvalidRequest(code="UNKNOWN_TOOL")
        return self._tools[name]

    def for_role(self, role: str, *, read_only: bool | None = None) -> list[Tool]:
        return [
            t
            for t in self._tools.values()
            if role in t.roles and (read_only is None or t.read_only == read_only)
        ]

    def call(self, name: str, ctx: ToolContext, raw_args: dict[str, Any]) -> dict[str, Any]:
        tool = self.get(name)
        if ctx.role not in tool.roles:
            raise AccessDenied(code="TOOL_NOT_ALLOWED_FOR_ROLE")
        try:
            args = tool.args.model_validate(raw_args)
        except ValidationError as exc:
            raise InvalidRequest(code="INVALID_TOOL_ARGUMENTS") from exc
        return tool.handler(ctx, args)


REGISTRY = ToolRegistry(
    [
        Tool(
            "search_documents",
            "Search policy text the caller is allowed to read. Read-only.",
            SearchArgs,
            frozenset({"retrieval_agent", "operator"}),
            True,
            _search,
        ),
        Tool(
            "get_document",
            "Fetch one policy version the caller is allowed to read. Read-only.",
            GetDocumentArgs,
            frozenset({"retrieval_agent", "operator", "reviewer"}),
            True,
            _get_document,
        ),
        Tool(
            "preview_proposal",
            "Show a run's proposal, its digest and the change it would make.",
            RunArgs,
            frozenset({"reviewer", "operator"}),
            True,
            _preview,
        ),
        Tool(
            "record_decision",
            "Record the calling reviewer's decision on a proposal.",
            DecisionArgs,
            frozenset({"reviewer"}),
            False,
            _decide,
        ),
        Tool(
            "execute_approval",
            "Apply an approved proposal. Only the executor may call this.",
            ExecuteArgs,
            frozenset({"executor"}),
            False,
            _execute,
        ),
    ]
)


class AgentToolAdapter:
    """In-process adapter. An agent role gets only its read-only tools."""

    def __init__(self, ctx: ToolContext, registry: ToolRegistry = REGISTRY) -> None:
        self.ctx = ctx
        self.registry = registry

    def names(self) -> list[str]:
        return sorted(t.name for t in self.registry.for_role(self.ctx.role, read_only=True))

    def call(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name not in self.names():
            raise AccessDenied(code="TOOL_NOT_ALLOWED_FOR_ROLE")
        return self.registry.call(name, self.ctx, args)


class CliToolAdapter:
    """Command-line adapter for people. The executor role cannot be assumed from here."""

    CLI_ROLES = ("requester", "reviewer", "operator")

    def __init__(self, ctx: ToolContext, registry: ToolRegistry = REGISTRY) -> None:
        if ctx.role not in self.CLI_ROLES:
            raise AccessDenied(code="ROLE_NOT_AVAILABLE_ON_CLI")
        self.ctx = ctx
        self.registry = registry

    def names(self) -> list[str]:
        return sorted(t.name for t in self.registry.for_role(self.ctx.role))

    def call(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        return self.registry.call(name, self.ctx, args)
