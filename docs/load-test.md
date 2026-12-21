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

Run twice on 2026-12-20, AMD Ryzen 7 8845HS, 12 logical processors available to WSL, nothing else running. The two runs agreed to within a few percent; the figures are from the second.

| Measure | Value |
| --- | --- |
| Requests, clients, workers | 60, 6, 2 |
| Wall time | 23.2 s |
| Throughput | 2.6 requests per second |
| Outcomes | 15 waiting for review, 45 declined |
| Failed or timed-out requests | 0 |
| Spans with an error status | 0 |
| Time to accept a request (HTTP 202) | median 174 ms, 95th percentile 440 ms |
| Time from submit to resting state | median 2.32 s, 95th percentile 2.69 s, maximum 2.88 s |

Time inside one run, from the trace spans:

| Span | Count | Median | 95th percentile |
| --- | --- | --- | --- |
| `run.process` (whole run in the worker) | 60 | 681 ms | 980 ms |
| `node.retrieve` (agent loop with gateway calls) | 60 | 211 ms | 431 ms |
| `mcp.tool.search_documents` (one gateway call) | 60 | 4.4 ms | 11.5 ms |
| `node.write` | 59 | 57 ms | 142 ms |
| `model.call` (stand-in) | 179 | 0.05 ms | 0.16 ms |

## What it shows

- A run takes about 0.7 s in the worker, and a client waits about 2.3 s. With six clients and two workers the difference is time in the queue. The workers are the limit in this setup.
- About a third of a run is the retrieval step: opening an MCP session to the gateway, the tool call, and the checkpoint writes around it. The search itself takes a few milliseconds. The rest is spread over the other steps and their checkpoint writes; this test does not break it down further.
- With a real model these figures stop mattering. The local model needed a median of 38 s per run in the development evaluation (`evals/reports/dev-local-model.md`, measured while other work ran on the machine), more than fifty times the harness time measured here. Capacity planning for a real deployment would start from model latency and the provider's rate limits.

## Limits

- One machine, one process, SQLite. The compose stack with Postgres was not load tested.
- 60 requests is a small sample. The run takes about 25 seconds and can be repeated.
- An earlier version of this page reported 4.5 requests per second and 0.4 s per run. That was measured before the corpus grew to 170 cases and before the executor and the validators gained checks. The first 60 development requests are different ones now, so the two measurements cannot be compared, and I did not measure which change accounts for how much of the difference.
