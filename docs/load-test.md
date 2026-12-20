# Load test

Synthetic requests, scripted stand-in model, one laptop. This measures the software around the model: the API, the job queue, the tool gateway and the store. It says nothing about language model latency, and it is not a production measurement.

## How to run it

```bash
make load-test
# or: uv run python scripts/load_test.py --requests 60 --clients 6 --workers 2
```

The script starts the API and the tool gateway in one process on a free local port, with SQLite as the store and two worker threads. Six clients submit the first 60 development requests and poll each run until it reaches a resting state. The same requests are sent in the same order every time. The report is written to `var/load-test/report.json`.

All requests are submitted as one demo user, so the mix of outcomes differs from the evaluation, where each case has its own requester and scopes.

## Result

Run on 2026-12-20, AMD Ryzen 7 8845HS, 12 logical processors available to WSL, nothing else running.

| Measure | Value |
| --- | --- |
| Requests, clients, workers | 60, 6, 2 |
| Wall time | 13.3 s |
| Throughput | 4.5 requests per second |
| Outcomes | 14 waiting for review, 42 declined, 4 stopped before a model call |
| Failed or timed-out requests | 0 |
| Spans with an error status | 0 |
| Time to accept a request (HTTP 202) | median 97 ms, 95th percentile 223 ms |
| Time from submit to resting state | median 1.31 s, 95th percentile 1.64 s, maximum 2.27 s |

Time inside one run, from the trace spans:

| Span | Count | Median | 95th percentile |
| --- | --- | --- | --- |
| `run.process` (whole run in the worker) | 60 | 393 ms | 755 ms |
| `node.retrieve` (agent loop with gateway calls) | 56 | 171 ms | 359 ms |
| `mcp.tool.search_documents` (one gateway call) | 56 | 5.9 ms | 11.6 ms |
| `node.write` | 55 | 31 ms | 68 ms |
| `model.call` (stand-in) | 167 | 0.06 ms | 0.16 ms |

## What it shows

- A run takes about 0.4 s in the worker, and a client waits about 1.3 s. With six clients and two workers the difference is time in the queue. The workers are the limit in this setup.
- The largest part of a run is the retrieval step: opening an MCP session to the gateway, the tool call, and the checkpoint writes around it. The search itself takes a few milliseconds.
- With a real model these figures stop mattering. The local model needs about 33 s per run on this CPU (`evals/reports/dev-local-model.md`), which is 80 times the harness time measured here. Capacity planning for a real deployment would start from model latency and the provider's rate limits.

## Limits

- One machine, one process, SQLite. The compose stack with Postgres was not load tested.
- 60 requests is a small sample. The run takes 13 seconds and can be repeated; expect the figures to move by tens of percent between runs.
- The same test run while another CPU-bound job was active gave 2.9 requests per second and a median of 2.1 s from submit to resting state.
