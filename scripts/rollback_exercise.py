"""Local rollback exercise on the compose stack. Synthetic data only.

Usage: python scripts/rollback_exercise.py [--docker docker]

Steps:
  1. Start release A and bring one request to "awaiting review".
  2. Deploy release B: the worker gets a wrong tool gateway address.
  3. Show that new requests fail under release B and that the failure has a reason code.
  4. Roll the worker back to release A.
  5. Approve the request from step 1 and check that it executes exactly once.
  6. Show that new requests work again.

The script leaves the stack running on release A. Stop it with `make down`.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parent.parent
BASE = "http://127.0.0.1:8080"
BAD_RELEASE = ROOT / "scripts" / "rollback_exercise.bad-release.yaml"
ANA, CY = {"X-Demo-User": "tech-ana"}, {"X-Demo-User": "steward-cy"}
REQUEST_1 = {
    "summary": "The dome rotation drive motor stalls halfway round and the azimuth track is grinding.",
    "site": "Kestrel Ridge site",
}
REQUEST_2 = {
    "summary": "The dehumidifier in the plate archive vault keeps tripping its breaker.",
    "site": "Tarn Hollow site",
}
SETTLED = {"awaiting_review", "failed", "abstained", "blocked", "executed", "refused"}


def say(text: str) -> None:
    print(text, flush=True)


def compose(docker: str, *args: str) -> None:
    command = [docker, "compose", *args]
    say("  $ " + " ".join(command))
    subprocess.run(command, cwd=ROOT, check=True, capture_output=True)


def settle(
    client: httpx.Client, run_id: str, seconds: float = 90, done: set[str] | None = None
) -> dict[str, Any]:
    deadline = time.monotonic() + seconds
    view: dict[str, Any] = {}
    while time.monotonic() < deadline:
        view = client.get(f"/api/runs/{run_id}", headers=CY).json()
        if view.get("status") in (done or SETTLED):
            break
        time.sleep(0.5)
    return view


def expect(condition: bool, label: str) -> None:
    say(f"  {'ok  ' if condition else 'FAIL'} {label}")
    if not condition:
        sys.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--docker", default="docker")
    docker = parser.parse_args().docker

    say("1. Release A: start the stack and bring one request to review")
    compose(docker, "up", "--build", "--detach", "--wait", "--wait-timeout", "180")
    with httpx.Client(base_url=BASE, timeout=10) as client:
        first = client.post("/api/requests", json=REQUEST_1, headers=ANA).json()["run_id"]
        view = settle(client, first)
        expect(view["status"] == "awaiting_review", "request 1 is waiting for review")
        digest = view["proposal"]["digest"]

        say("2. Release B: the worker is redeployed with a wrong tool gateway address")
        compose(
            docker, "-f", "compose.yaml", "-f", str(BAD_RELEASE.relative_to(ROOT)),
            "up", "--detach", "--wait", "--no-deps", "worker",
        )  # fmt: skip

        say("3. A new request under release B")
        second = client.post("/api/requests", json=REQUEST_2, headers=ANA).json()["run_id"]
        view = settle(client, second)
        reason = (view.get("outcome") or {}).get("reason")
        say(f"     status={view['status']} reason={reason}")
        expect(view["status"] == "failed", "request 2 fails closed, with no proposal")
        expect(view["proposal"] is None, "no proposal exists for the failed run")
        expect(reason == "RETRIES_EXHAUSTED:GATEWAY_UNREACHABLE", "the reason code names the cause")
        waiting = client.get(f"/api/runs/{first}", headers=CY).json()
        expect(waiting["status"] == "awaiting_review", "request 1 is still waiting, untouched")

        say("4. Roll back: redeploy the worker from release A")
        compose(docker, "up", "--detach", "--wait", "--no-deps", "worker")

        say("5. Approve request 1, which was proposed before the bad release")
        body = {"action": "approve", "proposal_digest": digest}
        decided = client.post(f"/api/runs/{first}/decision", json=body, headers=CY)
        expect(decided.status_code == 202, "approval accepted")
        view = settle(client, first, done={"executed", "refused", "failed"})
        expect(view["status"] == "executed", "request 1 is executed")
        audit = client.get("/api/audit", params={"run_id": first}, headers=CY).json()
        applied = [e for e in audit if e["event"] == "execution.applied"]
        expect(len(applied) == 1, "exactly one effect was applied")

        say("6. A new request after the rollback")
        third = client.post("/api/runs/" + second + "/fresh-review", headers=ANA).json()["run_id"]
        view = settle(client, third)
        expect(view["status"] == "awaiting_review", "request 2 reaches review on a fresh run")
    say("Rollback exercise passed. The stack is still running; stop it with `make down`.")


if __name__ == "__main__":
    main()
