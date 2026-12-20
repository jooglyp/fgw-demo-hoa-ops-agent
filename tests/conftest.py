"""Shared fixtures. Every test gets its own SQLite file, clock and local HTTP server."""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Iterator
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from approval_agent import telemetry
from approval_agent.api.app import create_app
from approval_agent.clock import ManualClock
from approval_agent.config import Settings
from approval_agent.domain import Principal, RepairRequest
from approval_agent.harness import HarnessConfig
from approval_agent.localserver import free_port, serve_in_thread
from approval_agent.models.scripted import ScriptedModel
from approval_agent.service import AgentService

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "fixtures" / "corpus.jsonl"
IDENTITIES = ROOT / "fixtures" / "identities.json"

ANA = Principal(principal_id="tech-ana", scopes=["facilities"], roles=["requester"])
BO = Principal(principal_id="host-bo", scopes=["visitor-services"], roles=["requester"])
CY = Principal(
    principal_id="steward-cy",
    scopes=["facilities", "visitor-services"],
    roles=["requester", "approver"],
)
DEE = Principal(
    principal_id="ops-dee",
    scopes=["facilities", "visitor-services", "collections"],
    roles=["approver", "operator"],
)

DOME = "The dome rotation drive motor stalls halfway round and the azimuth track is grinding."


@dataclass
class Env:
    service: AgentService
    clock: ManualClock
    model: Any
    base_url: str
    settings: Settings
    new_service: Callable[..., AgentService]

    def submit(
        self, summary: str = DOME, who: Principal = ANA, site: str = "Kestrel Ridge site"
    ) -> str:
        return self.service.submit(RepairRequest(summary=summary, site=site), who)

    def run_to_review(
        self, summary: str = DOME, who: Principal = ANA
    ) -> tuple[str, dict[str, Any]]:
        run_id = self.submit(summary, who)
        self.service.drain()
        view = self.service.view(run_id, DEE)
        assert view["status"] == "awaiting_review", view["outcome"]
        return run_id, view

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
