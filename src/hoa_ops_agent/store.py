"""Durable state: documents, runs, jobs, proposals, approvals, effects and the audit trail.

The same code runs on SQLite (single process demo and tests) and on Postgres
(the compose stack, where the API, worker and gateway are separate processes).
Timestamps are stored as ISO-8601 UTC strings and JSON as text so both
backends behave the same way.

The audit trail stores identifiers, versions and reason codes. It never stores
document bodies, request text, prompts or model output.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy import event as sa_event
from sqlalchemy.exc import IntegrityError

from .domain import Approval, AuditEvent, DocRef, Document, Effect, Principal, Proposal, RunStatus
from .errors import ExecutionRefused, NotFound

metadata = sa.MetaData()

documents = sa.Table(
    "documents",
    metadata,
    sa.Column("doc_id", sa.String(40), primary_key=True),
    sa.Column("version", sa.Integer, primary_key=True),
    sa.Column("kind", sa.String(16), nullable=False),
    sa.Column("scope", sa.String(40), nullable=False),
    sa.Column("title", sa.Text, nullable=False),
    sa.Column("body", sa.Text, nullable=False),
    sa.Column("valid_from", sa.String(40)),
    sa.Column("valid_to", sa.String(40)),
    sa.Column("meta", sa.Text, nullable=False, default="{}"),
    sa.Column("created_at", sa.String(40), nullable=False),
)

kv = sa.Table(
    "kv",
    metadata,
    sa.Column("key", sa.String(60), primary_key=True),
    sa.Column("value", sa.Text, nullable=False),
)

sessions = sa.Table(
    "sessions",
    metadata,
    sa.Column("token_hash", sa.String(64), primary_key=True),
    sa.Column("principal_id", sa.String(80), nullable=False),
    sa.Column("scopes", sa.Text, nullable=False),
    sa.Column("role", sa.String(40), nullable=False),
    sa.Column("run_id", sa.String(40)),
    sa.Column("expires_at", sa.String(40), nullable=False),
)

runs = sa.Table(
    "runs",
    metadata,
    sa.Column("run_id", sa.String(40), primary_key=True),
    sa.Column("request_doc_id", sa.String(40), nullable=False),
    sa.Column("principal", sa.Text, nullable=False),
    sa.Column("status", sa.String(24), nullable=False),
    sa.Column("traceparent", sa.String(80)),
    sa.Column("harness", sa.Text, nullable=False, default="{}"),
    sa.Column("outcome", sa.Text, nullable=False, default="{}"),
    sa.Column("created_at", sa.String(40), nullable=False),
    sa.Column("updated_at", sa.String(40), nullable=False),
)

jobs = sa.Table(
    "jobs",
    metadata,
    sa.Column("job_id", sa.String(40), primary_key=True),
    sa.Column("run_id", sa.String(40), nullable=False),
    sa.Column("kind", sa.String(16), nullable=False),  # start | resume
    sa.Column("payload", sa.Text, nullable=False, default="{}"),
    sa.Column("state", sa.String(16), nullable=False),  # queued | leased | done | failed
    sa.Column("attempts", sa.Integer, nullable=False, default=0),
    sa.Column("leased_by", sa.String(60)),
    sa.Column("lease_until", sa.String(40)),
    sa.Column("last_error", sa.String(80)),
    sa.Column("created_at", sa.String(40), nullable=False),
)

proposals = sa.Table(
    "proposals",
    metadata,
    sa.Column("proposal_id", sa.String(40), primary_key=True),
    sa.Column("run_id", sa.String(40), nullable=False, index=True),
    sa.Column("digest", sa.String(64), nullable=False),
    sa.Column("resource_doc_id", sa.String(40), nullable=False),
    sa.Column("resource_version", sa.Integer, nullable=False),
    sa.Column("payload", sa.Text, nullable=False),
    sa.Column("packet", sa.Text, nullable=False),
    sa.Column("created_at", sa.String(40), nullable=False),
)

approvals = sa.Table(
    "approvals",
    metadata,
    sa.Column("approval_id", sa.String(40), primary_key=True),
    sa.Column("proposal_id", sa.String(40), nullable=False, index=True),
    sa.Column("proposal_digest", sa.String(64), nullable=False),
    sa.Column("run_id", sa.String(40), nullable=False),
    sa.Column("reviewer", sa.String(80), nullable=False),
    sa.Column("action", sa.String(16), nullable=False),
    sa.Column("resource_doc_id", sa.String(40), nullable=False),
    sa.Column("resource_version", sa.Integer, nullable=False),
    sa.Column("expires_at", sa.String(40), nullable=False),
    sa.Column("created_at", sa.String(40), nullable=False),
    sa.Column("state", sa.String(16), nullable=False),
)

effects = sa.Table(
    "effects",
    metadata,
    sa.Column("effect_key", sa.String(64), primary_key=True),
    sa.Column("run_id", sa.String(40), nullable=False),
    sa.Column("approval_id", sa.String(40), nullable=False),
    sa.Column("resource_doc_id", sa.String(40), nullable=False),
    sa.Column("from_version", sa.Integer, nullable=False),
    sa.Column("to_version", sa.Integer, nullable=False),
    sa.Column("applied_at", sa.String(40), nullable=False),
)

audit = sa.Table(
    "audit",
    metadata,
    sa.Column("seq", sa.Integer, primary_key=True, autoincrement=True),
    sa.Column("ts", sa.String(40), nullable=False),
    sa.Column("run_id", sa.String(40), index=True),
    sa.Column("trace_id", sa.String(40)),
    sa.Column("actor", sa.String(80), nullable=False),
    sa.Column("event", sa.String(60), nullable=False),
    sa.Column("detail", sa.Text, nullable=False),
)


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:16]}"


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _dt(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _row_to_doc(row: Any) -> Document:
    created = _dt(row.created_at)
    assert created is not None
    return Document(
        doc_id=row.doc_id,
        version=row.version,
        kind=row.kind,
        scope=row.scope,
        title=row.title,
        body=row.body,
        valid_from=_dt(row.valid_from),
        valid_to=_dt(row.valid_to),
        meta=json.loads(row.meta),
        created_at=created,
    )


def _row_to_approval(row: Any) -> Approval:
    expires, created = _dt(row.expires_at), _dt(row.created_at)
    assert expires is not None and created is not None
    return Approval(
        approval_id=row.approval_id,
        proposal_id=row.proposal_id,
        proposal_digest=row.proposal_digest,
        run_id=row.run_id,
        reviewer=row.reviewer,
        action=row.action,
        resource=DocRef(doc_id=row.resource_doc_id, version=row.resource_version),
        expires_at=expires,
        created_at=created,
        state=row.state,
    )


def make_engine(database_url: str) -> sa.Engine:
    if database_url.startswith("sqlite"):
        engine = sa.create_engine(
            database_url, connect_args={"check_same_thread": False, "timeout": 15}
        )

        @sa_event.listens_for(engine, "connect")
        def _pragmas(dbapi_conn: Any, _record: Any) -> None:
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA synchronous=NORMAL")
            cur.execute("PRAGMA busy_timeout=15000")
            cur.close()

        return engine
    return sa.create_engine(database_url, pool_pre_ping=True)


class Store:
    def __init__(self, database_url: str) -> None:
        self.database_url = database_url
        self.engine = make_engine(database_url)

    # -- lifecycle ---------------------------------------------------------
    def create_all(self) -> None:
        metadata.create_all(self.engine)

    def ping(self) -> bool:
        with self.engine.connect() as conn:
            conn.execute(sa.text("SELECT 1"))
        return True

    def close(self) -> None:
        self.engine.dispose()

    # -- documents ---------------------------------------------------------
    def put_document(self, doc: Document) -> None:
        with self.engine.begin() as conn:
            conn.execute(
                documents.insert().values(
                    doc_id=doc.doc_id,
                    version=doc.version,
                    kind=doc.kind,
                    scope=doc.scope,
                    title=doc.title,
                    body=doc.body,
                    valid_from=_iso(doc.valid_from),
                    valid_to=_iso(doc.valid_to),
                    meta=json.dumps(doc.meta, sort_keys=True),
                    created_at=_iso(doc.created_at),
                )
            )
            if doc.kind == "policy":
                self._bump_corpus_revision(conn)

    def current_version(self, doc_id: str) -> int:
        with self.engine.connect() as conn:
            version = conn.execute(
                sa.select(sa.func.max(documents.c.version)).where(documents.c.doc_id == doc_id)
            ).scalar()
        if version is None:
            raise NotFound(f"document {doc_id} not found")
        return int(version)

    def get_document(self, doc_id: str, version: int | None = None) -> Document:
        if version is None:
            version = self.current_version(doc_id)
        with self.engine.connect() as conn:
            row = conn.execute(
                documents.select().where(
                    documents.c.doc_id == doc_id, documents.c.version == version
                )
            ).first()
        if row is None:
            raise NotFound(f"document {doc_id} v{version} not found")
        return _row_to_doc(row)

    def list_documents(self, kind: str) -> list[Document]:
        with self.engine.connect() as conn:
            rows = conn.execute(
                documents.select()
                .where(documents.c.kind == kind)
                .order_by(documents.c.doc_id, documents.c.version)
            ).all()
        return [_row_to_doc(r) for r in rows]

    def add_version(self, doc_id: str, now: datetime, **changes: Any) -> Document:
        """Write a new version of a document. Used for edits and for policy updates."""
        current = self.get_document(doc_id)
        updated = current.model_copy(
            update={**changes, "version": current.version + 1, "created_at": now}
        )
        self.put_document(updated)
        return updated

    def close_validity(self, doc_id: str, version: int, valid_to: datetime) -> None:
        """End the period in which a policy version is in force."""
        with self.engine.begin() as conn:
            conn.execute(
                documents.update()
                .where(documents.c.doc_id == doc_id, documents.c.version == version)
                .values(valid_to=_iso(valid_to))
            )
            self._bump_corpus_revision(conn)

    def shared_value(self, key: str, default: str) -> str:
        """Return the stored value for ``key``, storing ``default`` first if there is none.

        Safe when several processes start at once: one insert wins and all of them read it.
        """
        try:
            with self.engine.begin() as conn:
                conn.execute(kv.insert().values(key=key, value=default))
        except IntegrityError:
            pass
        with self.engine.connect() as conn:
            return str(conn.execute(sa.select(kv.c.value).where(kv.c.key == key)).scalar_one())

    def corpus_revision(self) -> int:
        with self.engine.connect() as conn:
            value = conn.execute(
                sa.select(kv.c.value).where(kv.c.key == "corpus_revision")
            ).scalar()
        return int(value) if value else 0

    def _bump_corpus_revision(self, conn: sa.Connection) -> None:
        value = conn.execute(sa.select(kv.c.value).where(kv.c.key == "corpus_revision")).scalar()
        if value is None:
            conn.execute(kv.insert().values(key="corpus_revision", value="1"))
        else:
            conn.execute(
                kv.update().where(kv.c.key == "corpus_revision").values(value=str(int(value) + 1))
            )

    # -- gateway sessions --------------------------------------------------
    def create_session(
        self,
        principal: Principal,
        role: str,
        run_id: str | None,
        now: datetime,
        ttl_seconds: int = 900,
    ) -> str:
        token = secrets.token_urlsafe(32)
        with self.engine.begin() as conn:
            conn.execute(
                sessions.insert().values(
                    token_hash=hashlib.sha256(token.encode()).hexdigest(),
                    principal_id=principal.principal_id,
                    scopes=json.dumps(principal.scopes),
                    role=role,
                    run_id=run_id,
                    expires_at=_iso(now + timedelta(seconds=ttl_seconds)),
                )
            )
        return token

    def resolve_session(
        self, token: str, now: datetime
    ) -> tuple[Principal, str, str | None] | None:
        with self.engine.connect() as conn:
            row = conn.execute(
                sessions.select().where(
                    sessions.c.token_hash == hashlib.sha256(token.encode()).hexdigest()
                )
            ).first()
        if row is None:
            return None
        expires = _dt(row.expires_at)
        if expires is None or expires <= now:
            return None
        principal = Principal(principal_id=row.principal_id, scopes=json.loads(row.scopes))
        return principal, row.role, row.run_id

    def revoke_sessions(self, run_id: str) -> None:
        with self.engine.begin() as conn:
            conn.execute(sessions.delete().where(sessions.c.run_id == run_id))

    # -- runs --------------------------------------------------------------
    def create_run(
        self,
        run_id: str,
        request_doc_id: str,
        principal: Principal,
        harness: dict[str, Any],
        traceparent: str | None,
        now: datetime,
    ) -> None:
        with self.engine.begin() as conn:
            conn.execute(
                runs.insert().values(
                    run_id=run_id,
                    request_doc_id=request_doc_id,
                    principal=principal.model_dump_json(),
                    status=RunStatus.QUEUED.value,
                    traceparent=traceparent,
                    harness=json.dumps(harness, sort_keys=True),
                    outcome="{}",
                    created_at=_iso(now),
                    updated_at=_iso(now),
                )
            )

    def get_run(self, run_id: str) -> dict[str, Any]:
        with self.engine.connect() as conn:
            row = conn.execute(runs.select().where(runs.c.run_id == run_id)).first()
        if row is None:
            raise NotFound(f"run {run_id} not found")
        return {
            "run_id": row.run_id,
            "request_doc_id": row.request_doc_id,
            "principal": json.loads(row.principal),
            "status": row.status,
            "traceparent": row.traceparent,
            "harness": json.loads(row.harness),
            "outcome": json.loads(row.outcome),
            "created_at": row.created_at,
            "updated_at": row.updated_at,
        }

    def list_runs(self, limit: int = 50) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            rows = conn.execute(
                sa.select(runs.c.run_id, runs.c.request_doc_id, runs.c.status, runs.c.created_at)
                .order_by(runs.c.created_at.desc())
                .limit(limit)
            ).all()
        return [dict(r._mapping) for r in rows]

    def update_run(
        self, run_id: str, status: RunStatus, now: datetime, outcome: dict[str, Any] | None = None
    ) -> None:
        values: dict[str, Any] = {"status": status.value, "updated_at": _iso(now)}
        if outcome is not None:
            values["outcome"] = json.dumps(outcome, sort_keys=True)
        with self.engine.begin() as conn:
            conn.execute(runs.update().where(runs.c.run_id == run_id).values(**values))

    # -- jobs --------------------------------------------------------------
    def enqueue(self, run_id: str, kind: str, payload: dict[str, Any], now: datetime) -> str:
        job_id = new_id("job")
        with self.engine.begin() as conn:
            conn.execute(
                jobs.insert().values(
                    job_id=job_id,
                    run_id=run_id,
                    kind=kind,
                    payload=json.dumps(payload),
                    state="queued",
                    attempts=0,
                    created_at=_iso(now),
                )
            )
        return job_id

    def lease_job(
        self, worker_id: str, now: datetime, lease_seconds: int = 60
    ) -> dict[str, Any] | None:
        """Take one runnable job. A job whose lease ran out is runnable again.

        The conditional update makes the claim safe when several workers poll.
        """
        now_iso = _iso(now)
        with self.engine.begin() as conn:
            candidates = conn.execute(
                sa.select(jobs.c.job_id, jobs.c.state, jobs.c.lease_until)
                .where(
                    sa.or_(
                        jobs.c.state == "queued",
                        sa.and_(jobs.c.state == "leased", jobs.c.lease_until < now_iso),
                    )
                )
                .order_by(jobs.c.created_at)
                .limit(5)
            ).all()
            for cand in candidates:
                claimed = conn.execute(
                    jobs.update()
                    .where(
                        jobs.c.job_id == cand.job_id,
                        jobs.c.state == cand.state,
                        sa.or_(
                            jobs.c.lease_until == cand.lease_until, jobs.c.lease_until.is_(None)
                        ),
                    )
                    .values(
                        state="leased",
                        leased_by=worker_id,
                        lease_until=_iso(now + timedelta(seconds=lease_seconds)),
                        attempts=jobs.c.attempts + 1,
                    )
                )
                if claimed.rowcount == 1:
                    row = conn.execute(jobs.select().where(jobs.c.job_id == cand.job_id)).first()
                    assert row is not None
                    return {
                        "job_id": row.job_id,
                        "run_id": row.run_id,
                        "kind": row.kind,
                        "payload": json.loads(row.payload),
                        "attempts": row.attempts,
                    }
        return None

    def finish_job(self, job_id: str, state: str, error_code: str | None = None) -> None:
        with self.engine.begin() as conn:
            conn.execute(
                jobs.update()
                .where(jobs.c.job_id == job_id)
                .values(state=state, last_error=error_code, lease_until=None)
            )

    def requeue_job(self, job_id: str, error_code: str) -> None:
        with self.engine.begin() as conn:
            conn.execute(
                jobs.update()
                .where(jobs.c.job_id == job_id)
                .values(state="queued", last_error=error_code, lease_until=None)
            )

    def job_counts(self) -> dict[str, int]:
        with self.engine.connect() as conn:
            rows = conn.execute(
                sa.select(jobs.c.state, sa.func.count()).group_by(jobs.c.state)
            ).all()
        return {state: int(count) for state, count in rows}

    # -- proposals ---------------------------------------------------------
    def save_proposal(self, proposal: Proposal, packet_json: str) -> None:
        with self.engine.begin() as conn:
            conn.execute(
                proposals.insert().values(
                    proposal_id=proposal.proposal_id,
                    run_id=proposal.run_id,
                    digest=proposal.digest(),
                    resource_doc_id=proposal.resource.doc_id,
                    resource_version=proposal.resource.version,
                    payload=proposal.model_dump_json(),
                    packet=packet_json,
                    created_at=_iso(proposal.created_at),
                )
            )

    def get_proposal(self, proposal_id: str) -> Proposal:
        with self.engine.connect() as conn:
            row = conn.execute(
                proposals.select().where(proposals.c.proposal_id == proposal_id)
            ).first()
        if row is None:
            raise NotFound(f"proposal {proposal_id} not found")
        return Proposal.model_validate_json(row.payload)

    def proposal_for_run(self, run_id: str) -> tuple[Proposal, str] | None:
        with self.engine.connect() as conn:
            row = conn.execute(
                proposals.select()
                .where(proposals.c.run_id == run_id)
                .order_by(proposals.c.created_at.desc())
            ).first()
        if row is None:
            return None
        return Proposal.model_validate_json(row.payload), row.packet

    # -- approvals ---------------------------------------------------------
    def save_approval(self, approval: Approval) -> None:
        with self.engine.begin() as conn:
            conn.execute(
                approvals.insert().values(
                    approval_id=approval.approval_id,
                    proposal_id=approval.proposal_id,
                    proposal_digest=approval.proposal_digest,
                    run_id=approval.run_id,
                    reviewer=approval.reviewer,
                    action=approval.action,
                    resource_doc_id=approval.resource.doc_id,
                    resource_version=approval.resource.version,
                    expires_at=_iso(approval.expires_at),
                    created_at=_iso(approval.created_at),
                    state=approval.state,
                )
            )

    def get_approval(self, approval_id: str) -> Approval:
        with self.engine.connect() as conn:
            row = conn.execute(
                approvals.select().where(approvals.c.approval_id == approval_id)
            ).first()
        if row is None:
            raise NotFound(f"approval {approval_id} not found")
        return _row_to_approval(row)

    def approvals_for_proposal(self, proposal_id: str) -> list[Approval]:
        with self.engine.connect() as conn:
            rows = conn.execute(
                approvals.select()
                .where(approvals.c.proposal_id == proposal_id)
                .order_by(approvals.c.created_at)
            ).all()
        return [_row_to_approval(r) for r in rows]

    def invalidate_approvals_for_resource(self, doc_id: str) -> list[str]:
        """Mark every active approval bound to this resource as invalidated."""
        with self.engine.begin() as conn:
            ids = [
                r.approval_id
                for r in conn.execute(
                    sa.select(approvals.c.approval_id).where(
                        approvals.c.resource_doc_id == doc_id, approvals.c.state == "active"
                    )
                ).all()
            ]
            if ids:
                conn.execute(
                    approvals.update()
                    .where(approvals.c.approval_id.in_(ids))
                    .values(state="invalidated")
                )
        return ids

    # -- effects -----------------------------------------------------------
    def get_effect(self, effect_key: str) -> Effect | None:
        with self.engine.connect() as conn:
            row = conn.execute(effects.select().where(effects.c.effect_key == effect_key)).first()
        if row is None:
            return None
        applied = _dt(row.applied_at)
        assert applied is not None
        return Effect(
            effect_key=row.effect_key,
            run_id=row.run_id,
            approval_id=row.approval_id,
            resource_doc_id=row.resource_doc_id,
            from_version=row.from_version,
            to_version=row.to_version,
            applied_at=applied,
        )

    def apply_effect(
        self,
        *,
        effect_key: str,
        run_id: str,
        approval_id: str,
        doc_id: str,
        from_version: int,
        meta_changes: dict[str, Any],
        now: datetime,
    ) -> Effect:
        """Apply one approved change exactly once.

        The effect row, the new document version and the consumed approval are
        written in a single transaction. The effect key is unique, and so is
        (doc_id, version), so a replay or a concurrent duplicate cannot write twice.
        """
        existing = self.get_effect(effect_key)
        if existing is not None:
            return existing.model_copy(update={"duplicate": True})
        duplicate = False
        try:
            with self.engine.begin() as conn:
                # Looked up again inside the transaction: another executor may have applied
                # this effect since the lookup above. That is a replay, not a changed resource.
                seen = conn.execute(
                    sa.select(effects.c.effect_key).where(effects.c.effect_key == effect_key)
                ).first()
                duplicate = seen is not None
                if not duplicate:
                    head = conn.execute(
                        sa.select(sa.func.max(documents.c.version)).where(
                            documents.c.doc_id == doc_id
                        )
                    ).scalar()
                    if head != from_version:
                        raise ExecutionRefused(code="RESOURCE_CHANGED")
                    row = conn.execute(
                        documents.select().where(
                            documents.c.doc_id == doc_id, documents.c.version == from_version
                        )
                    ).first()
                    assert row is not None
                    meta = {**json.loads(row.meta), **meta_changes}
                    conn.execute(
                        documents.insert().values(
                            doc_id=doc_id,
                            version=from_version + 1,
                            kind=row.kind,
                            scope=row.scope,
                            title=row.title,
                            body=row.body,
                            valid_from=row.valid_from,
                            valid_to=row.valid_to,
                            meta=json.dumps(meta, sort_keys=True),
                            created_at=_iso(now),
                        )
                    )
                    conn.execute(
                        effects.insert().values(
                            effect_key=effect_key,
                            run_id=run_id,
                            approval_id=approval_id,
                            resource_doc_id=doc_id,
                            from_version=from_version,
                            to_version=from_version + 1,
                            applied_at=_iso(now),
                        )
                    )
                    conn.execute(
                        approvals.update()
                        .where(approvals.c.approval_id == approval_id)
                        .values(state="consumed")
                    )
        except IntegrityError:
            raced = self.get_effect(effect_key)
            if raced is not None:
                return raced.model_copy(update={"duplicate": True})
            raise ExecutionRefused(code="RESOURCE_CHANGED") from None
        effect = self.get_effect(effect_key)
        assert effect is not None
        return effect.model_copy(update={"duplicate": True}) if duplicate else effect

    def count_effects(self, doc_id: str | None = None) -> int:
        stmt = sa.select(sa.func.count()).select_from(effects)
        if doc_id:
            stmt = stmt.where(effects.c.resource_doc_id == doc_id)
        with self.engine.connect() as conn:
            return int(conn.execute(stmt).scalar() or 0)

    # -- audit -------------------------------------------------------------
    def audit(
        self,
        event: str,
        *,
        actor: str,
        now: datetime,
        run_id: str | None = None,
        trace_id: str | None = None,
        detail: dict[str, Any] | None = None,
    ) -> None:
        with self.engine.begin() as conn:
            conn.execute(
                audit.insert().values(
                    ts=_iso(now),
                    run_id=run_id,
                    trace_id=trace_id,
                    actor=actor,
                    event=event,
                    detail=json.dumps(detail or {}, sort_keys=True),
                )
            )

    def list_audit(self, run_id: str | None = None, limit: int = 500) -> list[AuditEvent]:
        stmt = audit.select().order_by(audit.c.seq).limit(limit)
        if run_id:
            stmt = stmt.where(audit.c.run_id == run_id)
        with self.engine.connect() as conn:
            rows = conn.execute(stmt).all()
        out = []
        for r in rows:
            ts = _dt(r.ts)
            assert ts is not None
            out.append(
                AuditEvent(
                    seq=r.seq,
                    ts=ts,
                    run_id=r.run_id,
                    trace_id=r.trace_id,
                    actor=r.actor,
                    event=r.event,
                    detail=json.loads(r.detail),
                )
            )
        return out
