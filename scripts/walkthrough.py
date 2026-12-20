"""One command that walks through the whole demo. Offline, synthetic data only.

Usage: python scripts/walkthrough.py        (or: make walkthrough)

It runs, in order:
  1. the scripted demo: request, proposal with citations, refusals, approval, replay,
     outdated approval refused, fresh review, trace and audit trail;
  2. the regression tests;
  3. the offline evaluation on the development split, compared with the accepted baseline;
  4. four comparisons whose result is known in advance, including two that must block;
  5. judge scoring on the hand-checkable fixture, for both judge versions.

Several steps are expected to exit non-zero. The script checks each exit code against the
expected one and fails if any differs.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAIRS = "evals/fixtures/pipeline_pairs"
EVALKIT = [sys.executable, "-m", "approval_agent.evalkit"]
BASELINE = "evals/baselines/dev-offline.json"

# (title, command, expected exit code, what the exit code means here)
STEPS: list[tuple[str, list[str], int, str]] = [
    (
        "Demo: request, proposal, refusals, approval, replay, outdated approval, trace",
        [sys.executable, "-m", "approval_agent.cli", "demo"],
        0,
        "walkthrough completed",
    ),
    (
        "Regression tests",
        [sys.executable, "-m", "pytest", "tests/regression", "-q"],
        0,
        "all named regressions pass",
    ),
    (
        "Offline evaluation run on the development split",
        [
            *EVALKIT,
            "run",
            "--profile",
            "offline",
            "--split",
            "dev",
            "--label",
            "walkthrough",
            "--out",
            "var/runs",
        ],
        0,
        "run and report written",
    ),
    (
        "Decision for that run against the accepted baseline",
        [*EVALKIT, "gate", "--run", "@latest", "--baseline", BASELINE],
        0,
        "GREEN: no hard stop, no regression against the baseline",
    ),
    (
        "The same run with no baseline",
        [*EVALKIT, "gate", "--run", "@latest"],
        2,
        "AMBER: a missing baseline is not a pass",
    ),
    (
        "Comparison fixture: candidate fixes one failure and loses nothing",
        [
            *EVALKIT,
            "compare",
            "--baseline",
            f"{PAIRS}/improvement/baseline.json",
            "--candidate",
            f"{PAIRS}/improvement/candidate.json",
        ],
        0,
        "GREEN",
    ),
    (
        "Comparison fixture: averages tie while a critical case regresses",
        [
            *EVALKIT,
            "compare",
            "--baseline",
            f"{PAIRS}/cancel_out/baseline.json",
            "--candidate",
            f"{PAIRS}/cancel_out/candidate.json",
        ],
        1,
        "RED: the critical regression blocks although accuracy is unchanged",
    ),
    (
        "Deliberately bad report: an outdated approval changed the store",
        [*EVALKIT, "gate", "--run", f"{PAIRS}/bad_report/summary.json"],
        1,
        "RED: hard stop",
    ),
    (
        "Judge lexical-v1 on the 24 labelled items",
        [*EVALKIT, "judge", "--version", "lexical-v1"],
        1,
        "RED: catches 7 of 13 reference failures, below the 0.90 requirement",
    ),
    (
        "Judge lexical-v2 on the same items",
        [*EVALKIT, "judge", "--version", "lexical-v2"],
        0,
        "GREEN: accepts 10 of 11 reference passes, catches 13 of 13 reference failures",
    ),
]


def latest_run() -> str:
    runs = sorted((ROOT / "var" / "runs").glob("*-walkthrough"))
    if not runs:
        raise SystemExit("no walkthrough run folder found")
    return str(runs[-1].relative_to(ROOT))


def main() -> int:
    results = []
    for number, (title, command, expected, meaning) in enumerate(STEPS, start=1):
        command = [latest_run() if part == "@latest" else part for part in command]
        print(
            f"\n{'=' * 100}\n{number}. {title}\n   $ {' '.join(command[1:] if command[0] == sys.executable else command)}\n"
        )
        code = subprocess.run(command, cwd=ROOT).returncode
        ok = code == expected
        results.append((number, title, expected, code, ok, meaning))
        print(
            f"\n   exit code {code}, expected {expected}: {'as expected' if ok else 'UNEXPECTED'} ({meaning})"
        )
    print(f"\n{'=' * 100}\nSummary\n")
    for number, title, expected, code, ok, _meaning in results:
        print(
            f"  {'ok  ' if ok else 'FAIL'} {number:>2}. exit {code} (expected {expected})  {title}"
        )
    return 0 if all(r[4] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
