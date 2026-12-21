# Security

This is a demonstration project that runs on synthetic data. It is not a product and it is not deployed anywhere.

## Reporting a problem

Please open a private security advisory on the repository's Security tab. If that is not available, open an issue that says a security report is waiting and gives no details, and the maintainer will arrange a private channel. Please do not put secrets, personal data or exploit details in a public issue.

## What to keep in mind when running it

- **The demo has no sign-in.** The review screen and the API take the caller's identity from an `X-Demo-User` header and a fixed list of fictional users. Run it on your own machine only. The compose file publishes the API on `127.0.0.1` and does not publish the database or the tool gateway.
- **No secrets are needed.** The default profile downloads nothing and calls no outside service. `.env.example` holds placeholders. Do not commit a real `.env`.
- **The compose database password is a local default.** The database is reachable only inside the compose network. Set `POSTGRES_PASSWORD` if you change that.
- **Model files are downloaded on request.** `make model-bootstrap` fetches pinned revisions from Hugging Face into `var/models`, which is not committed. Their sources and licences are listed in `docs/provenance.md`.
- **Use synthetic data.** The pre-model check, the scopes and the telemetry rules are demonstrations of controls. They have not been reviewed for use with real personal or confidential data. Real inbound email, ledgers and grant files contain personal and financial data and must not be loaded into this demo.

## Controls the repository demonstrates

| Risk | Control | Where it is tested |
| --- | --- | --- |
| Request text tries to instruct the model | Pre-model check; model output treated as data and validated; model has no write path | `tests/regression/test_pre_model_stop.py`, `tests/regression/test_malformed_output.py` |
| Agent reads documents outside the requester's scopes | Scope resolved from a per-run session token at the tool gateway, applied before ranking | `tests/integration/test_tool_adapters.py` |
| Tool called with unexpected arguments | Arguments validated as sent; unknown arguments rejected | `tests/integration/test_tool_adapters.py` |
| Action without approval, or with an outdated approval | Decision record bound to reviewer, proposal digest, request version and expiry; executor rechecks every cited document | `tests/regression/test_stale_approval.py`, `tests/regression/test_desk_workflows.py` |
| The wrong person approves | Reviewer role per workflow (manager, treasurer, board); reviewer must hold the scope of every cited document; no self-approval | `tests/regression/test_desk_workflows.py` |
| A reviewer rewrites a request and approves the result | Only the requester may edit request text; an operator or reviewer is refused | `tests/regression/test_review_fixes.py` |
| A proposal names a destination or leans on a document the reviewer was not checked against | The contractor queue must match a whole path written in the proposed policy version; every citation must come from that version | `tests/regression/test_review_fixes.py` |
| Model changes a figure, a flag, an amount or a destination | Code computes them; the draft contracts have no field for a flag or a queue; numbers in generated text must appear in the evidence; the executor writes declared fields only | `tests/regression/test_desk_workflows.py` |
| Email text tries to instruct the model | Pre-model check on the sender, subject and body; the model only names a category; code finds the supporting sentence and the queue | `tests/regression/test_desk_workflows.py` |
| A user reads another user's request | A run is readable by its requester, by a reviewer who holds its scope and role, and by an operator. A reviewer who lacks the scope of a cited document sees that a proposal exists and nothing of its content | `tests/integration/test_telemetry_and_api.py`, `tests/regression/test_review_fixes.py` |
| Action applied twice | Unique effect key inside one transaction | `tests/regression/test_duplicate_execution.py` |
| Free text leaks into logs or traces | Attribute filter; audit events hold ids and codes | `tests/integration/test_telemetry_and_api.py` |
| Runaway model loop or cost | Caps on steps, model calls, tool calls, retries, tokens, time and assumed spend | `tests/unit/test_policy_and_harness.py`, `tests/regression/test_malformed_output.py` |
| Container escape surface | Non-root user, read-only root file system, capabilities dropped, no new privileges, resource limits | `Dockerfile`, `compose.yaml` |

## Known gaps

- No authentication, rate limiting or CSRF protection on the API.
- The pre-model check is a short list of patterns. It will miss paraphrased attacks and will block some harmless requests.
- Generated wording is not checked against the evidence beyond its numbers. A grant sentence can add a reason or a benefit that no record states. The reviewer is the control for that.
- A budget note is checked for its numbers, the place of the budget figure, the percentage and direction words. The check does not tell the actual amount from the difference, and it knows a fixed list of direction words.
- A job that fails is retried up to three times. The usage counters of a failed attempt are not saved, so three attempts can spend up to three times the run budget before the run fails.
- Email bodies are stored as request documents and shown to reviewers. There is no redaction and no deletion path.
- Dependencies are locked in `uv.lock` and are not scanned for known vulnerabilities by this repository's CI.
- The Terraform example has not been applied or reviewed by a cloud security tool.
