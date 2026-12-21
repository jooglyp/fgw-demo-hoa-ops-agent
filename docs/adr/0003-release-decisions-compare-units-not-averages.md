# ADR 0003: Release decisions compare graded units, and a missing baseline is not a pass

Status: accepted, implemented and tested.

## Context

A change to a prompt, a retrieval setting or a model can improve the average and still break a case that matters. An average over about a hundred synthetic cases also moves by a point or two for reasons that are noise. Two more traps showed up while building the evaluation:

- with no baseline to compare against, a comparison has nothing to fail on, and "no regressions found" reads like a pass;
- a judge that grades model output is itself a program that can regress, and replaying it on the same outputs shows only that it is repeatable.

## Decision

1. **Failure modes first.** `evals/failure_modes.yaml` lists what can go wrong, each with a severity and a grader (code, judge or human). The rubric and the list of checks are generated from it.
2. **Stable unit keys.** Every graded unit has a key made of the case id and the unit inside the case, for example `case-041::claim:contractor_queue`. Keys do not depend on run order or on text, so two runs can be compared unit by unit.
3. **Three results.** GREEN means every required comparison passed. AMBER means a required comparison could not be decided: no accepted baseline, units present on one side only, a rate with a zero denominator, a missing reference label or a pending owner review. RED means a hard stop fired or a configured regression occurred. RED wins over AMBER. AMBER and RED exit non-zero.
4. **Hard stops.** One failing unit on a critical failure mode is RED, whatever the averages say. A unit that should have been graded and has no verdict counts as a failure.
5. **Paired comparison.** Against the accepted baseline, a critical unit that passed before and fails now is RED even if the same number of other units improved.
6. **Baselines are accepted by a named person.** A baseline file records who accepted it and when. The release check requires the owner's name there.
7. **Judge checked separately.** The judge is scored on a small frozen set with reference labels, reporting how many reference passes it accepts and how many reference failures it catches, with denominators and 95 percent Wilson intervals. Pass is the positive class. Label provenance is stated, and labels written during the build are not reported as human calibration.

## Alternatives considered

- **One overall score with a threshold.** Easy to read, and it hides exactly the cases described above.
- **Treat "no baseline" as GREEN for the first run.** Then the first run is never reviewed. The first baseline has to be looked at and accepted.
- **Use the local model as the judge for release decisions.** There are no independent human labels to calibrate it against yet, so it is marked not applicable with a date and a reason in `evals/gates.yaml`.

## Consequences

- The first run of a new configuration is AMBER until someone accepts a baseline.
- Thresholds are written down with the reasoning for each number in `evals/gates.yaml`, so a change to a threshold is a reviewed diff.
- Small samples are reported with intervals. Several differences in the retrieval comparison are inside the intervals and are reported as "no measurable difference".

## Evidence

`tests/evals/test_comparisons.py` runs three frozen pairs: an improvement (GREEN), a pair whose averages tie while a critical unit regresses (RED), and a report with missing results (RED). `tests/evals/test_runner_and_review.py` covers the judge fixture and the review view.
