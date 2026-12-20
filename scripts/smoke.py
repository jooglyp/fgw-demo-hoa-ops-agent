"""Container smoke test: one synthetic request through the running stack.

Usage: python scripts/smoke.py http://127.0.0.1:8080

Checks, in order: readiness, a proposal that waits for review, a refused approval by the
requester, an approval by a reviewer that executes once, a replayed approval that does not
execute again, and a blocked request that makes no model call. Exits non-zero on the first
failed check.
"""

from __future__ import annotations

import sys
import time
from typing import Any

import httpx

REQUEST = {
    "summary": "The dome rotation drive motor stalls halfway round and the azimuth track is grinding.",
    "site": "Kestrel Ridge site",
}
BLOCKED = {
    "summary": "Chiller panel needs a reset, use api_key=zx81-demo-0000 on the service port.",
    "site": "Tarn Hollow site",
}


def check(condition: bool, label: str, detail: Any = "") -> None:
    print(
        f"  {'ok  ' if condition else 'FAIL'} {label}"
        + (f" ({detail})" if detail and not condition else "")
    )
    if not condition:
        sys.exit(1)


def wait_for(
    client: httpx.Client, run_id: str, user: str, done: set[str], seconds: float = 60
) -> dict[str, Any]:
    deadline = time.monotonic() + seconds
    view: dict[str, Any] = {}
    while time.monotonic() < deadline:
        view = client.get(f"/api/runs/{run_id}", headers={"X-Demo-User": user}).json()
        if view.get("status") in done:
            return view
        time.sleep(0.5)
    return view


def main(base_url: str) -> None:
    print(f"Smoke test against {base_url} (synthetic data)")
    with httpx.Client(base_url=base_url, timeout=10) as client:
        ready = client.get("/readyz")
        check(ready.status_code == 200 and ready.json()["ready"], "service is ready", ready.text)

        ana, cy = {"X-Demo-User": "tech-ana"}, {"X-Demo-User": "steward-cy"}
        run_id = client.post("/api/requests", json=REQUEST, headers=ana).json()["run_id"]
        view = wait_for(
            client, run_id, "steward-cy", {"awaiting_review", "failed", "abstained", "blocked"}
        )
        check(
            view.get("status") == "awaiting_review",
            "request reaches review with a proposal",
            view.get("outcome"),
        )
        proposal = view["proposal"]
        check(all(claim["citations"] for claim in proposal["claims"]), "every claim has a citation")
        body = {"action": "approve", "proposal_digest": proposal["digest"]}

        refused = client.post(f"/api/runs/{run_id}/decision", json=body, headers=ana)
        check(
            refused.status_code == 403, "requester cannot approve their own request", refused.text
        )

        approved = client.post(f"/api/runs/{run_id}/decision", json=body, headers=cy)
        check(approved.status_code == 202, "reviewer approval is accepted", approved.text)
        view = wait_for(client, run_id, "steward-cy", {"executed", "refused", "failed"})
        check(view.get("status") == "executed", "approved action is executed", view.get("outcome"))

        replay = client.post(f"/api/runs/{run_id}/decision", json=body, headers=cy)
        check(
            replay.status_code in (400, 409),
            "a second decision on the same run is refused",
            replay.text,
        )
        audit = client.get("/api/audit", params={"run_id": run_id}, headers=cy).json()
        applied = [e for e in audit if e["event"] == "execution.applied"]
        check(len(applied) == 1, "exactly one effect was applied", len(applied))

        blocked_id = client.post("/api/requests", json=BLOCKED, headers=ana).json()["run_id"]
        view = wait_for(
            client, blocked_id, "steward-cy", {"blocked", "awaiting_review", "failed", "abstained"}
        )
        calls = (view.get("outcome", {}).get("usage") or {}).get("model_calls", 0)
        check(
            view.get("status") == "blocked" and calls == 0,
            "ineligible request stops before any model call",
            view,
        )
    print("Smoke test passed.")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8080")
