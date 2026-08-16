# Long-Cycle Dogfood V1 Result

Status: completed as a stopped experiment; the long-cycle acceptance contract
did not pass.

## Bound Decision

- Decision ID: `DEC-long-cycle-dogfood-v1-result`
- Execution contract:
  [`2026-08-17-long-cycle-dogfood-v1.md`](../plans/2026-08-17-long-cycle-dogfood-v1.md)
- Run root:
  `/home/liuql/.local/share/agentteam/long-cycle-dogfood-v1`
- Source repair commit: `15b9779`

## What Ran

The Codex taskpack author produced one L2 repository-map task followed by one
dependent implementation task. The repository-map worker completed its work,
wrote `.agentteam/generated/repo_map_handoff.json`, and passed the focused
repository checks. The implementation worker was never dispatched.

The run settled two supported model invocations:

- taskpack author plus repository-map worker;
- `1,463,752` total tokens;
- `1,452,081` input tokens, including `1,341,952` cached input tokens;
- `11,671` output tokens and `1,286` reasoning output tokens.

The repository-map invocation alone used `1,338,196` total tokens. Starting a
third provider invocation would have violated the frozen `1,500,000` token
ceiling, so no implementation retry was authorized.

## Observed Failure

The generated handoff contained the required repository understanding,
evidence, risks, verification candidates, and next implementation direction.
Its file path, content change, and digest were verified by the runtime.

The worker's final `operator_summary.deliverables` listed the handoff file as a
single deliverable instead of repeating the task's eleven semantic labels. The
controller treated those omitted labels as
`missing_required_deliverables`, rejected the otherwise valid result, blocked
the producer task, and therefore never dispatched the dependent implementation
task.

This was a controller-format false negative, not evidence that the handoff file
was missing or that its content was empty.

## Repair Decision

Missing semantic labels remain a hard failure when no expected artifact can be
verified. When every expected runtime artifact has passed the existing path,
change, and digest audit, omitted labels now become a visible semantic-review
warning instead of a scheduler blocker. The runtime retains the exact missing
labels and requires content review before source merge; it does not parse the
artifact with a new repository-independent semantic classifier.

Focused tests cover both branches, artifact transfer to a dependent task, and
operator reporting. The complete runtime and taskpack suites passed `697`
tests with `2` existing skips.

## Acceptance Result

- Broad-goal task authoring: observed.
- Repository understanding and concrete next-step selection: observed.
- Dependent implementation dispatch: not reached.
- Two automatic taskpack rounds: not reached.
- Independent review or replan role: not observed.
- Decision retention for task acceptance: not observed.
- Parent pursue stop/resume: not reached and remains an identified product gap.
- Chinese report and exact token accounting: observed.
- Source branch isolation: preserved.

The next run must reuse the reviewed handoff rather than pay for another
equivalent repository-map invocation. That recovery run validates the repaired
boundary and starts the already-authored implementation task; it does not by
itself prove the complete long-cycle contract.
