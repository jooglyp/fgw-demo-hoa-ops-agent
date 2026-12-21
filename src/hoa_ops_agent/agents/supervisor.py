"""Checkpointed supervisor graph.

    eligibility -> retrieve -> assemble -> write -> validate -> review -> execute

The graph is the same for every workflow. A node asks the workflow registry
for the part that differs: how evidence is gathered, which writer and draft
contract apply, and how a draft is checked.

Each arrow is a checkpoint. A run that stops (blocked, abstained, failed,
rejected, refused) ends early. ``review`` pauses the run until a decision has
been recorded; the run then continues in the same thread of checkpoints, in
any worker process.

Nodes return small JSON values only. Document text is not kept in the
checkpoint beyond the evidence packet a reviewer needs to see.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol, TypedDict, cast

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from .. import approvals
from ..clock import Clock
from ..config import Settings
from ..domain import Document, EvidencePacket, Hit, Principal, RunStatus
from ..errors import BudgetExceeded, ExecutionRefused, MalformedOutput, NotFound
from ..harness import HarnessConfig, RunBudget
from ..models.base import MeteredModel, ModelAdapter
from ..policy import check_eligibility
from ..retrieval.packet import build_packet
from ..store import Store
from ..telemetry import set_attrs, span, trace_id_of
from ..workflows import WorkflowSpec, contractor, spec_for
from .proposal_writer import select_policy, write_proposal
from .retrieval_specialist import run_retrieval


class _RunStateBase(TypedDict):
    """Set when the run starts and never changed."""

    run_id: str
    request_doc_id: str
    request_version: int
    principal: dict[str, Any]


class RunState(_RunStateBase, total=False):
    """Written by the nodes as the run moves on."""

    status: str
    reason: str | None
    eligibility: dict[str, Any]
    hits: list[dict[str, Any]]
    packet: dict[str, Any]
    draft: dict[str, Any] | None
    validation: dict[str, Any]
    proposal_id: str | None
    proposal_digest: str | None
    decision: dict[str, Any]
    execution: dict[str, Any]
    usage: dict[str, Any]


class NodeFn(Protocol):
    def __call__(self, state: RunState) -> dict[str, Any]: ...


def _need(state: RunState, key: str) -> Any:
    """A value an earlier node must have written. Missing means the graph order is wrong."""
    values = cast(dict[str, Any], state)
    if key not in values:
        raise RuntimeError(f"run state has no {key!r}")
    return values[key]


def _noop(_point: str) -> None:
    return None


@dataclass
class Deps:
    store: Store
    clock: Clock
    settings: Settings
    model: ModelAdapter
    harness: HarnessConfig
    fault_hook: Callable[[str], None] = field(default=_noop)


def build_graph(deps: Deps) -> StateGraph:
    store, clock = deps.store, deps.clock

    def audit(
        state: RunState, event: str, detail: dict[str, Any], actor: str = "supervisor"
    ) -> None:
        run = store.get_run(state["run_id"])
        store.audit(
            event,
            actor=actor,
            now=clock.now(),
            run_id=state["run_id"],
            trace_id=trace_id_of(run["traceparent"]),
            detail=detail,
        )

    def node(name: str, fn: Callable[[RunState, RunBudget], dict[str, Any]]) -> NodeFn:
        def wrapped(state: RunState) -> dict[str, Any]:
            run = store.get_run(state["run_id"])
            budget = RunBudget(deps.harness.limits, state.get("usage"))
            with span(
                f"node.{name}", traceparent=run["traceparent"], **{"run.id": state["run_id"]}
            ) as current:
                try:
                    budget.step()
                    update: dict[str, Any] = fn(state, budget)
                except (BudgetExceeded, MalformedOutput) as exc:
                    update = {"status": RunStatus.FAILED.value, "reason": exc.code}
                    audit(state, "run.failed", {"node": name, "code": exc.code})
                if update.get("status"):
                    set_attrs(
                        current,
                        **{"run.status": update["status"], "run.reason": update.get("reason")},
                    )
                update["usage"] = budget.snapshot()
            deps.fault_hook(f"after:{name}")
            return update

        return wrapped

    def request_of(state: RunState) -> tuple[Document, WorkflowSpec]:
        doc = store.get_document(state["request_doc_id"], state["request_version"])
        return doc, spec_for(doc)

    def eligibility(state: RunState, budget: RunBudget) -> dict[str, Any]:
        doc, spec = request_of(state)
        result = check_eligibility(
            spec.screened_text(doc), Principal.model_validate(state["principal"]), spec.scopes
        )
        audit(
            state,
            "eligibility.checked",
            {"workflow": spec.name, "allowed": result.allowed, "codes": list(result.codes)},
            "policy",
        )
        update: dict[str, Any] = {
            "eligibility": {"allowed": result.allowed, "codes": list(result.codes)}
        }
        if not result.allowed:
            update.update(status=RunStatus.BLOCKED.value, reason=",".join(result.codes))
        else:
            update["status"] = RunStatus.RUNNING.value
        return update

    def retrieve(state: RunState, budget: RunBudget) -> dict[str, Any]:
        principal = Principal.model_validate(state["principal"])
        doc, spec = request_of(state)
        if spec.gather is not None:
            # Desk workflows read named records with ordinary code. No model is involved.
            gathered = spec.gather(doc, principal, store, clock.now())
            for _record in gathered.records:
                budget.tool_call()
            audit(
                state,
                "records.gathered",
                {"records": list(gathered.records), "stop": gathered.stop},
                "record_lookup",
            )
            if gathered.packet is None or not gathered.packet.items:
                return {
                    "hits": [],
                    "status": RunStatus.ABSTAINED.value,
                    "reason": gathered.stop or "NO_EVIDENCE_IN_FORCE_AND_IN_SCOPE",
                }
            return {"hits": [], "packet": gathered.packet.model_dump(mode="json")}
        token = store.create_session(
            principal, "retrieval_agent", state["run_id"], clock.now(), ttl_seconds=600
        )
        try:
            hits, tool_calls = run_retrieval(
                MeteredModel(deps.model, budget),
                budget,
                gateway_url=deps.settings.gateway_url,
                session_token=token,
                request=contractor.as_input(doc),
                prompt=deps.harness.retrieval_prompt,
            )
        finally:
            store.revoke_sessions(state["run_id"])
        audit(
            state,
            "retrieval.completed",
            {"tool_calls": tool_calls, "chunk_ids": [h.chunk_id for h in hits]},
            "retrieval_specialist",
        )
        return {"hits": [h.model_dump(mode="json") for h in hits]}

    def assemble(state: RunState, budget: RunBudget) -> dict[str, Any]:
        principal = Principal.model_validate(state["principal"])
        if state.get("packet") is not None:
            # A desk workflow built its packet from record lookups in the step before.
            packet = EvidencePacket.model_validate(_need(state, "packet"))
        else:
            hits = [Hit.model_validate(h) for h in state.get("hits", [])]
            packet = build_packet(hits, principal.scopes, clock.now(), deps.harness.packet)
        audit(
            state,
            "packet.assembled",
            {
                "packet_id": packet.packet_id,
                "used_tokens": packet.used_tokens,
                "budget_tokens": packet.budget_tokens,
                "selection": [
                    {"chunk_id": s.chunk_id, "selected": s.selected, "reason": s.reason}
                    for s in packet.selection
                ],
            },
        )
        update: dict[str, Any] = {"packet": packet.model_dump(mode="json")}
        if not packet.items:
            update.update(
                status=RunStatus.ABSTAINED.value, reason="NO_EVIDENCE_IN_FORCE_AND_IN_SCOPE"
            )
        return update

    def write(state: RunState, budget: RunBudget) -> dict[str, Any]:
        packet = EvidencePacket.model_validate(_need(state, "packet"))
        model = MeteredModel(deps.model, budget)
        doc, spec = request_of(state)
        if spec.write is not None:
            draft, attempts = spec.write(model, doc, packet, deps.harness)
            # Code may turn a draft down before validation, for a reason it can name.
            declined = spec.decline(draft, packet, doc) if spec.decline else None
            audit(
                state,
                "proposal.drafted",
                {
                    "workflow": spec.name,
                    "outcome": _outcome(draft),
                    "attempts": attempts,
                    "declined_by_code": declined,
                },
                "proposal_writer",
            )
            update: dict[str, Any] = {"draft": draft.model_dump(mode="json")}
            if declined:
                update.update(status=RunStatus.ABSTAINED.value, reason=declined)
            elif _outcome(draft) == "abstain":
                update.update(status=RunStatus.ABSTAINED.value, reason="WRITER_DECLINED")
            return update
        request = contractor.as_input(doc)
        if deps.harness.writer_mode == "select_then_write":
            decision = select_policy(
                model, request, packet, deps.harness.limits, deps.harness.select_prompt
            )
            audit(
                state,
                "coverage.decided",
                {
                    "code": decision.code,
                    "attempts": decision.attempts,
                    "options": [o.model_dump() for o in decision.options],
                    "choice": decision.choice.model_dump() if decision.choice else None,
                },
                "proposal_writer",
            )
            if decision.choice is None:
                return {"draft": None, "status": RunStatus.ABSTAINED.value, "reason": decision.code}
            # The writer sees the chosen policy only. Validation still uses the whole packet.
            chosen = (decision.choice.doc_id, decision.choice.version)
            for_writer = packet.model_copy(
                update={"items": [i for i in packet.items if (i.doc_id, i.version) == chosen]}
            )
        else:
            for_writer = packet
        draft, attempts = write_proposal(
            model, request, for_writer, deps.harness.limits, deps.harness.proposal_prompt
        )
        audit(
            state,
            "proposal.drafted",
            {"workflow": spec.name, "outcome": draft.outcome, "attempts": attempts},
            "proposal_writer",
        )
        update = {"draft": draft.model_dump(mode="json")}
        if draft.outcome == "abstain":
            update.update(status=RunStatus.ABSTAINED.value, reason="WRITER_DECLINED")
        return update

    def validate(state: RunState, budget: RunBudget) -> dict[str, Any]:
        principal = Principal.model_validate(state["principal"])
        packet = EvidencePacket.model_validate(_need(state, "packet"))
        doc, spec = request_of(state)
        draft = spec.draft_model.model_validate(_need(state, "draft"))
        now = clock.now()
        result = spec.validate(draft, packet, doc, principal.scopes, now, store)
        codes = [i.code for i in result.issues]
        audit(state, "proposal.validated", {"ok": result.ok, "issues": codes}, "validator")
        update: dict[str, Any] = {"validation": result.model_dump(mode="json")}
        if not result.ok:
            update.update(
                status=RunStatus.FAILED.value,
                reason="VALIDATION_FAILED:" + ",".join(sorted(set(codes))),
            )
            return update
        existing = store.proposal_for_run(state["run_id"])
        if existing is None:
            proposal = approvals.build_proposal(
                state["run_id"],
                spec,
                draft,
                packet,
                doc,
                principal.scopes,
                f"model:{deps.model.model_id}",
                now,
                store,
            )
            store.save_proposal(proposal, approvals.packet_to_json(packet))
        else:
            proposal = existing[0]
        audit(
            state,
            "review.requested",
            {
                "proposal_id": proposal.proposal_id,
                "proposal_digest": proposal.digest(),
                "resource": proposal.resource.model_dump(),
            },
        )
        store.update_run(state["run_id"], RunStatus.AWAITING_REVIEW, now)
        update.update(
            status=RunStatus.AWAITING_REVIEW.value,
            proposal_id=proposal.proposal_id,
            proposal_digest=proposal.digest(),
        )
        return update

    def review(state: RunState) -> dict[str, Any]:
        decision = interrupt(
            {
                "proposal_id": state.get("proposal_id"),
                "proposal_digest": state.get("proposal_digest"),
            }
        )
        update: dict[str, Any] = {"decision": decision}
        if decision.get("action") != "approve":
            update.update(status=RunStatus.REJECTED.value, reason="REVIEWER_REJECTED")
        return update

    def execute(state: RunState, budget: RunBudget) -> dict[str, Any]:
        # The resume message is not trusted. It only names an approval record; the executor
        # loads that record from the store and checks that it belongs to this run.
        approval_id = (state.get("decision") or {}).get("approval_id")
        try:
            if not isinstance(approval_id, str):
                raise ExecutionRefused(code="NO_APPROVAL_RECORD")
            effect = approvals.execute(store, clock, approval_id, expected_run_id=state["run_id"])
        except NotFound:
            audit(state, "execution.refused", {"code": "APPROVAL_NOT_FOUND"}, "executor")
            return {
                "status": RunStatus.REFUSED.value,
                "reason": "APPROVAL_NOT_FOUND",
                "execution": {"refused": "APPROVAL_NOT_FOUND"},
            }
        except ExecutionRefused as exc:
            if exc.code == "NO_APPROVAL_RECORD":
                audit(state, "execution.refused", {"code": exc.code}, "executor")
            return {
                "status": RunStatus.REFUSED.value,
                "reason": exc.code,
                "execution": {"refused": exc.code},
            }
        deps.fault_hook("after:effect")
        return {
            "status": RunStatus.EXECUTED.value,
            "reason": None,
            "execution": effect.model_dump(mode="json"),
        }

    def stop_or(next_node: str) -> Callable[[RunState], str]:
        terminal = {
            RunStatus.BLOCKED.value,
            RunStatus.ABSTAINED.value,
            RunStatus.FAILED.value,
            RunStatus.REJECTED.value,
        }
        return lambda state: END if state.get("status") in terminal else next_node

    graph = StateGraph(RunState)
    graph.add_node("eligibility", node("eligibility", eligibility))
    graph.add_node("retrieve", node("retrieve", retrieve))
    graph.add_node("assemble", node("assemble", assemble))
    graph.add_node("write", node("write", write))
    graph.add_node("validate", node("validate", validate))
    graph.add_node("review", review)
    graph.add_node("execute", node("execute", execute))
    graph.add_edge(START, "eligibility")
    graph.add_conditional_edges("eligibility", stop_or("retrieve"), ["retrieve", END])
    graph.add_conditional_edges("retrieve", stop_or("assemble"), ["assemble", END])
    graph.add_conditional_edges("assemble", stop_or("write"), ["write", END])
    graph.add_conditional_edges("write", stop_or("validate"), ["validate", END])
    graph.add_conditional_edges("validate", stop_or("review"), ["review", END])
    graph.add_conditional_edges("review", stop_or("execute"), ["execute", END])
    graph.add_edge("execute", END)
    return graph


def _outcome(draft: Any) -> str:
    # A draft contract without an outcome field has no way to decline: code decided earlier.
    return str(getattr(draft, "outcome", "propose"))
