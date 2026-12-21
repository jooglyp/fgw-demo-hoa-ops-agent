"""Replays and races apply an approved change once."""

from __future__ import annotations

import threading

import pytest

from hoa_ops_agent import approvals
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
    # Every other attempt is told it was a replay. None is told the resource changed.
    assert all(getattr(r, "duplicate", None) is True for r in results if r not in applied), results
    assert env.service.store.count_effects(doc_id) == 1
    assert env.service.store.current_version(doc_id) == 2


def test_a_write_that_missed_the_first_one_is_reported_as_a_replay(env: Env) -> None:
    """Two executors pass every check at the same moment. The store must tell the second it was a replay."""
    run_id, view = env.run_to_review()
    doc_id = view["request"]["doc_id"]
    approval_id = env.service.decide(run_id, CY, "approve", view["proposal"]["digest"])
    env.service.drain()
    store = env.service.store
    first = store.get_effect(view["proposal"]["digest"])
    assert first is not None and first.duplicate is False
    real_lookup = store.get_effect
    calls = {"n": 0}

    def lookup_that_misses_once(effect_key: str):  # type: ignore[no-untyped-def]
        calls["n"] += 1
        return None if calls["n"] == 1 else real_lookup(effect_key)

    store.get_effect = lookup_that_misses_once  # type: ignore[method-assign]
    try:
        again = store.apply_effect(
            effect_key=first.effect_key,
            run_id=run_id,
            approval_id=approval_id,
            doc_id=doc_id,
            from_version=first.from_version,
            meta_changes={"work_order_queue": "anything"},
            now=env.clock.now(),
        )
    finally:
        store.get_effect = real_lookup  # type: ignore[method-assign]
    assert again.duplicate is True and again.to_version == first.to_version
    assert store.count_effects(doc_id) == 1
    assert store.current_version(doc_id) == 2
