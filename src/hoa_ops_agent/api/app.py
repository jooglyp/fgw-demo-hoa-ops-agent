"""FastAPI application.

Local identity: the demo trusts the ``X-Demo-User`` header and looks the user
up in ``fixtures/identities.json``. That is acceptable only because the demo
binds to 127.0.0.1. The target design puts an authenticating entry point in
front and maps verified claims to the same ``Principal`` type.
"""

from __future__ import annotations

import json
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from fastapi import Depends, FastAPI, Header, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from ..domain import GrantSectionRequest, InboundEmail, Principal, RepairRequest, VarianceQuestion
from ..errors import AccessDenied, AgentError, ExecutionRefused, InvalidRequest, NotFound
from ..mcp_gateway import build_gateway
from ..service import AgentService
from ..telemetry import span
from ..worker import run_worker

STATIC = Path(__file__).parent / "static"


class DecisionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["approve", "reject"]
    proposal_digest: str = Field(min_length=64, max_length=64)


class EditBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    summary: str = Field(min_length=1, max_length=2000)


def load_identities(path: Path) -> dict[str, dict[str, Any]]:
    return {row["principal_id"]: row for row in json.loads(path.read_text(encoding="utf-8"))}


def create_app(
    service: AgentService,
    *,
    identities_path: Path,
    embedded_worker: bool = True,
    embedded_gateway: bool = True,
    gateway_allowed_hosts: list[str] | None = None,
) -> FastAPI:
    identities = load_identities(identities_path)
    gateway_server, gateway_app = (None, None)
    if embedded_gateway:
        gateway_server, gateway_app = build_gateway(
            service.store, service.clock, service.index.search, allowed_hosts=gateway_allowed_hosts
        )
    state: dict[str, Any] = {"worker": None, "stop": threading.Event()}

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        service.index.get()
        if embedded_worker:
            state["worker"] = threading.Thread(
                target=run_worker, args=(service, state["stop"]), daemon=True
            )
            state["worker"].start()
        try:
            if gateway_server is not None:
                async with gateway_server.session_manager.run():
                    yield
            else:
                yield
        finally:
            # Graceful shutdown: let the job in progress finish, then stop polling.
            state["stop"].set()
            if state["worker"] is not None:
                state["worker"].join(timeout=20)

    app = FastAPI(
        title="fgw-demo-hoa-ops-agent (synthetic data)", version="0.1.0", lifespan=lifespan
    )
    if gateway_app is not None:
        app.mount("/gateway", gateway_app)

    def principal(x_demo_user: str = Header(default="")) -> Principal:
        row = identities.get(x_demo_user)
        if row is None:
            raise AccessDenied(code="UNKNOWN_DEMO_USER")
        return Principal(principal_id=row["principal_id"], scopes=row["scopes"], roles=row["roles"])

    @app.exception_handler(AgentError)
    async def _agent_error(_request: Request, exc: AgentError) -> JSONResponse:
        status = 500
        if isinstance(exc, NotFound):
            status = 404
        elif isinstance(exc, AccessDenied):
            status = 403
        elif isinstance(exc, ExecutionRefused):
            status = 409
        elif isinstance(exc, InvalidRequest):
            status = 400
        return JSONResponse(status_code=status, content={"error": exc.code})

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "alive"}

    @app.get("/readyz")
    def readyz() -> JSONResponse:
        checks: dict[str, Any] = {}
        try:
            checks["store"] = service.store.ping()
            checks["index_chunks"] = len(service.index.get().chunks)
        except Exception:
            checks["store"] = False
        worker = state["worker"]
        checks["worker"] = "external" if not embedded_worker else bool(worker and worker.is_alive())
        ready = (
            bool(checks.get("store"))
            and checks.get("index_chunks", 0) > 0
            and checks["worker"] is not False
        )
        return JSONResponse(
            status_code=200 if ready else 503, content={"ready": ready, "checks": checks}
        )

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(STATIC / "review.html")

    @app.get("/api/identities")
    def list_identities() -> list[dict[str, Any]]:
        return list(identities.values())

    def _submit(body: Any, who: Principal) -> dict[str, str]:
        with span("api.submit"):
            run_id = service.submit(body, who)
        return {"run_id": run_id, "request_doc_id": service.store.get_run(run_id)["request_doc_id"]}

    @app.post("/api/requests", status_code=202)
    def submit(body: RepairRequest, who: Principal = Depends(principal)) -> dict[str, str]:
        """Contractor support: a repair request for a common-area asset."""
        return _submit(body, who)

    @app.post("/api/finance/variance", status_code=202)
    def submit_variance(
        body: VarianceQuestion, who: Principal = Depends(principal)
    ) -> dict[str, str]:
        """Financial analysis: one budget line in one period."""
        return _submit(body, who)

    @app.post("/api/grants/section", status_code=202)
    def submit_grant(
        body: GrantSectionRequest, who: Principal = Depends(principal)
    ) -> dict[str, str]:
        """Grant writing: a need statement for one project and one programme."""
        return _submit(body, who)

    @app.post("/api/email/triage", status_code=202)
    def submit_email(body: InboundEmail, who: Principal = Depends(principal)) -> dict[str, str]:
        """Email analysis: sort one inbound email."""
        return _submit(body, who)

    @app.get("/api/runs")
    def runs(who: Principal = Depends(principal)) -> list[dict[str, Any]]:
        return service.list_runs(who)

    @app.get("/api/runs/{run_id}")
    def run_detail(run_id: str, who: Principal = Depends(principal)) -> dict[str, Any]:
        return service.view(run_id, who)

    @app.post("/api/runs/{run_id}/decision", status_code=202)
    def decide(
        run_id: str, body: DecisionBody, who: Principal = Depends(principal)
    ) -> dict[str, str]:
        with span("api.decide"):
            approval_id = service.decide(run_id, who, body.action, body.proposal_digest)
        return {"approval_id": approval_id}

    @app.post("/api/runs/{run_id}/fresh-review", status_code=202)
    def fresh_review(run_id: str, who: Principal = Depends(principal)) -> dict[str, str]:
        """Start a new run on the current version of the same request."""
        old = service.store.get_run(run_id)
        requester = Principal.model_validate(old["principal"])
        if not service.can_view(old, who):
            raise AccessDenied(code="NOT_ALLOWED")
        return {"run_id": service.start_run(old["request_doc_id"], requester)}

    @app.post("/api/requests/{doc_id}/edit")
    def edit(doc_id: str, body: EditBody, who: Principal = Depends(principal)) -> dict[str, Any]:
        doc = service.store.get_document(doc_id)
        if doc.meta.get("requester") != who.principal_id and "operator" not in who.roles:
            raise AccessDenied(code="NOT_ALLOWED")
        updated = service.edit_request(doc_id, body.summary, who)
        return {"doc_id": updated.doc_id, "version": updated.version}

    @app.post("/api/policies/{doc_id}/supersede")
    def supersede(doc_id: str, who: Principal = Depends(principal)) -> dict[str, Any]:
        updated = service.supersede_policy(doc_id, who)
        return {"doc_id": updated.doc_id, "version": updated.version}

    @app.get("/api/audit")
    def audit(
        run_id: str | None = None, who: Principal = Depends(principal)
    ) -> list[dict[str, Any]]:
        return service.audit_for(run_id, who)

    return app
