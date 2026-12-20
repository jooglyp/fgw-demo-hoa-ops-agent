"""Replays and races apply an approved change once."""

from __future__ import annotations

import threading

import pytest

from approval_agent import approvals
from tests.conftest import CY, DEE, Env

pytestmark = pytest.mark.regression


def test_replaying_an_approval_returns_the_first_effect(env: Env) -> None:
    run_id, view = env.run_to_review()
    doc_id = view["request"]["doc_id"]
    approval_id = env.service.decide(run_id, CY, "approve", view["proposal"]["digest"])
    env.service.drain()
    assert env.service.store.current_version(doc_id) == 2

    again = approvals.execute(env.service.store, env.clock, approval_id)
    assert again.duplicate is True and again.to_version == 2
    assert env.service.store.current_version(doc_id) == 2
    assert env.service.store.count_effects(doc_id) == 1
    assert env.events(run_id).count("execution.applied") == 1
    assert env.events(run_id).count("execution.duplicate") == 1


def test_a_second_resume_job_does_not_repeat_the_effect(env: Env) -> None:
    run_id, view = env.run_to_review()
    doc_id = view["request"]["doc_id"]
    approval_id = env.service.decide(run_id, CY, "approve", view["proposal"]["digest"])
    # The same decision is delivered twice, as a retried message would be.
    env.service.store.enqueue(
        run_id, "resume", {"approval_id": approval_id, "action": "approve"}, env.clock.now()
    )
    assert env.service.drain() == 2
    assert env.service.view(run_id, DEE)["status"] == "executed"
    assert env.service.store.count_effects(doc_id) == 1
    assert env.service.store.current_version(doc_id) == 2


def test_concurrent_executions_write_once(env: Env) -> None:
    run_id, view = env.run_to_review()
    doc_id = view["request"]["doc_id"]
    approval = approvals.record_decision(
        env.service.store,
        env.clock,
        run_id=run_id,
        reviewer=CY,
        action="approve",
        proposal_digest=view["proposal"]["digest"],
        ttl_seconds=900,
    )
    results: list[object] = []
    barrier = threading.Barrier(6)

    def attempt() -> None:
        barrier.wait()
        try:
            results.append(approvals.execute(env.service.store, env.clock, approval.approval_id))
        except Exception as exc:
            results.append(exc)

    threads = [threading.Thread(target=attempt) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    applied = [r for r in results if getattr(r, "duplicate", None) is False]
    assert len(applied) == 1, results
    assert env.service.store.count_effects(doc_id) == 1
    assert env.service.store.current_version(doc_id) == 2
