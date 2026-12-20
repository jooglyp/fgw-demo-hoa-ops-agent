# Security

This is a demonstration project that runs on synthetic data. It is not a product and it is not deployed anywhere.

## Reporting a problem

Please open a private security advisory on the repository's Security tab. If that is not available, open an issue that says a security report is waiting and gives no details, and the maintainer will arrange a private channel. Please do not put secrets, personal data or exploit details in a public issue.

## What to keep in mind when running it

- **The demo has no sign-in.** The review screen and the API take the caller's identity from an `X-Demo-User` header and a fixed list of fictional users. Run it on your own machine only. The compose file publishes the API on `127.0.0.1` and does not publish the database or the tool gateway.
- **No secrets are needed.** The default profile downloads nothing and calls no outside service. `.env.example` holds placeholders. Do not commit a real `.env`.
- **The compose database password is a local default.** The database is reachable only inside the compose network. Set `POSTGRES_PASSWORD` if you change that.
- **Model files are downloaded on request.** `make model-bootstrap` fetches pinned revisions from Hugging Face into `var/models`, which is not committed. Their sources and licences are listed in `docs/provenance.md`.
- **Use synthetic data.** The pre-model check, the scopes and the telemetry rules are demonstrations of controls. They have not been reviewed for use with real personal or confidential data.

## Controls the repository demonstrates

| Risk | Control | Where it is tested |
| --- | --- | --- |
| Request text tries to instruct the model | Pre-model check; model output treated as data and validated; model has no write path | `tests/regression/test_pre_model_stop.py`, `tests/regression/test_malformed_output.py` |
| Agent reads documents outside the requester's scopes | Scope resolved from a per-run session token at the tool gateway, applied before ranking | `tests/integration/test_tool_adapters.py` |
| Tool called with unexpected arguments | Arguments validated as sent; unknown arguments rejected | `tests/integration/test_tool_adapters.py` |
| Action without approval, or with an outdated approval | Decision record bound to reviewer, proposal digest, request version and expiry; executor rechecks | `tests/regression/test_stale_approval.py` |
| Action applied twice | Unique effect key inside one transaction | `tests/regression/test_duplicate_execution.py` |
| Free text leaks into logs or traces | Attribute filter; audit events hold ids and codes | `tests/integration/test_telemetry_and_api.py` |
| Runaway model loop or cost | Caps on steps, model calls, tool calls, retries, tokens, time and assumed spend | `tests/unit/test_policy_and_harness.py`, `tests/regression/test_malformed_output.py` |
| Container escape surface | Non-root user, read-only root file system, capabilities dropped, no new privileges, resource limits | `Dockerfile`, `compose.yaml` |

## Known gaps

- No authentication, rate limiting or CSRF protection on the API.
- The pre-model check is a short list of patterns. It will miss paraphrased attacks and will block some harmless requests.
- Dependencies are locked in `uv.lock` and are not scanned for known vulnerabilities by this repository's CI.
- The Terraform example has not been applied or reviewed by a cloud security tool.
