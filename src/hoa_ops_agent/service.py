"""Application service: the operations the API, the worker, the CLI and the evaluation code share."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from contextlib import ExitStack
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from langgraph.types import Command

from . import approvals
from .agents.supervisor import Deps, build_graph
from .clock import Clock, make_clock
from .config import Settings
from .domain import Document, EvidencePacket, Hit, Principal, RepairRequest, RunStatus, Strict
from .errors import AccessDenied, InvalidRequest, NotFound, TransientFailure
from .harness import HarnessConfig, harness_for
from .models import make_model
from .models.base import ModelAdapter
from .retrieval.dense import Embedder, make_embedder
from .retrieval.index import CorpusIndex, SearchConfig
from .retrieval.packet import in_force
from .retrieval.rerank import Reranker, make_reranker
from .store import Store, new_id
from .synth.generator import load_corpus
from .telemetry import current_traceparent, span, trace_id_of
from .workflows import spec_for, spec_for_input

if TYPE_CHECKING:
    from langchain_core.runnables import RunnableConfig

MAX_JOB_ATTEMPTS = 3
TERMINAL = {
    s.value
    for s in (
        RunStatus.BLOCKED,
        RunStatus.ABSTAINED,
        RunStatus.FAILED,
        RunStatus.REJECTED,
        RunStatus.EXECUTED,
        RunStatus.REFUSED,
    )
}


class IndexProvider:
    """Keeps the in-memory index in step with the policy documents in the store."""

    def __init__(
        self,
        store: Store,
        harness: HarnessConfig,
        embedder: Embedder | None,
        reranker: Reranker | None,
    ) -> None:
        self.store, self.harness, self.embedder, self.reranker = store, harness, embedder, reranker
        self._revision = -1
        self._index: CorpusIndex | None = None

    def get(self) -> CorpusIndex:
        revision = self.store.corpus_revision()
        if self._index is None or revision != self._revision:
            self._index = CorpusIndex(
                self.store.list_documents("policy"),
                self.harness.chunking,
                self.embedder,
                self.reranker,
            )
            self._revision = revision
        return self._index

    def search(self, query: str, scopes: list[str], k: int) -> list[Hit]:
        return self.get().search(
            query,
            scopes,
            k,
            SearchConfig(mode=self.harness.retrieval_mode, expand_docs=self.harness.expand_docs),
        )


def make_checkpointer(database_url: str, stack: ExitStack) -> Any:
    if database_url.startswith("sqlite"):
        from langgraph.checkpoint.sqlite import SqliteSaver

        path = database_url.split("///", 1)[1]
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path, check_same_thread=False, timeout=15)
        stack.callback(conn.close)
        saver = SqliteSaver(conn)
        saver.setup()
        return saver
    from langgraph.checkpoint.postgres import PostgresSaver

    conninfo = database_url.replace("postgresql+psycopg://", "postgresql://")
    saver = stack.enter_context(PostgresSaver.from_conn_string(conninfo))
    saver.setup()
    return saver


class AgentService:
    def __init__(
        self,
        settings: Settings,
        *,
        store: Store | None = None,
        clock: Clock | None = None,
        model: ModelAdapter | None = None,
        harness: HarnessConfig | None = None,
        embedder: Embedder | None = None,
        reranker: Reranker | None = None,
        fault_hook: Callable[[str], None] | None = None,
    ) -> None:
        self.settings = settings
        self.store = store or Store(settings.database_url)
        self.store.create_all()
        self.clock = clock or make_clock(settings.clock, self.store)
        self.harness = harness or harness_for(settings.profile, settings.retrieval_mode)
        self.model = model or make_model(settings)
        if embedder is None and self.harness.retrieval_mode != "lexical":
            embedder = make_embedder(settings.embedder, settings.model_dir)
        if reranker is None and self.harness.retrieval_mode == "hybrid_rerank":
            reranker = make_reranker(
                settings.reranker if settings.reranker != "none" else "overlap", settings.model_dir
            )
        self.index = IndexProvider(self.store, self.harness, embedder, reranker)
        self._stack = ExitStack()
        self.deps = Deps(
            store=self.store,
            clock=self.clock,
            settings=settings,
            model=self.model,
            harness=self.harness,
        )
        if fault_hook is not None:
            self.deps.fault_hook = fault_hook
        self.graph = build_graph(self.deps).compile(
            checkpointer=make_checkpointer(settings.database_url, self._stack)
        )
        self.manifest = self.harness.manifest(
            self.model.model_id,
            embedder.name if embedder else "none",
            reranker.name if reranker else "none",
        )

    def close(self) -> None:
        self._stack.close()
        self.store.close()

    # -- seeding -----------------------------------------------------------
    def seed_corpus(self, corpus_path: Path, records_path: Path | None = None) -> int:
        """Load the synthetic policies and desk records if the store has none yet.

        The records file sits next to the corpus file unless another path is given.
        """
        if self.store.list_documents("policy"):
            return 0
        docs = load_corpus(corpus_path)
        records = records_path or corpus_path.with_name("records.jsonl")
        if records.exists():
            docs += load_corpus(records)
        for doc in docs:
            self.store.put_document(doc)
        return len(docs)

    # -- requests and runs -------------------------------------------------
    def submit(self, request: Strict, principal: Principal) -> str:
        """Store a request for any workflow and start a run on it.

        The workflow is decided by the type of ``request``: a repair request, a budget
        question, a grant section request or an inbound email.
        """
        spec = spec_for_input(request)
        parts = spec.make_request(request, principal)
        doc = Document(
            doc_id=new_id("REQ").replace("_", "-").upper(),
            version=1,
            kind="request",
            scope=parts.scope,
            title=parts.title,
            body=parts.body,
            meta={**parts.meta, "workflow": spec.name, "requester": principal.principal_id},
            created_at=self.clock.now(),
        )
        self.store.put_document(doc)
        return self.start_run(doc.doc_id, principal)

    def start_run(self, request_doc_id: str, principal: Principal) -> str:
        """Start a run against the current version of a request. Also used for a fresh review."""
        now = self.clock.now()
        doc = self.store.get_document(request_doc_id)
        if doc.kind != "request":
            raise InvalidRequest(code="NOT_A_REQUEST")
        run_id = new_id("run")
        with span("run.submit", **{"run.id": run_id}):
            traceparent = current_traceparent()
            self.store.create_run(run_id, doc.doc_id, principal, self.manifest, traceparent, now)
            self.store.audit(
                "request.submitted",
                actor=principal.principal_id,
                now=now,
                run_id=run_id,
                trace_id=trace_id_of(traceparent),
                detail={
                    "workflow": spec_for(doc).name,
                    "request": doc.ref().model_dump(),
                    "scopes": principal.scopes,
                },
            )
            self.store.enqueue(run_id, "start", {"request_version": doc.version}, now)
        return run_id

    def decide(
        self,
        run_id: str,
        reviewer: Principal,
        action: Literal["approve", "reject"],
        proposal_digest: str,
    ) -> str:
        approval = approvals.record_decision(
            self.store,
            self.clock,
            run_id=run_id,
            reviewer=reviewer,
            action=action,
            proposal_digest=proposal_digest,
            ttl_seconds=self.settings.approval_ttl_seconds,
        )
        self.store.enqueue(
            run_id,
            "resume",
            {"approval_id": approval.approval_id, "action": action},
            self.clock.now(),
        )
        return approval.approval_id

    def edit_request(self, doc_id: str, summary: str, actor: Principal) -> Document:
        RepairRequest(summary=summary, site="unchanged")  # same length rules as a new request
        # Only the requester writes request text. If a reviewer or an operator could, they
        # could edit a request and then approve the proposal made from their own words.
        if self.store.get_document(doc_id).meta.get("requester") != actor.principal_id:
            raise AccessDenied(code="ONLY_THE_REQUESTER_MAY_EDIT")
        return approvals.edit_request(self.store, self.clock, doc_id, summary, actor.principal_id)

    def supersede_policy(self, doc_id: str, actor: Principal) -> Document:
        """Demo operation: publish a new version of a policy so that evidence changes."""
        if "operator" not in actor.roles:
            raise InvalidRequest(code="OPERATOR_ROLE_REQUIRED")
        now = self.clock.now()
        latest = self.store.get_document(doc_id)
        if latest.kind != "policy":
            raise InvalidRequest(code="NOT_A_POLICY")
        versions = [self.store.get_document(doc_id, v) for v in range(1, latest.version + 1)]
        current = next(
            (d for d in reversed(versions) if in_force(d.valid_from, d.valid_to, now) is None), None
        )
        if current is None:
            raise InvalidRequest(code="POLICY_NOT_IN_FORCE")
        new_version = latest.version + 1
        old_queue = str(current.meta.get("queue", ""))
        if not old_queue:
            raise InvalidRequest(code="POLICY_HAS_NO_QUEUE")
        new_queue = f"{old_queue}-rev{new_version}"
        body = current.body.replace(
            f"version {current.version}.", f"version {new_version}."
        ).replace(old_queue, new_queue)
        # Every version that is in force, or scheduled to be, ends now.
        for doc in versions:
            if doc.valid_to is None or doc.valid_to > now:
                self.store.close_validity(doc_id, doc.version, now)
        updated = current.model_copy(
            update={
                "version": new_version,
                "body": body,
                "valid_from": now,
                "valid_to": None,
                "created_at": now,
                "meta": {**current.meta, "queue": new_queue, "role": "current"},
            }
        )
        self.store.put_document(updated)
        self.store.audit(
            "policy.superseded",
            actor=actor.principal_id,
            now=now,
            detail={"doc_id": doc_id, "old_version": current.version, "new_version": new_version},
        )
        return updated

    # -- job processing ----------------------------------------------------
    def process(self, job: dict[str, Any]) -> str:
        """Run or continue one run. Safe to call again for the same job after a crash."""
        run_id = job["run_id"]
        run = self.store.get_run(run_id)
        config: RunnableConfig = {"configurable": {"thread_id": run_id}}
        with span(
            "run.process",
            traceparent=run["traceparent"],
            **{"run.id": run_id, "job.kind": job["kind"], "job.attempt": job.get("attempts", 1)},
        ):
            snapshot = self.graph.get_state(config)
            has_checkpoint = bool(snapshot.values)
            waiting = bool(snapshot.next) and any(t.interrupts for t in snapshot.tasks)
            if job["kind"] == "start" and not has_checkpoint:
                initial = {
                    "run_id": run_id,
                    "request_doc_id": run["request_doc_id"],
                    "request_version": job["payload"]["request_version"],
                    "principal": run["principal"],
                    "status": RunStatus.RUNNING.value,
                }
                self.store.update_run(run_id, RunStatus.RUNNING, self.clock.now())
                self.graph.invoke(initial, config)
            elif job["kind"] == "resume" and waiting:
                self.graph.invoke(Command(resume=job["payload"]), config)
            elif snapshot.next and not waiting:
                # A previous worker stopped part-way. Continue from the last checkpoint.
                self.graph.invoke(None, config)
            final = self.graph.get_state(config)
            values = final.values
            status = values.get("status", RunStatus.RUNNING.value)
            paused = bool(final.next) and any(t.interrupts for t in final.tasks)
            if paused:
                status = RunStatus.AWAITING_REVIEW.value
            outcome = {
                "reason": values.get("reason"),
                "eligibility": values.get("eligibility"),
                "validation": values.get("validation"),
                "proposal_id": values.get("proposal_id"),
                "execution": values.get("execution"),
                "usage": values.get("usage"),
                "abstain_reason": (values.get("draft") or {}).get("abstain_reason"),
            }
            self.store.update_run(run_id, RunStatus(status), self.clock.now(), outcome)
            if status in TERMINAL:
                self.store.audit(
                    "run.finished",
                    actor="supervisor",
                    now=self.clock.now(),
                    run_id=run_id,
                    trace_id=trace_id_of(run["traceparent"]),
                    detail={"status": status, "reason": values.get("reason")},
                )
            return status

    def work_once(self, worker_id: str = "worker-1") -> bool:
        """Lease and process one job. Returns False when there was nothing to do."""
        job = self.store.lease_job(worker_id, self.clock.now())
        if job is None:
            return False
        try:
            self.process(job)
        except (InvalidRequest, NotFound) as exc:
            self.store.finish_job(job["job_id"], "failed", exc.code)
            self.store.update_run(
                job["run_id"], RunStatus.FAILED, self.clock.now(), {"reason": exc.code}
            )
            return True
        except Exception as exc:
            # A failure nobody planned for is retried like a transient one and has the same
            # cap, so a job can never be leased again and again without end. Only the class
            # name is kept: an error message can quote a prompt.
            code = (
                exc.code
                if isinstance(exc, TransientFailure)
                else f"UNEXPECTED_ERROR:{type(exc).__name__}"
            )
            if job["attempts"] >= MAX_JOB_ATTEMPTS:
                self.store.finish_job(job["job_id"], "failed", code)
                self.store.update_run(
                    job["run_id"],
                    RunStatus.FAILED,
                    self.clock.now(),
                    {"reason": f"RETRIES_EXHAUSTED:{code}"},
                )
                self.store.audit(
                    "run.failed",
                    actor=worker_id,
                    now=self.clock.now(),
                    run_id=job["run_id"],
                    detail={"code": code, "attempts": job["attempts"]},
                )
            else:
                self.store.requeue_job(job["job_id"], code)
            return True
        self.store.finish_job(job["job_id"], "done")
        return True

    def drain(self, worker_id: str = "worker-1", max_jobs: int = 100) -> int:
        done = 0
        while done < max_jobs and self.work_once(worker_id):
            done += 1
        return done

    # -- read side ---------------------------------------------------------
    def can_view(self, run: dict[str, Any], viewer: Principal) -> bool:
        """Who may read a run: its requester, an operator, or someone who could approve it.

        Someone who could approve it holds the approver role of the run's workflow and
        the scope of the request.
        """
        if viewer.principal_id == run["principal"]["principal_id"] or "operator" in viewer.roles:
            return True
        doc = self.store.get_document(run["request_doc_id"])
        spec = spec_for(doc)
        if spec.approver_role not in viewer.roles:
            return False
        # A repair request carries the requester's first scope; desk requests carry a fixed one.
        return doc.scope in viewer.scopes

    def list_runs(self, viewer: Principal, limit: int = 50) -> list[dict[str, Any]]:
        out = []
        for row in self.store.list_runs(limit=limit * 4):
            run = self.store.get_run(row["run_id"])
            if self.can_view(run, viewer):
                doc = self.store.get_document(run["request_doc_id"])
                out.append({**row, "workflow": spec_for(doc).name, "title": doc.title})
            if len(out) >= limit:
                break
        return out

    def audit_for(self, run_id: str | None, viewer: Principal) -> list[dict[str, Any]]:
        """Audit events for one run the viewer may read. The whole log is for operators."""
        if run_id is None:
            if "operator" not in viewer.roles:
                raise AccessDenied(code="NOT_ALLOWED")
        elif not self.can_view(self.store.get_run(run_id), viewer):
            raise AccessDenied(code="NOT_ALLOWED")
        return [e.model_dump(mode="json") for e in self.store.list_audit(run_id)]

    def view(self, run_id: str, viewer: Principal) -> dict[str, Any]:
        """Everything the review screen shows for one run."""
        run = self.store.get_run(run_id)
        if not self.can_view(run, viewer):
            raise AccessDenied(code="NOT_ALLOWED")
        request_doc = self.store.get_document(run["request_doc_id"])
        spec = spec_for(request_doc)
        out: dict[str, Any] = {
            "run_id": run_id,
            "workflow": spec.name,
            "action": spec.action,
            "approver_role": spec.approver_role,
            "status": run["status"],
            "outcome": run["outcome"],
            "trace_id": trace_id_of(run["traceparent"]),
            "harness": run["harness"],
            "request": {
                "doc_id": request_doc.doc_id,
                "current_version": request_doc.version,
                "title": request_doc.title,
                "summary": request_doc.body,
                "meta": request_doc.meta,
            },
            "proposal": None,
            "audit": [e.model_dump(mode="json") for e in self.store.list_audit(run_id)],
        }
        found = self.store.proposal_for_run(run_id)
        if found is not None:
            proposal, packet_json = found
            packet = EvidencePacket.model_validate_json(packet_json)
            visible = [i for i in packet.items if i.scope in viewer.scopes]
            own = viewer.principal_id == run["principal"]["principal_id"]
            if not (own or "operator" in viewer.roles) and any(
                self.store.get_document(ref.doc_id, ref.version).scope not in viewer.scopes
                for ref in proposal.evidence
            ):
                # The claims and the proposed values restate the cited documents. A reviewer
                # who may not read those documents may not read the restatement either, and
                # could not approve the proposal in any case.
                out["proposal"] = {"withheld": True, "reason": "REVIEWER_SCOPE_REQUIRED"}
                return out
            out["proposal"] = {
                **proposal.model_dump(mode="json"),
                "digest": proposal.digest(),
                "diff": approvals.preview_diff(proposal, self.store).model_dump(mode="json"),
                "stale": self.store.current_version(proposal.resource.doc_id)
                != proposal.resource.version,
                # ``evidence`` lists the document versions; ``evidence_items`` is the text shown.
                "evidence_items": [i.model_dump(mode="json") for i in visible],
                "evidence_withheld": len(packet.items) - len(visible),
                "selection": [s.model_dump(mode="json") for s in packet.selection],
                "approvals": [
                    a.model_dump(mode="json")
                    for a in self.store.approvals_for_proposal(proposal.proposal_id)
                ],
            }
        return out
