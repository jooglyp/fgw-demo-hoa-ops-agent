"""Repeatable local load test. Synthetic requests, scripted stand-in model, no network.

Usage: python scripts/load_test.py [--requests 60] [--clients 6] [--workers 2]

What it measures: how the API, the job queue, the tool gateway and the store behave when
several clients submit at once. What it does not measure: language model latency. The
stand-in model answers in microseconds, so the numbers describe the harness around the
model. Results go to var/load-test/report.json and are printed as a table.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import logging
import shutil
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import httpx

from hoa_ops_agent import telemetry
from hoa_ops_agent.api.app import create_app
from hoa_ops_agent.config import Settings
from hoa_ops_agent.localserver import free_port, serve_in_thread
from hoa_ops_agent.service import AgentService
from hoa_ops_agent.worker import run_worker

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "var" / "load-test"
TERMINAL = {"awaiting_review", "blocked", "abstained", "failed"}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--requests", type=int, default=60)
    parser.add_argument("--clients", type=int, default=6)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()

    for noisy in ("httpx", "mcp"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    port = free_port()
    settings = dataclasses.replace(
        Settings(),
        database_url=f"sqlite:///{OUT}/load.db",
        gateway_url=f"http://127.0.0.1:{port}/gateway/mcp",
        trace_dir=OUT / "traces",
        model_provider="scripted",
        profile="offline",
    )
    telemetry.init_tracing("load-test", settings.trace_dir)
    service = AgentService(settings)
    service.seed_corpus(ROOT / "fixtures" / "corpus.jsonl")
    app = create_app(
        service, identities_path=ROOT / "fixtures" / "identities.json", embedded_worker=False
    )

    # The same cases every time: the first N development cases in file order.
    split = json.loads((ROOT / "evals/golden/split.json").read_text(encoding="utf-8"))
    dev = set(split["splits"]["dev"])
    cases = [
        json.loads(line)
        for line in (ROOT / "evals/golden/cases.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    # Repair requests only: they are the runs that use retrieval and the model gateway.
    requests = [
        c["request"] for c in cases if c["case_id"] in dev and c["workflow"] == "contractor_support"
    ]
    requests = [requests[i % len(requests)] for i in range(args.requests)]

    stop = threading.Event()
    workers = [
        threading.Thread(target=run_worker, args=(service, stop, 0.02), daemon=True)
        for _ in range(args.workers)
    ]
    results: list[dict[str, Any]] = []
    lock = threading.Lock()

    def one(body: dict[str, str]) -> None:
        headers = {"X-Demo-User": "owner-ana"}
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=30) as client:
            started = time.perf_counter()
            run_id = client.post("/api/requests", json=body, headers=headers).json()["run_id"]
            accepted = time.perf_counter()
            status = "timeout"
            while time.perf_counter() - started < 60:
                status = client.get(f"/api/runs/{run_id}", headers=headers).json()["status"]
                if status in TERMINAL:
                    break
                time.sleep(0.02)
            done = time.perf_counter()
        with lock:
            results.append(
                {
                    "status": status,
                    "accept_ms": (accepted - started) * 1000,
                    "total_ms": (done - started) * 1000,
                }
            )

    with serve_in_thread(app, port):
        for worker in workers:
            worker.start()
        wall = time.perf_counter()
        with ThreadPoolExecutor(max_workers=args.clients) as pool:
            list(pool.map(one, requests))
        wall = time.perf_counter() - wall
        stop.set()
        for worker in workers:
            worker.join(timeout=10)
    service.close()

    totals = [r["total_ms"] for r in results]
    accepts = [r["accept_ms"] for r in results]
    by_status: dict[str, int] = {}
    for r in results:
        by_status[r["status"]] = by_status.get(r["status"], 0) + 1
    spans = telemetry.summarise(telemetry.load_spans(settings.trace_dir))
    report = {
        "synthetic": True,
        "model": "scripted stand-in (not a language model)",
        "requests": args.requests,
        "clients": args.clients,
        "workers": args.workers,
        "wall_seconds": round(wall, 2),
        "requests_per_second": round(args.requests / wall, 2),
        "statuses": dict(sorted(by_status.items())),
        "accept_ms": {
            "p50": round(telemetry.percentile(accepts, 0.5), 1),
            "p95": round(telemetry.percentile(accepts, 0.95), 1),
        },
        "submit_to_terminal_ms": {
            "p50": round(telemetry.percentile(totals, 0.5), 1),
            "p95": round(telemetry.percentile(totals, 0.95), 1),
            "max": round(max(totals), 1),
        },
        "spans": {
            name: row
            for name, row in spans["spans"].items()
            if name
            in (
                "run.process",
                "node.retrieve",
                "node.write",
                "mcp.tool.search_documents",
                "model.call",
            )
        },
        "span_errors": sum(row["errors"] for row in spans["spans"].values()),
    }
    (OUT / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    failed = by_status.get("timeout", 0) + by_status.get("failed", 0)
    if failed:
        print(f"{failed} requests timed out or failed")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
