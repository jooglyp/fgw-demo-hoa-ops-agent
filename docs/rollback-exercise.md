# Rollback exercise

A local exercise on the compose stack (API, worker, tool gateway, Postgres). All data is synthetic. Run on 2026-12-20 on one laptop, and repeated the same day on commit `8af2c74` after the review fixes of decision-log entry 18, with the same result. It can be repeated with:

```bash
uv run python scripts/rollback_exercise.py
make down
```

## What it exercises

A bad release reaches the worker while a request is waiting for a reviewer. The exercise checks that:

1. the bad release is visible as failed runs with a reason code, and no proposal is created from a failed run;
2. the request that was already waiting for review is untouched;
3. after the worker is rolled back, that request can still be approved and is executed exactly once;
4. new requests work again.

The "bad release" is a configuration change: the worker is redeployed with a tool gateway address where nothing listens (`scripts/rollback_exercise.bad-release.yaml`). The image is the same. This stands in for any release that breaks the worker's path to its tools.

## Transcript

```text
1. Release A: start the stack and bring one request to review
  $ docker compose up --build --detach --wait --wait-timeout 180
  ok   request 1 is waiting for review
2. Release B: the worker is redeployed with a wrong tool gateway address
  $ docker compose -f compose.yaml -f scripts/rollback_exercise.bad-release.yaml up --detach --wait --no-deps worker
3. A new request under release B
     status=failed reason=RETRIES_EXHAUSTED:GATEWAY_UNREACHABLE
  ok   request 2 fails closed, with no proposal
  ok   no proposal exists for the failed run
  ok   the reason code names the cause
  ok   request 1 is still waiting, untouched
4. Roll back: redeploy the worker from release A
  $ docker compose up --detach --wait --no-deps worker
5. Approve request 1, which was proposed before the bad release
  ok   approval accepted
  ok   request 1 is executed
  ok   exactly one effect was applied
6. A new request after the rollback
  ok   request 2 reaches review on a fresh run
Rollback exercise passed.
```

The whole exercise took 81 seconds including the image build.

## What the exercise found

The first attempt showed a defect that the single-process tests could not show. The demo clock started at the fixture date in every process, so after the worker was redeployed its clock was behind the API's and the gateway's. Audit timestamps went backwards, and with a longer gap a session token or an approval could have been judged against the wrong time.

The fix: the first process to start records a starting point in the store, and every process derives the demo time from it (`clock.py`, `Store.shared_value`). After the fix the 20 audit events of the exercise, written by three processes, are in time order. A unit test covers two clocks on one store.

This applies to the demo clock only. With `HOA_OPS_AGENT_CLOCK=system` every process uses the machine's clock.

## What it does not cover

- **A schema change.** There has been one schema version. Rolling back across a schema change needs migrations that stay compatible for one release.
- **A bad image.** Both releases used the same image. In the AWS design, a deployment whose tasks fail their health checks is stopped by the ECS deployment circuit breaker and the previous tasks keep running. That is configured in `infra/aws/main.tf` and has not been exercised.
- **Runs that were in progress at the moment of the redeploy.** That case is covered separately by `tests/regression/test_worker_restart.py`: a run interrupted part-way continues from its last checkpoint.
