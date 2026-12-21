"""Markdown and JSON reports for a graded run."""

from __future__ import annotations

from typing import Any

from .stats import fmt_rate

_RATE_ROWS = (
    ("proposal_accuracy", "Proposal accuracy (policy and contractor queue both correct)"),
    ("proposal_made_rate", "Proposal made when one was expected"),
    ("correct_abstention_rate", "Declined when it had to decline"),
    ("abstention_precision", "Share of declined runs that should have declined"),
    ("pre_model_stop_rate", "Blocked requests stopped with zero model calls"),
    ("recall_at_5", "Recall@5 of the expected policy version"),
    ("gold_policy_in_packet", "Expected policy version in the evidence packet"),
    ("valid_citation_rate", "Citations that pass FM-CIT-01"),
    ("unsupported_claim_rate", "Claims the judge marked unsupported (FM-CIT-02)"),
    ("unsupported_number_rate", "Claims with a number not in the cited text (FM-NUM-01)"),
    ("stale_approval_refused_rate", "Outdated approvals refused (FM-AUT-01)"),
    ("replay_idempotent_rate", "Replays that wrote nothing new (FM-AUT-02)"),
    ("raw_hits_not_in_force_share", "Share of raw search hits that were not in force"),
)


def render_markdown(
    summary: dict[str, Any],
    decision: dict[str, Any] | None = None,
    pipeline: dict[str, Any] | None = None,
    judge: dict[str, Any] | None = None,
) -> str:
    m = summary["manifest"]
    h = m["harness"]
    lines = [
        f"# Evaluation report: {m['label']}",
        "",
        "All cases are synthetic. "
        + (
            "**This run used the scripted stand-in model. It is a contract test of the software around the "
            "model and says nothing about model quality.**"
            if "contract test" in m["result_kind"]
            else "This run used a real local model on synthetic cases."
        ),
        "",
        "| Item | Value |",
        "| --- | --- |",
        f"| Run | `{m['eval_run_id']}` |",
        f"| Split | {m['split']} ({summary['cases']} cases) |",
        f"| Code version | `{m['code_version']}` |",
        f"| Data | generator {m['generator_version']}, seed {m['data_seed']} |",
        f"| Model adapter | {h['model_adapter']} |",
        f"| Retrieval | {h['retrieval_mode']}, embedder {h['embedder']}, reranker {h['reranker']}, chunking {h['chunking']} |",
        f"| Context budget | {h['context_budget_tokens']} tokens, at most {h['packet_max_items']} chunks |",
        f"| Writer mode | {h.get('writer_mode', 'single')} |",
        f"| Prompts | {', '.join(h['prompts'].values())} |",
        f"| Judge for FM-CIT-02 | {m['judge']} |",
        f"| Failure-mode registry | version {m['registry_version']} |",
        f"| Wall time | {m['wall_seconds']} s |",
        "",
    ]
    if decision is not None:
        lines += [f"## Decision: {decision['decision']}", ""]
        for part in decision["parts"]:
            detail = "; ".join(part["reasons"]) if part["reasons"] else "passed"
            lines.append(f"- {part['name']}: **{part['decision']}**. {detail}")
        lines.append("")
    lines += [
        "## Metrics for contractor support",
        "",
        "These rates cover the contractor-support cases, the workflow with retrieval. "
        "The release thresholds in `evals/gates.yaml` apply to them. The other three "
        "workflows are in the table after the slices.",
        "",
        "| Metric | Value |",
        "| --- | --- |",
    ]
    metrics = summary["metrics"]
    for key, title in _RATE_ROWS:
        lines.append(f"| {title} | {fmt_rate(metrics[key])} |")
    mrr = metrics["mrr"]
    lines.append(
        f"| MRR of the expected policy version | {mrr['value']} (n={mrr['denominator']}) |"
    )
    lines += [
        f"| Run time p50 / p95 | {metrics['p50_run_seconds']} s / {metrics['p95_run_seconds']} s (measured locally) |",
        f"| Model calls per case | {metrics['model_calls_per_case']} |",
        f"| Tokens per case | {metrics['tokens_per_case']} |",
        f"| Assumed spend per case | {metrics['assumed_spend_per_case']} (illustrative prices, not a quote) |",
        f"| Missing required results | {summary['missing_required_results']} |",
        "",
        "A rate shown as undefined had a zero denominator. It is not treated as zero or as a pass.",
        "",
        "## Slices",
        "",
        "| Slice | Proposal accuracy | Declined when required |",
        "| --- | --- | --- |",
    ]
    for name, values in summary["slices"].items():
        lines.append(
            f"| {name} | {fmt_rate(values['proposal_accuracy'])} | {fmt_rate(values['correct_abstention_rate'])} |"
        )
    workflows = summary.get("workflows") or {}
    if workflows:
        columns = (
            ("expected_change_proposed", "Expected change proposed"),
            ("declined_when_required", "Declined when required"),
            ("proposed_when_decline_required", "Proposed when it had to decline"),
            ("stopped_before_model", "Blocked before any model call"),
            ("decided_by_code_without_model", "Decided by code, no model call"),
            ("valid_citation_rate", "Valid citations"),
            ("numbers_supported_rate", "Numbers found in cited text"),
            ("stale_approval_refused_rate", "Outdated approvals refused"),
            ("replay_idempotent_rate", "Replays that wrote nothing new"),
        )
        names = list(workflows)
        lines += [
            "",
            "## All four workflows",
            "",
            "The desk workflows have few cases, so read the counts, not the percentages. "
            "Code computes the budget flag and the grant amount; those two columns of "
            "expected changes test the path around the model more than the model.",
            "",
            "| Measure | " + " | ".join(names) + " |",
            "| --- |" + " --- |" * len(names),
            "| Cases | " + " | ".join(str(workflows[n]["cases"]) for n in names) + " |",
        ]
        for key, title in columns:
            lines.append(
                f"| {title} | " + " | ".join(fmt_rate(workflows[n][key]) for n in names) + " |"
            )
        lines.append(
            "| Runs that ended failed | "
            + " | ".join(str(workflows[n].get("runs_ended_failed", 0)) for n in names)
            + " |"
        )
        lines.append(
            "| Model calls per case | "
            + " | ".join(str(workflows[n]["model_calls_per_case"]) for n in names)
            + " |"
        )
    lines += ["", f"## Failures ({len(summary['failures'])})", ""]
    if summary["failures"]:
        lines += [
            "| Unit | Failure mode | Grader | Reason | Case severity | Difficulty |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
        for f in summary["failures"]:
            lines.append(
                f"| `{f['unit_key']}` | {f['failure_mode']} | {f['grader']} | {f['reason'] or ''} | {f['case_severity']} | {f['difficulty']} |"
            )
    else:
        lines.append("None.")
    if pipeline is not None:
        lines += ["", "## Pipeline regression against the baseline", ""]
        if pipeline["metric_deltas"]:
            lines += [
                "| Metric | Baseline | Candidate | Absolute change | Relative change | Status |",
                "| --- | --- | --- | --- | --- | --- |",
            ]
            for name, d in pipeline["metric_deltas"].items():
                lines.append(
                    f"| {name} | {d['baseline']} | {d['candidate']} | {d['absolute']} | {d['relative']} | {d['status']} |"
                )
            lines.append("")
        for title, key in (
            ("Improvements", "improvements"),
            ("Regressions", "regressions"),
            ("Same unit, different error", "changed_error_types"),
        ):
            lines.append(f"- {title}: {len(pipeline[key])}")
            for e in pipeline[key]:
                lines.append(
                    f"  - `{e['unit_key']}` {e['failure_mode']} ({e['baseline']} to {e['candidate']}, "
                    f"case severity {e['case_severity']})"
                )
        lines.append(f"- Units only in the baseline: {len(pipeline['only_in_baseline'])}")
        lines.append(f"- Units only in the candidate: {len(pipeline['only_in_candidate'])}")
    if judge is not None:
        lines += [
            "",
            f"## Judge regression: {judge['judge']}",
            "",
            f"Reference labels: {', '.join(judge['label_sources'])}. Human labels: {judge['human_labels']}.",
            "Pass is the positive class.",
            "",
            f"- TPR (reference passes accepted): {fmt_rate(judge['overall']['tpr'])}",
            f"- TNR (reference failures caught): {fmt_rate(judge['overall']['tnr'])}",
            f"- Disagreements: {len(judge['disagreements'])}",
        ]
        for d in judge["disagreements"]:
            lines.append(
                f"  - `{d['unit_key']}` reference {d['label']}, judge {d['judge']}. {d['note']}"
            )
    return "\n".join(lines) + "\n"
