# ADR 0002: Tool scope comes from the session token, and one registry defines every tool

Status: accepted, implemented and tested.

## Context

The retrieval specialist is a model-driven agent that decides what to search for. Policies belong to scopes (common areas, amenities, reserve projects), and a requester may read only some of them. If the scope were a tool argument, a model that was confused or manipulated by request text could ask for a wider scope.

The same tools are also needed in three places: over MCP for the agent, in process for tests, and on the command line for an operator.

## Decision

1. Before retrieval the worker creates a session token for the run. The store keeps its hash together with the requester's identity, scopes and an expiry. The token is revoked when retrieval ends.
2. The agent's only tools come from the MCP gateway. The gateway reads the bearer token from the HTTP request, resolves it to scopes and searches inside those scopes. `search_documents` has no scope argument.
3. The gateway validates the arguments exactly as they were sent. Unknown arguments are an error. The MCP library drops unknown arguments before the tool function runs, so the gateway reads the raw request to see them.
4. Tools are defined once in `tools.py` with typed arguments, the roles that may call them and whether they write. The MCP gateway, the in-process adapter and the command-line adapter are generated from that registry. The gateway refuses to start if its tool list differs from the registry's read-only tools for the agent role.
5. Tools that write (`record_decision`, `execute_approval`) are not exposed to the agent role on any adapter. The executor role cannot be used from the command line.

## Alternatives considered

- **Filter results after the search.** The ranking would then depend on documents the requester may not read, and their existence could leak through scores or counts. Scope is applied before ranking.
- **Give the agent in-process Python tools.** Simpler, but the scope decision would sit in the same process as the model loop, and the demo would not show a tool boundary that can be deployed separately.
- **One long-lived service credential for the agent.** A leaked credential would read everything. A per-run token reads one requester's scopes for a few minutes.

## Consequences

- Retrieval needs a network hop even on one machine. The demo and the tests start a local gateway.
- A run cannot search after its token is revoked. A later search for the same request needs a new run.
- Adding a tool means adding it to the registry with its roles. A test compares the adapters with the registry.
- The three desk workflows do not use the agent or the gateway. They read a fixed set of records by id in code, and the same scope rule is applied to each record before its text can enter the evidence packet.

## Evidence

`tests/integration/test_tool_adapters.py`, `tests/regression/test_evidence_rules.py`, failure mode FM-CIT-01.
