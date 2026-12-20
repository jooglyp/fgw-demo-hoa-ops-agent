"""Job loop. Runs inside the API process (embedded) or as its own process (external)."""

from __future__ import annotations

import logging
import os
import signal
import threading
from pathlib import Path

from .service import AgentService

log = logging.getLogger("approval_agent.worker")


def run_worker(service: AgentService, stop: threading.Event, poll_seconds: float = 0.25) -> None:
    worker_id = f"worker-{os.getpid()}-{threading.get_ident() % 10000}"
    # Container health check: the file's age shows that the loop is still turning.
    heartbeat = os.environ.get("APPROVAL_AGENT_WORKER_HEARTBEAT")
    while not stop.is_set():
        if heartbeat:
            Path(heartbeat).touch()
        try:
            worked = service.work_once(worker_id)
        except Exception as exc:
            # Unknown failure: leave the job leased. It becomes runnable again when the lease ends.
            log.error("job failed: %s", type(exc).__name__)
            worked = False
        if not worked:
            stop.wait(poll_seconds)


def main_loop(service: AgentService) -> None:
    """Entry point for the external worker. SIGTERM lets the current job finish first."""
    stop = threading.Event()

    def _handle(_signum: int, _frame: object) -> None:
        stop.set()

    signal.signal(signal.SIGTERM, _handle)
    signal.signal(signal.SIGINT, _handle)
    try:
        run_worker(service, stop)
    finally:
        service.close()
