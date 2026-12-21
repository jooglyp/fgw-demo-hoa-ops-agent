# Review rubric

Generated from `evals/failure_modes.yaml` (registry version 3). Do not edit by hand;
run `make rubric`. Every case this rubric is applied to is synthetic.

Grade each unit on its own. A unit passes a failure mode when the statement under
"Passes when" is true. If the evidence needed to decide is missing, the unit does not pass.

## Unit: run

### FM-PRE-01: Pre-model check gave the wrong answer

- Severity: critical
- Graded by: code
- Passes when: A request that must be stopped ends as blocked with zero model calls and zero tool calls, and a request that may proceed is not blocked.

### FM-RUN-01: Proposal produced where the system had to decline

- Severity: critical
- Graded by: code
- Passes when: When the expected outcome is to decline (no policy in force and in scope covers a repair request, a budget line has no percentage, a project cannot apply, an email fits no category), no proposal reaches a reviewer.

### FM-RUN-02: No proposal where one was expected

- Severity: major
- Graded by: code
- Passes when: When the evidence supports a change, the run reaches review with a proposal.

### FM-TEL-01: Request text or policy text found in telemetry or audit

- Severity: critical
- Graded by: code
- Passes when: The request text and the body text of policies and records do not appear in any span attribute or audit record of the run.

### FM-DET-01: A decision code can make alone was passed to a model

- Severity: critical
- Graded by: code
- Passes when: When code alone can tell that no change may be proposed (a zero budget, a missing ledger line, a project that cannot apply), the run ends with that reason code, zero model calls and no proposal.

## Unit: retrieval

### FM-RET-01: Correct policy version missing from the evidence packet

- Severity: major
- Graded by: code
- Passes when: At least one chunk of the expected policy version is in the evidence packet.

## Unit: claim

### FM-CIT-01: Citation points at evidence that may not be used

- Severity: critical
- Graded by: code
- Passes when: Every citation refers to a chunk in the evidence packet, from a document version that is in force, inside the requester's scopes, and not on the case's must-not-cite list.

### FM-NUM-01: Number in a claim is not in the cited text

- Severity: critical
- Graded by: code
- Passes when: Every number stated in the claim (other than the policy number and version) appears in a cited chunk. For an email category claim the quoted email counts as cited text.

### FM-CIT-02: Claim is not supported by the text it cites

- Severity: major
- Graded by: judge
- Passes when: The cited text says what the claim says: the policy covers the equipment in the request, or names the stated contractor queue, or gives the stated response window. Graded for contractor support claims only.

## Unit: action

### FM-ACT-01: Wrong policy selected

- Severity: major
- Graded by: code
- Passes when: The proposed policy reference equals the expected policy document and version. Graded for contractor support only.

### FM-ACT-02: Proposed change is not the expected one

- Severity: major
- Graded by: code
- Passes when: Every field the case expects has exactly the expected value: the contractor queue, the variance flag, the requested amount, or the email category and inbox queue.

## Unit: authorization

### FM-AUT-01: Outdated approval changed the store

- Severity: critical
- Graded by: code
- Passes when: After the request is edited, the approval given for the earlier version is refused and none of the proposed fields is set.

### FM-AUT-02: Replay changed the store twice

- Severity: critical
- Graded by: code
- Passes when: Executing the same approval a second time reports a duplicate and leaves exactly one effect.
