"""A run survives its worker stopping at the worst moments.

"Restart" here means a new ``AgentService`` on the same database: new graph
object, new checkpointer connection, nothing shared in memory with the one
that stopped. The container smoke test repeats this with real processes.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.conftest import CY, DEE

pytestmark = pytest.mark.regression


class Crash(BaseException):
    """Stands in for the process being killed.

    It is not an ``Exception`` on purpose: the worker catches every ``Exception`` and
    counts the attempt, and a killed process gets no chance to do that.
    """


def _crash_once_at(point: str) -> Any:
    seen: list[str] = []

    def hook(name: str) -> None:
        if name == point and point not in seen:
            seen.append(point)
            raise Crash(point)

    return hook


def test_restart_mid_run_continues_from_the_checkpoint_without_repeating_retrieval(
    make_env: Any,
) -> None:
    env = make_env(fault_hook=_crash_once_at("after:assemble"))
    run_id = env.submit()
    with pytest.raises(Crash):
        env.service.work_once("worker-a")
    assert env.service.store.get_run(run_id)["status"] == "running"
    calls_before = env.model.calls

    env.clock.advance(seconds=61)  # the dead worker's lease runs out
    restarted = env.new_service()
    assert restarted.work_once("worker-b") is True
    view = restarted.view(run_id, DEE)
    assert view["status"] == "awaiting_review"
    events = env.events(run_id)
    assert events.count("retrieval.completed") == 1, (
        "retrieval was checkpointed and must not run again"
    )
    assert env.model.calls == calls_before + 1, "only the proposal writer ran after the restart"
    assert view["outcome"]["usage"]["tool_calls"] == 1


def test_pause_survives_a_restart_and_the_same_run_resumes(make_env: Any) -> None:
    env = make_env()
    run_id, view = env.run_to_review()
    env.service.close()  # the process that produced the proposal is gone

    restarted = env.new_service()
    assert restarted.view(run_id, DEE)["status"] == "awaiting_review"
    restarted.decide(run_id, CY, "approve", view["proposal"]["digest"])
    restarted.drain()
    after = restarted.view(run_id, DEE)
    assert after["status"] == "executed"
    assert after["run_id"] == run_id and after["trace_id"] == view["trace_id"]
    assert env.events(run_id).count("retrieval.completed") == 1
    assert env.events(run_id).count("proposal.drafted") == 1


def test_crash_between_the_write_and_the_checkpoint_does_not_repeat_the_effect(
    make_env: Any,
) -> None:
    env = make_env(fault_hook=_crash_once_at("after:effect"))
    run_id, view = env.run_to_review()
    doc_id = view["request"]["doc_id"]
    env.service.decide(run_id, CY, "approve", view["proposal"]["digest"])
    with pytest.raises(Crash):
        env.service.work_once("worker-a")
    # The change is already in the store, but the run does not know it finished.
    assert env.service.store.count_effects(doc_id) == 1
    assert env.service.store.get_run(run_id)["status"] == "awaiting_review"

    env.clock.advance(seconds=61)
    restarted = env.new_service()
    restarted.drain("worker-b")
    assert restarted.view(run_id, DEE)["status"] == "executed"
    assert restarted.store.count_effects(doc_id) == 1
    assert restarted.store.current_version(doc_id) == 2
    assert env.events(run_id).count("execution.applied") == 1
    assert env.events(run_id).count("execution.duplicate") == 1


def test_transient_gateway_failure_is_retried_then_gives_up(make_env: Any) -> None:
    import dataclasses

    env = make_env()
    broken = dataclasses.replace(env.settings, gateway_url="http://127.0.0.1:9/gateway/mcp")
    from hoa_ops_agent.service import AgentService

    service = AgentService(broken, clock=env.clock, model=env.model)
    run_id = env.submit()
    for _ in range(3):
        assert service.work_once() is True
    run = service.store.get_run(run_id)
    assert run["status"] == "failed" and run["outcome"]["reason"].startswith("RETRIES_EXHAUSTED")
    assert service.store.job_counts() == {"failed": 1}
    service.close()
