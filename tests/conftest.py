"""Shared fixtures. Every test gets its own SQLite file, clock and local HTTP server."""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Iterator
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from hoa_ops_agent import telemetry
from hoa_ops_agent.api.app import create_app
from hoa_ops_agent.clock import ManualClock
from hoa_ops_agent.config import Settings
from hoa_ops_agent.domain import Principal, RepairRequest, Strict
from hoa_ops_agent.harness import HarnessConfig
from hoa_ops_agent.localserver import free_port, serve_in_thread
from hoa_ops_agent.models.scripted import ScriptedModel
from hoa_ops_agent.service import AgentService

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "fixtures" / "corpus.jsonl"
IDENTITIES = ROOT / "fixtures" / "identities.json"

ANA = Principal(principal_id="owner-ana", scopes=["common-areas"], roles=["requester"])
BO = Principal(principal_id="owner-bo", scopes=["amenities"], roles=["requester"])
CY = Principal(
    principal_id="manager-cy",
    scopes=["common-areas", "amenities", "office"],
    roles=["requester", "approver"],
)
DEE = Principal(
    principal_id="board-dee",
    scopes=["common-areas", "amenities", "reserve-projects", "finance", "grants", "office"],
    roles=["approver", "operator", "board"],
)
FAY = Principal(
    principal_id="treasurer-fay", scopes=["finance", "grants"], roles=["requester", "treasurer"]
)
GUS = Principal(
    principal_id="clerk-gus", scopes=["finance", "grants", "office"], roles=["requester"]
)

GATE = "The vehicle entry gate operator hums and the gate stays closed."


@dataclass
class Env:
    service: AgentService
    clock: ManualClock
    model: Any
    base_url: str
    settings: Settings
    new_service: Callable[..., AgentService]

    def submit(self, summary: str = GATE, who: Principal = ANA, site: str = "North Terrace") -> str:
        return self.service.submit(RepairRequest(summary=summary, site=site), who)

    def run_to_review(
        self, summary: str = GATE, who: Principal = ANA
    ) -> tuple[str, dict[str, Any]]:
        run_id = self.submit(summary, who)
        self.service.drain()
        view = self.service.view(run_id, DEE)
        assert view["status"] == "awaiting_review", view["outcome"]
        return run_id, view

    def desk(self, request: Strict, who: Principal = GUS) -> tuple[str, dict[str, Any]]:
        """Submit a desk request (budget question, grant section, email) and run it."""
        run_id = self.service.submit(request, who)
        self.service.drain()
        return run_id, self.service.view(run_id, DEE)

    def events(self, run_id: str) -> list[str]:
        return [e.event for e in self.service.store.list_audit(run_id)]


@pytest.fixture(autouse=True)
def _tracing() -> None:
    telemetry.init_tracing("test", None)


@pytest.fixture
def make_env(tmp_path: Path) -> Iterator[Callable[..., Env]]:
    stack = ExitStack()

    def factory(
        model: Any | None = None,
        harness: HarnessConfig | None = None,
        fault_hook: Callable[[str], None] | None = None,
        embedded_worker: bool = False,
    ) -> Env:
        port = free_port()
        settings = dataclasses.replace(
            Settings(),
            database_url=f"sqlite:///{tmp_path}/test-{port}.db",
            gateway_url=f"http://127.0.0.1:{port}/gateway/mcp",
            trace_dir=tmp_path / "traces",
        )
        clock = ManualClock()
        model = model or ScriptedModel()

        def new_service(**overrides: Any) -> AgentService:
            kwargs: dict[str, Any] = {"clock": clock, "model": model, "harness": harness}
            kwargs.update(overrides)
            service = AgentService(settings, **kwargs)
            stack.callback(service.close)
            return service

        service = new_service(fault_hook=fault_hook)
        service.seed_corpus(CORPUS)
        app = create_app(service, identities_path=IDENTITIES, embedded_worker=embedded_worker)
        base_url = stack.enter_context(serve_in_thread(app, port))
        return Env(
            service=service,
            clock=clock,
            model=model,
            base_url=base_url,
            settings=settings,
            new_service=new_service,
        )

    yield factory
    stack.close()


@pytest.fixture
def env(make_env: Callable[..., Env]) -> Env:
    return make_env()
