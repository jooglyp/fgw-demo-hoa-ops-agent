# Contributing

This is a demonstration project. Issues and pull requests are welcome, and replies may be slow.

## Ground rules

1. **Synthetic data only.** Every fixture, case, label and example in this repository is invented. Do not add real documents, real names, real organisations, real addresses or data derived from them. New fixtures come from the seeded generator in `src/hoa_ops_agent/synth` or are written by hand and described in `fixtures/SCHEMA.md`. This applies to emails, ledgers and grant text as much as to policies.
2. **No secrets.** Do not commit keys, tokens, `.env` files, state files, traces or run outputs. `make secrets-scan` checks the tree and the history.
3. **State what was run.** A pull request should say which `make` targets were run and what they printed. If a check was skipped, say so.
4. **Dependencies and models need a licence.** Add new ones to `docs/provenance.md` with their source and licence. `make licenses` must pass.

## Setup

```bash
make install      # locked dependencies into .venv
make demo         # scripted walkthrough
make verify       # every check; needs Docker and Terraform
```

Without Docker or Terraform, run the parts: `make lint types test regression eval licenses`.

## Changing behaviour

- **A bug in the agent flow.** Add a failing test under `tests/regression` first, then fix it.
- **A prompt, a retrieval setting or a model.** Run `make eval` (and `make eval-model` if it affects the local model profile) and include the comparison with the accepted baseline. Changes are chosen on the development split. The held-out split is run once for a candidate that is otherwise finished.
- **A new way to fail.** Add it to `evals/failure_modes.yaml`, run `make rubric`, and add cases or checks for it.
- **A new workflow.** Add a module under `src/hoa_ops_agent/workflows` with a `WorkflowSpec`, register it in `workflows/__init__.py`, give it an endpoint, and add regression tests for its declines, its validation and a change of evidence after approval. Decide first what code can compute, and give the model a draft type with no field for those things.
- **A threshold in `evals/gates.yaml`.** Explain the new number in the file's `why` field.
- **Fixtures.** Edit the generator, run `make generate`, and commit the generator and its output together. `make rubric-check` fails if they differ.

## Baselines

`python -m hoa_ops_agent.evalkit baseline-accept` writes a baseline with the name of the person who accepted it. Accept a baseline only after reading the run's report and its list of failures. The release check requires the repository owner's name on the baseline.

## Style

- Python 3.12, formatted and linted with Ruff, type checked with Pyright (`make lint types`).
- Documentation uses plain sentences. Say what was measured and how. Mark each capability as implemented and tested, scaffolded and validated, or design only.
