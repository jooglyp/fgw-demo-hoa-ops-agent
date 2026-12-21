"""The optional coverage decision before the writer can lose a proposal and cannot create one."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest

from hoa_ops_agent.agents.proposal_writer import coverage_options
from hoa_ops_agent.domain import EvidenceItem, EvidencePacket
from hoa_ops_agent.harness import HarnessConfig
from hoa_ops_agent.models.scripted import ScriptedModel
from hoa_ops_agent.retrieval.text import ChunkingConfig
from tests.conftest import DEE

pytestmark = pytest.mark.regression

# 120-word chunks keep a policy's "Applies to" section in one retrieved chunk.
SELECT = HarnessConfig(writer_mode="select_then_write", chunking=ChunkingConfig(120, 30))
VENDING = "The vending machine in the clubhouse lobby keeps the coins and gives nothing."


def _coverage(env: Any, run_id: str) -> dict[str, Any]:
    events = [e for e in env.service.store.list_audit(run_id) if e.event == "coverage.decided"]
    assert len(events) == 1
    return events[0].detail


def test_a_covered_request_is_chosen_and_the_proposal_matches_the_choice(make_env: Any) -> None:
    env = make_env(harness=SELECT)
    run_id = env.submit()
    env.service.drain()
    view = env.service.view(run_id, DEE)
    assert view["status"] == "awaiting_review", view["outcome"]
    decision = _coverage(env, run_id)
    assert decision["code"] == "COVERAGE_CHOSEN"
    assert view["proposal"]["evidence"] == [decision["choice"]]
    assert view["harness"]["writer_mode"] == "select_then_write"
    assert "select" in view["harness"]["prompts"]


def test_an_uncovered_request_is_declined_before_the_writer_runs(make_env: Any) -> None:
    env = make_env(harness=SELECT)
    run_id = env.submit(VENDING)
    env.service.drain()
    view = env.service.view(run_id, DEE)
    assert view["status"] == "abstained" and view["outcome"]["reason"] == "COVERAGE_NONE"
    assert view["proposal"] is None
    assert "proposal.drafted" not in env.events(run_id), "the writer is not called after 'none'"


def test_a_term_that_is_not_in_the_chosen_policy_becomes_a_decline(make_env: Any) -> None:
    env = make_env(model=ScriptedModel(faults=["select_unlisted_term"]), harness=SELECT)
    run_id = env.submit()
    env.service.drain()
    view = env.service.view(run_id, DEE)
    assert view["status"] == "abstained"
    assert view["outcome"]["reason"] == "COVERAGE_TERM_NOT_IN_POLICY"
    assert view["proposal"] is None and "proposal.drafted" not in env.events(run_id)


def test_the_coverage_decision_is_audited_without_request_or_policy_text(make_env: Any) -> None:
    env = make_env(harness=SELECT)
    run_id = env.submit()
    env.service.drain()
    detail = _coverage(env, run_id)
    assert set(detail) == {"code", "attempts", "options", "choice"}
    assert all(set(option) == {"doc_id", "version"} for option in detail["options"])


def test_options_are_read_from_the_applies_and_excludes_sections() -> None:
    text = (
        "Example unit repairs. Policy POL-0002, version 1. 2. Applies to. Requests about the "
        "inlet valve, float switch and drain pan. Typical faults are sticking or leaking. "
        "3. Does not apply to. Requests about the wall heaters. Those are handled elsewhere. "
        "4. Contractor. Send the work order to the contractor queue work-orders/example/open."
    )
    packet = EvidencePacket(
        packet_id="pkt_test",
        as_of=datetime(2031, 3, 14, tzinfo=UTC),
        budget_tokens=700,
        used_tokens=80,
        items=[
            EvidenceItem(
                chunk_id="POL-0002@v1#x-0", doc_id="POL-0002", version=1, scope="common-areas",
                title="Example unit repairs", text=text, tokens=80,
            )
        ],
        selection=[],
    )  # fmt: skip
    (option,) = coverage_options(packet)
    assert option.applies_to == "Requests about the inlet valve, float switch and drain pan."
    assert option.typical_faults == "Typical faults are sticking or leaking."
    assert option.does_not_apply_to.startswith("Requests about the wall heaters.")
