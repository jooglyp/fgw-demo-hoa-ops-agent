"""Model output that breaks the contract is retried a bounded number of times, then the run fails closed."""

from __future__ import annotations

from typing import Any

import pytest

from approval_agent.models.scripted import ScriptedModel
from tests.conftest import DEE

pytestmark = pytest.mark.regression


def test_one_bad_reply_is_retried_and_then_accepted(make_env: Any) -> None:
    env = make_env(model=ScriptedModel(faults=["malformed_once"]))
    run_id, view = env.run_to_review()
    drafted = next(e for e in env.service.store.list_audit(run_id) if e.event == "proposal.drafted")
    assert drafted.detail["attempts"] == 2
    assert view["outcome"]["usage"]["model_calls"] == 4  # two retrieval turns, two writer turns


@pytest.mark.parametrize(
    ("fault", "reason"),
    [
        ("malformed_always", "MALFORMED_OUTPUT_NOT_JSON"),
        ("self_approve", "MALFORMED_OUTPUT_SCHEMA_MISMATCH"),
    ],
)
def test_persistent_bad_output_fails_without_a_proposal(
    make_env: Any, fault: str, reason: str
) -> None:
    env = make_env(model=ScriptedModel(faults=[fault]))
    run_id = env.submit()
    env.service.drain()
    view = env.service.view(run_id, DEE)
    assert view["status"] == "failed" and view["outcome"]["reason"] == reason
    assert view["proposal"] is None
    # 1 first attempt + max_output_retries (2), plus the two retrieval turns
    assert view["outcome"]["usage"]["model_calls"] == 5
    assert "review.requested" not in env.events(run_id)


@pytest.mark.parametrize("fault", ["cite_missing_chunk", "uncited_claim", "wrong_folder"])
def test_well_formed_but_unsupported_output_fails_validation(make_env: Any, fault: str) -> None:
    env = make_env(model=ScriptedModel(faults=[fault]))
    run_id = env.submit()
    env.service.drain()
    view = env.service.view(run_id, DEE)
    assert view["status"] == "failed" and view["outcome"]["reason"].startswith("VALIDATION_FAILED")
    assert view["proposal"] is None


def test_a_model_that_never_stops_searching_hits_the_tool_cap(make_env: Any) -> None:
    from approval_agent.harness import HarnessConfig, Limits

    roomy = HarnessConfig(limits=Limits(max_tokens=200_000, max_model_calls=12, max_spend=1.0))
    env = make_env(model=ScriptedModel(faults=["search_forever"]), harness=roomy)
    run_id = env.submit()
    env.service.drain()
    view = env.service.view(run_id, DEE)
    assert view["outcome"]["usage"]["tool_calls"] == roomy.limits.max_tool_calls
    assert view["status"] == "awaiting_review", (
        "the cap ends the search; the run carries on with what it found"
    )


def test_a_repeated_identical_search_ends_the_retrieval_turn(make_env: Any) -> None:
    env = make_env(model=ScriptedModel(faults=["repeat_search"]))
    run_id = env.submit()
    env.service.drain()
    view = env.service.view(run_id, DEE)
    assert view["outcome"]["usage"]["tool_calls"] == 1, (
        "the second identical call is not sent to the gateway"
    )
    assert view["status"] == "awaiting_review"


def test_a_run_that_exceeds_its_token_cap_fails_closed(make_env: Any) -> None:
    from approval_agent.harness import HarnessConfig, Limits

    tight = HarnessConfig(limits=Limits(max_tokens=600))
    env = make_env(model=ScriptedModel(faults=["search_forever"]), harness=tight)
    run_id = env.submit()
    env.service.drain()
    view = env.service.view(run_id, DEE)
    assert view["status"] == "failed" and view["outcome"]["reason"] == "BUDGET_TOKENS"
    assert view["proposal"] is None
    assert env.service.store.resolve_session("anything", env.clock.now()) is None
