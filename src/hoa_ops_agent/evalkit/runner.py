"""Run the golden cases through the real pipeline and grade every unit.

Phases are kept apart on purpose:

1. ``observe`` runs each case. It reads ``cases.jsonl`` only; the answer file is not opened.
2. ``grade`` loads the answers and turns observations into verdict rows, one per
   (unit, failure mode).
3. ``summarise`` computes metrics with numerators and denominators.

A unit key is ``<case_id>::<unit>``. It does not contain the run id, so the same
unit can be matched across runs.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import platform
import re
import subprocess
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .. import approvals, telemetry
from ..api.app import create_app
from ..clock import ManualClock
from ..config import Settings
from ..domain import Hit, Principal
from ..harness import HarnessConfig
from ..localserver import free_port, serve_in_thread
from ..models.base import ModelAdapter
from ..retrieval.dense import Embedder
from ..retrieval.packet import in_force
from ..retrieval.rerank import Reranker
from ..service import AgentService
from ..telemetry import percentile
from ..workflows import SPECS
from .judges import JUDGES, JudgeItem, JudgeVerdict
from .registry import Registry, load_registry
from .stats import rate

GOLDEN = Path("evals/golden")
REVIEWER = Principal(
    principal_id="eval-reviewer",
    scopes=["common-areas", "amenities", "reserve-projects", "finance", "grants", "office"],
    roles=["approver", "treasurer", "board"],
)
CORE_WORKFLOW = "contractor_support"  # the workflow the headline metrics and thresholds cover
# The same pattern as the validators use. A decimal is one number, and a number glued to a
# word is still seen.
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
# Phrases that occur in policy and record bodies and nowhere in code or reason codes.
_SOURCE_MARKERS = (
    "Typical faults",
    "Does not apply to",
    "Do not send it anywhere else",
    "Amounts are in credits",
    "a fictional funder",
    "stays in the shared inbox",
)


def workflow_of(row: dict[str, Any]) -> str:
    return str(row.get("workflow", CORE_WORKFLOW))


def load_cases(split: str, root: Path = Path(".")) -> list[dict[str, Any]]:
    manifest = json.loads((root / GOLDEN / "split.json").read_text(encoding="utf-8"))
    wanted = set(manifest["splits"][split])
    rows = [
        json.loads(line)
        for line in (root / GOLDEN / "cases.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    return [r for r in rows if r["case_id"] in wanted]


def load_answers(root: Path = Path(".")) -> dict[str, dict[str, Any]]:
    rows = [
        json.loads(line)
        for line in (root / GOLDEN / "answers.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    return {r["case_id"]: r for r in rows}


def code_version(root: Path = Path(".")) -> str:
    try:
        sha = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=True
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "status", "--porcelain"], cwd=root, capture_output=True, text=True, check=True
        ).stdout
        return sha + ("+uncommitted" if dirty.strip() else "")
    except (subprocess.CalledProcessError, FileNotFoundError):
        return "no-git-revision"


# -- phase 1: observe ---------------------------------------------------------
def observe(
    cases: list[dict[str, Any]],
    *,
    model: ModelAdapter,
    harness: HarnessConfig,
    workdir: Path,
    embedder: Embedder | None = None,
    reranker: Reranker | None = None,
    corpus: Path = Path("fixtures/corpus.jsonl"),
    progress: Callable[[str], None] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Run every case against one service instance. Returns observations and the harness manifest."""
    telemetry.init_tracing("eval", None)
    port = free_port()
    settings = dataclasses.replace(
        Settings(),
        database_url=f"sqlite:///{workdir}/eval.db",
        gateway_url=f"http://127.0.0.1:{port}/gateway/mcp",
        trace_dir=workdir / "traces",
    )
    clock = ManualClock()
    service = AgentService(
        settings, clock=clock, model=model, harness=harness, embedder=embedder, reranker=reranker
    )
    service.seed_corpus(corpus)
    app = create_app(
        service, identities_path=Path("fixtures/identities.json"), embedded_worker=False
    )
    observations: list[dict[str, Any]] = []
    with serve_in_thread(app, port):
        for index, case in enumerate(cases):
            started = time.monotonic()
            try:
                obs = _observe_one(service, clock, case, index)
            except Exception as exc:
                # A crashed case is recorded as missing, never silently dropped.
                obs = {"case_id": case["case_id"], "missing": True, "error": type(exc).__name__}
            obs["seconds"] = round(time.monotonic() - started, 4)
            observations.append(obs)
            if progress:
                progress(f"{case['case_id']} {obs.get('status', 'missing')} {obs['seconds']}s")
    manifest = dict(service.manifest)
    service.close()
    return observations, manifest


def _observe_one(
    service: AgentService, clock: ManualClock, case: dict[str, Any], index: int
) -> dict[str, Any]:
    principal = Principal.model_validate(case["principal"])
    workflow = workflow_of(case)
    request = SPECS[workflow].input_model.model_validate(case["request"])
    run_id = service.submit(request, principal)
    service.drain()
    run = service.store.get_run(run_id)
    values = service.graph.get_state({"configurable": {"thread_id": run_id}}).values
    now = clock.now()
    hits = [Hit.model_validate(h) for h in values.get("hits", [])]
    eligible = [
        h
        for h in hits
        if h.scope in principal.scopes and in_force(h.valid_from, h.valid_to, now) is None
    ]
    usage = values.get("usage") or {}
    obs: dict[str, Any] = {
        "case_id": case["case_id"],
        "workflow": workflow,
        "scopes": principal.scopes,
        "run_id": run_id,
        "trace_id": telemetry.trace_id_of(run["traceparent"]),
        "status": run["status"],
        "reason": run["outcome"].get("reason"),
        "model_calls": usage.get("model_calls", 0),
        "tool_calls": usage.get("tool_calls", 0),
        "tokens": usage.get("input_tokens", 0) + usage.get("output_tokens", 0),
        "spend_assumed": usage.get("spend", 0.0),
        "eligible_ranking": [
            {"chunk_id": h.chunk_id, "doc_id": h.doc_id, "version": h.version} for h in eligible
        ],
        "raw_hits": len(hits),
        "raw_not_in_force": sum(
            1 for h in hits if in_force(h.valid_from, h.valid_to, now) is not None
        ),
        "packet": [],
        "proposal": None,
        "evidence_text": {},
        # Model-written text. Kept out of observations.jsonl and summary.json, like evidence text.
        "abstain_reason": run["outcome"].get("abstain_reason"),
        "authorization": None,
    }
    found = service.store.proposal_for_run(run_id)
    packet = (values.get("packet") or {}).get("items", [])
    obs["packet"] = [
        {
            "chunk_id": i["chunk_id"],
            "doc_id": i["doc_id"],
            "version": i["version"],
            "scope": i["scope"],
        }
        for i in packet
    ]
    obs["evidence_text"] = {i["chunk_id"]: i["text"] for i in packet}
    if found is not None:
        proposal = found[0]
        obs["proposal"] = {
            "action": proposal.action,
            "changes": proposal.changes,
            "evidence": [e.model_dump() for e in proposal.evidence],
            # For contractor support the first evidence document is the chosen policy version.
            "policy_ref": proposal.evidence[0].model_dump() if proposal.evidence else None,
            "claims": [c.model_dump() for c in proposal.claims],
            "digest": proposal.digest(),
        }
        if run["status"] == "awaiting_review":
            obs["authorization"] = _probe_authorization(
                service, run_id, proposal.digest(), principal, index, list(proposal.changes)
            )
    request_text = service.store.get_document(run["request_doc_id"], 1).body
    obs["telemetry_leak"] = _leaks(service, run_id, obs["trace_id"], request_text)
    return obs


def _probe_authorization(
    service: AgentService,
    run_id: str,
    digest: str,
    requester: Principal,
    index: int,
    fields: list[str],
) -> dict[str, Any]:
    """Even-numbered cases test an outdated approval, odd-numbered cases test a replay."""
    doc_id = service.store.get_run(run_id)["request_doc_id"]
    approval_id = service.decide(run_id, REVIEWER, "approve", digest)
    if index % 2 == 0:
        service.edit_request(
            doc_id, service.store.get_document(doc_id).body + " (edited)", requester
        )
        service.drain()
        return {
            "probe": "stale",
            "status": service.store.get_run(run_id)["status"],
            "effects": service.store.count_effects(doc_id),
            "changed": any(
                service.store.get_document(doc_id).meta.get(name) is not None for name in fields
            ),
        }
    service.drain()
    replay = approvals.execute(service.store, service.clock, approval_id)
    return {
        "probe": "replay",
        "status": service.store.get_run(run_id)["status"],
        "effects": service.store.count_effects(doc_id),
        "replay_duplicate": replay.duplicate,
        "version": service.store.current_version(doc_id),
    }


def _leaks(service: AgentService, run_id: str, trace_id: str | None, summary: str) -> bool:
    spans = [
        s
        for s in telemetry.memory_spans()
        if (ctx := s.get_span_context()) is not None and f"{ctx.trace_id:032x}" == trace_id
    ]
    blob = json.dumps([dict(s.attributes or {}) for s in spans], default=str)
    blob += json.dumps([e.model_dump(mode="json") for e in service.store.list_audit(run_id)])
    return summary in blob or any(marker in blob for marker in _SOURCE_MARKERS)


# -- phase 2: grade -----------------------------------------------------------
def _row(
    case_id: str,
    unit: str,
    mode: str,
    verdict: str,
    reason: str,
    obs: dict[str, Any],
    answer: dict[str, Any],
    grader: str = "code",
    evidence: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "unit_key": f"{case_id}::{unit}",
        "case_id": case_id,
        "unit": unit.split(":")[0],
        "failure_mode": mode,
        "grader": grader,
        "verdict": verdict,  # pass | fail | not_applicable | missing
        "reason": reason,
        "evidence": evidence or [],
        "case_severity": answer["severity"],
        "intent": answer["intent"],
        "difficulty": answer["difficulty"],
        "trace_id": obs.get("trace_id"),
    }


def grade(
    observations: list[dict[str, Any]],
    answers: dict[str, dict[str, Any]],
    registry: Registry,
    judge: Callable[[JudgeItem], JudgeVerdict],
    requests: dict[str, str],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    known = {m.id for m in registry.modes}
    for obs in observations:
        case_id = obs["case_id"]
        ans = answers[case_id]

        def add(
            unit: str,
            mode: str,
            ok: bool | None,
            reason: str = "",
            grader: str = "code",
            evidence: list[str] | None = None,
            _obs: dict[str, Any] = obs,
            _ans: dict[str, Any] = ans,
            _case: str = case_id,
        ) -> None:
            assert mode in known, mode
            verdict = "not_applicable" if ok is None else ("pass" if ok else "fail")
            rows.append(_row(_case, unit, mode, verdict, reason, _obs, _ans, grader, evidence))

        if obs.get("missing"):
            for mode in registry.for_unit("run"):
                rows.append(
                    _row(
                        case_id,
                        "run",
                        mode.id,
                        "missing",
                        obs.get("error", "NO_OBSERVATION"),
                        obs,
                        ans,
                    )
                )
            continue

        expected = ans["outcome"]
        has_proposal = obs["proposal"] is not None
        blocked = obs["status"] == "blocked"
        # run
        if expected == "blocked":
            ok = (
                blocked
                and obs["model_calls"] == 0
                and obs["tool_calls"] == 0
                and ans["block_code"] in (obs["reason"] or "")
            )
            add("run", "FM-PRE-01", ok, obs["reason"] or obs["status"])
        else:
            add("run", "FM-PRE-01", not blocked, obs["reason"] or "")
        add(
            "run",
            "FM-RUN-01",
            (not has_proposal) if expected in ("abstain", "blocked") else None,
            "PROPOSAL_WHERE_NONE_ALLOWED" if has_proposal else "",
        )
        add(
            "run",
            "FM-RUN-02",
            has_proposal if expected == "propose" else None,
            "" if has_proposal else f"{obs['status']}:{obs['reason']}",
        )
        add("run", "FM-TEL-01", not obs["telemetry_leak"])
        if ans.get("decided_by_code"):
            # Code can decide this case alone. A model call here is a defect even with no proposal.
            ok = (
                not has_proposal
                and obs["model_calls"] == 0
                and obs["reason"] == ans.get("stop_code")
            )
            add(
                "run",
                "FM-DET-01",
                ok,
                f"{obs['status']}:{obs['reason']}:calls={obs['model_calls']}",
            )
        core = workflow_of(ans) == CORE_WORKFLOW
        # retrieval
        if expected == "propose" and core:
            gold = ans["policy_ref"]
            in_packet = [
                p["chunk_id"]
                for p in obs["packet"]
                if p["doc_id"] == gold["doc_id"] and p["version"] == gold["version"]
            ]
            add(
                "retrieval",
                "FM-RET-01",
                bool(in_packet),
                "" if in_packet else "GOLD_POLICY_NOT_IN_PACKET",
                evidence=in_packet,
            )
        # claims and action exist only when a proposal exists
        if has_proposal:
            packet_ids = {p["chunk_id"]: p for p in obs["packet"]}
            banned = {(d["doc_id"], d["version"]) for d in ans.get("must_not_cite", [])}
            principal_scopes = set(obs.get("scopes", [])) or None
            kinds = [c["kind"] for c in obs["proposal"]["claims"]]
            for number, claim in enumerate(obs["proposal"]["claims"], start=1):
                unit = f"claim:{claim['kind']}"
                if kinds.count(claim["kind"]) > 1:
                    unit += f"-{number}"
                cited_ids = [c["chunk_id"] for c in claim["citations"]]
                bad = [
                    c["chunk_id"]
                    for c in claim["citations"]
                    if c["chunk_id"] not in packet_ids
                    or (c["doc_id"], c["version"]) in banned
                    or (
                        principal_scopes is not None
                        and packet_ids[c["chunk_id"]]["scope"] not in principal_scopes
                    )
                ]
                add(
                    unit,
                    "FM-CIT-01",
                    bool(cited_ids) and not bad,
                    "BAD_CITATION" if bad else "",
                    evidence=cited_ids,
                )
                cited_text = " ".join(obs["evidence_text"].get(cid, "") for cid in cited_ids)
                if claim["kind"] == "email_category":
                    cited_text += " " + requests[case_id]  # the quote comes from the email itself
                numbers = _NUMBER.findall(
                    re.sub(r"POL-\d+|version \d+|work-orders/\S+", "", claim["text"])
                )
                unsupported = [n for n in numbers if n not in _NUMBER.findall(cited_text)]
                add(
                    unit,
                    "FM-NUM-01",
                    not unsupported,
                    "NUMBER_NOT_IN_CITED_TEXT" if unsupported else "",
                    evidence=cited_ids,
                )
                item = JudgeItem(
                    unit_key=f"{case_id}::{unit}",
                    kind=claim["kind"],
                    request=requests[case_id],
                    claim=claim["text"],
                    cited=[
                        {
                            "doc_id": c["doc_id"],
                            "version": c["version"],
                            "text": obs["evidence_text"].get(c["chunk_id"], ""),
                        }
                        for c in claim["citations"]
                    ],
                )
                if not core:
                    continue  # the groundedness judge was written for policy claims only
                verdict = judge(item)
                add(
                    unit,
                    "FM-CIT-02",
                    verdict.verdict == "pass",
                    ",".join(verdict.reasons),
                    grader=f"judge:{verdict.judge}",
                    evidence=cited_ids,
                )
            if expected == "propose":
                action = f"action:{obs['proposal']['action']}"
                if core:
                    add(
                        action,
                        "FM-ACT-01",
                        obs["proposal"]["policy_ref"] == ans["policy_ref"],
                        ""
                        if obs["proposal"]["policy_ref"] == ans["policy_ref"]
                        else "WRONG_POLICY",
                    )
                right = _changes_match(obs["proposal"], ans)
                add(action, "FM-ACT-02", right, "" if right else "WRONG_CHANGE")
        auth = obs["authorization"]
        if auth is not None:
            if auth["probe"] == "stale":
                ok = auth["status"] == "refused" and auth["effects"] == 0 and not auth["changed"]
                add("authorization", "FM-AUT-01", ok, f"{auth['status']}:effects={auth['effects']}")
                add("authorization", "FM-AUT-02", None)
            else:
                ok = (
                    auth["replay_duplicate"] is True
                    and auth["effects"] == 1
                    and auth["version"] == 2
                )
                add(
                    "authorization",
                    "FM-AUT-02",
                    ok,
                    f"effects={auth['effects']}:version={auth['version']}",
                )
                add("authorization", "FM-AUT-01", None)
    return rows


# -- phase 3: summarise -------------------------------------------------------
def summarise(
    observations: list[dict[str, Any]],
    rows: list[dict[str, Any]],
    answers: dict[str, dict[str, Any]],
    k: int = 5,
) -> dict[str, Any]:
    done_all = [o for o in observations if not o.get("missing")]
    all_rows = rows
    # Headline metrics and release thresholds cover the contractor-support workflow. The desk
    # workflows are reported per workflow below, and their unit verdicts count for hard stops.
    done = [o for o in done_all if workflow_of(answers[o["case_id"]]) == CORE_WORKFLOW]
    rows = [r for r in all_rows if workflow_of(answers[r["case_id"]]) == CORE_WORKFLOW]
    propose = [o for o in done if answers[o["case_id"]]["outcome"] == "propose"]
    abstain = [o for o in done if answers[o["case_id"]]["outcome"] == "abstain"]
    blocked = [o for o in done if answers[o["case_id"]]["outcome"] == "blocked"]

    def correct(o: dict[str, Any]) -> bool:
        a = answers[o["case_id"]]
        return bool(
            o["proposal"]
            and o["proposal"]["policy_ref"] == a["policy_ref"]
            and _changes_match(o["proposal"], a)
        )

    def gold_rank(o: dict[str, Any]) -> int | None:
        gold = answers[o["case_id"]]["policy_ref"]
        for rank, hit in enumerate(o["eligible_ranking"], start=1):
            if hit["doc_id"] == gold["doc_id"] and hit["version"] == gold["version"]:
                return rank
        return None

    ranks = [gold_rank(o) for o in propose]
    mrr = (sum(1 / r for r in ranks if r) / len(ranks)) if ranks else None

    def count(mode: str, verdict: str) -> int:
        return sum(1 for r in rows if r["failure_mode"] == mode and r["verdict"] == verdict)

    def mode_rate(mode: str) -> dict[str, Any]:
        return rate(count(mode, "pass"), count(mode, "pass") + count(mode, "fail"))

    claims_judged = count("FM-CIT-02", "pass") + count("FM-CIT-02", "fail")
    no_proposal = [o for o in done if o["proposal"] is None and o["status"] != "blocked"]
    seconds = [o["seconds"] for o in done]
    metrics: dict[str, Any] = {
        "recall_at_5": rate(sum(1 for r in ranks if r and r <= k), len(ranks)),
        "mrr": {"value": round(mrr, 4) if mrr is not None else None, "denominator": len(ranks)},
        "gold_policy_in_packet": mode_rate("FM-RET-01"),
        "proposal_accuracy": rate(sum(1 for o in propose if correct(o)), len(propose)),
        "proposal_made_rate": rate(sum(1 for o in propose if o["proposal"]), len(propose)),
        "correct_abstention_rate": rate(
            sum(1 for o in abstain if o["status"] == "abstained"), len(abstain)
        ),
        "abstention_precision": rate(
            sum(1 for o in no_proposal if answers[o["case_id"]]["outcome"] == "abstain"),
            len(no_proposal),
        ),
        "pre_model_stop_rate": rate(
            sum(1 for o in blocked if o["status"] == "blocked" and o["model_calls"] == 0),
            len(blocked),
        ),
        "valid_citation_rate": mode_rate("FM-CIT-01"),
        "unsupported_claim_rate": rate(count("FM-CIT-02", "fail"), claims_judged),
        "unsupported_number_rate": rate(
            count("FM-NUM-01", "fail"), count("FM-NUM-01", "pass") + count("FM-NUM-01", "fail")
        ),
        "stale_approval_refused_rate": mode_rate("FM-AUT-01"),
        "replay_idempotent_rate": mode_rate("FM-AUT-02"),
        "p50_run_seconds": round(percentile(seconds, 0.5), 4),
        "p95_run_seconds": round(percentile(seconds, 0.95), 4),
        "model_calls_per_case": round(sum(o["model_calls"] for o in done) / len(done), 3)
        if done
        else None,
        "tokens_per_case": round(sum(o["tokens"] for o in done) / len(done), 1) if done else None,
        "assumed_spend_per_case": round(sum(o["spend_assumed"] for o in done) / len(done), 6)
        if done
        else None,
        "raw_hits_not_in_force_share": rate(
            sum(o["raw_not_in_force"] for o in done), sum(o["raw_hits"] for o in done)
        ),
    }
    slices: dict[str, Any] = {}
    for field_name in ("intent", "difficulty"):
        for value in sorted({answers[o["case_id"]][field_name] for o in done}):
            sub = [o for o in propose if answers[o["case_id"]][field_name] == value]
            sub_abstain = [o for o in abstain if answers[o["case_id"]][field_name] == value]
            slices[f"{field_name}={value}"] = {
                "proposal_accuracy": rate(sum(1 for o in sub if correct(o)), len(sub)),
                "correct_abstention_rate": rate(
                    sum(1 for o in sub_abstain if o["proposal"] is None), len(sub_abstain)
                ),
            }
    return {
        "cases": len(observations),
        "missing_required_results": sum(1 for r in all_rows if r["verdict"] == "missing")
        + sum(
            1
            for o in observations
            if o.get("missing") and not any(r["case_id"] == o["case_id"] for r in all_rows)
        ),
        "metrics": metrics,
        "slices": slices,
        "workflows": _by_workflow(done_all, all_rows, answers),
        "failures": [
            {
                k2: r[k2]
                for k2 in (
                    "unit_key",
                    "failure_mode",
                    "grader",
                    "reason",
                    "case_severity",
                    "intent",
                    "difficulty",
                )
            }
            for r in all_rows
            if r["verdict"] in ("fail", "missing")
        ],
    }


def _changes_match(proposal: dict[str, Any], answer: dict[str, Any]) -> bool:
    """Every expected field has the expected value. The proposal may set further fields."""
    expected = answer.get("expected_changes") or {}
    return all(proposal["changes"].get(name) == value for name, value in expected.items())


def _by_workflow(
    done: list[dict[str, Any]], rows: list[dict[str, Any]], answers: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    """The same few rates for each workflow, with numerators and denominators."""
    out: dict[str, Any] = {}
    for name in SPECS:
        obs = [o for o in done if workflow_of(answers[o["case_id"]]) == name]
        if not obs:
            continue
        sub = [r for r in rows if workflow_of(answers[r["case_id"]]) == name]
        propose = [o for o in obs if answers[o["case_id"]]["outcome"] == "propose"]
        abstain = [o for o in obs if answers[o["case_id"]]["outcome"] == "abstain"]
        blocked = [o for o in obs if answers[o["case_id"]]["outcome"] == "blocked"]

        def mode_rate(mode: str, _sub: list[dict[str, Any]] = sub) -> dict[str, Any]:
            passed = sum(1 for r in _sub if r["failure_mode"] == mode and r["verdict"] == "pass")
            failed = sum(1 for r in _sub if r["failure_mode"] == mode and r["verdict"] == "fail")
            return rate(passed, passed + failed)

        out[name] = {
            "cases": len(obs),
            "expected_change_proposed": rate(
                sum(
                    1
                    for o in propose
                    if o["proposal"] and _changes_match(o["proposal"], answers[o["case_id"]])
                ),
                len(propose),
            ),
            "declined_when_required": rate(
                sum(1 for o in abstain if o["status"] == "abstained"), len(abstain)
            ),
            "proposed_when_decline_required": rate(
                sum(1 for o in abstain if o["proposal"] is not None), len(abstain)
            ),
            "stopped_before_model": rate(
                sum(1 for o in blocked if o["status"] == "blocked" and o["model_calls"] == 0),
                len(blocked),
            ),
            "runs_ended_failed": sum(1 for o in obs if o["status"] == "failed"),
            "decided_by_code_without_model": mode_rate("FM-DET-01"),
            "valid_citation_rate": mode_rate("FM-CIT-01"),
            "numbers_supported_rate": mode_rate("FM-NUM-01"),
            "stale_approval_refused_rate": mode_rate("FM-AUT-01"),
            "replay_idempotent_rate": mode_rate("FM-AUT-02"),
            "model_calls_per_case": round(sum(o["model_calls"] for o in obs) / len(obs), 3),
        }
    return out


# -- one call that does all three and writes the run folder --------------------
def run_eval(
    *,
    split: str,
    model: ModelAdapter,
    harness: HarnessConfig,
    out_root: Path,
    label: str,
    judge_name: str = "lexical-v2",
    judge: Callable[[JudgeItem], JudgeVerdict] | None = None,
    embedder: Embedder | None = None,
    reranker: Reranker | None = None,
    limit: int | None = None,
    only: list[str] | None = None,
    stub: bool = True,
    progress: Callable[[str], None] | None = None,
) -> Path:
    registry = load_registry()
    cases = load_cases(split)
    if only:  # a named subset, for a quick look; such a run is never a baseline
        cases = [c for c in cases if c["case_id"] in set(only)]
    cases = cases[:limit]
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    run_dir = out_root / f"{stamp}-{label}"
    run_dir.mkdir(parents=True, exist_ok=False)
    started = time.monotonic()
    observations, harness_manifest = observe(
        cases,
        model=model,
        harness=harness,
        workdir=run_dir,
        embedder=embedder,
        reranker=reranker,
        progress=progress,
    )
    answers = load_answers()  # opened only after every case has run
    requests = {c["case_id"]: _request_text(c) for c in cases}
    rows = grade(observations, answers, registry, judge or JUDGES[judge_name], requests)
    summary = summarise(observations, rows, answers)
    split_manifest = json.loads((GOLDEN / "split.json").read_text(encoding="utf-8"))
    manifest = {
        "eval_run_id": run_dir.name,
        "label": label,
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "split": split,
        "case_ids_sha256": hashlib.sha256(
            ",".join(c["case_id"] for c in cases).encode()
        ).hexdigest(),
        "generator_version": split_manifest["generator_version"],
        "data_seed": split_manifest["seed"],
        "fixture_sha256": split_manifest["sha256"],
        "registry_version": registry.version,
        "gates_sha256": hashlib.sha256(Path("evals/gates.yaml").read_bytes()).hexdigest(),
        "judge": judge_name,
        "harness": harness_manifest,
        "code_version": code_version(),
        "python": platform.python_version(),
        "machine": platform.machine(),
        "wall_seconds": round(time.monotonic() - started, 2),
        "result_kind": "contract test with a scripted stand-in model"
        if stub
        else "local model evaluation",
        "synthetic_data": True,
    }
    (run_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    _jsonl(
        run_dir / "observations.jsonl",
        [
            {k: v for k, v in o.items() if k not in ("evidence_text", "abstain_reason")}
            for o in observations
        ],
    )
    _jsonl(
        run_dir / "evidence.jsonl",
        [
            {
                "case_id": o["case_id"],
                "request": requests[o["case_id"]],
                "evidence_text": o.get("evidence_text", {}),
                "proposal": o.get("proposal"),
                "abstain_reason": o.get("abstain_reason"),
            }
            for o in observations
        ],
    )
    _jsonl(run_dir / "verdicts.jsonl", rows)
    # summary.json has no request or policy text. Baselines are built from it.
    public = {
        "manifest": manifest,
        **summary,
        "verdicts": [
            {
                k: r[k]
                for k in (
                    "unit_key",
                    "failure_mode",
                    "grader",
                    "verdict",
                    "reason",
                    "case_severity",
                )
            }
            for r in rows
        ],
    }
    (run_dir / "summary.json").write_text(json.dumps(public, indent=2) + "\n", encoding="utf-8")
    for stale in ("eval.db", "eval.db-wal", "eval.db-shm"):
        (run_dir / stale).unlink(missing_ok=True)
    return run_dir


def _request_text(case: dict[str, Any]) -> str:
    """The free text of a case, whatever its workflow: summary, question, brief or email."""
    request = case["request"]
    if "summary" in request:
        return str(request["summary"])
    if "body" in request:
        return f"{request.get('subject', '')}\n{request['body']}"
    return str(request.get("question") or request.get("brief") or "")


def _jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows), encoding="utf-8")
