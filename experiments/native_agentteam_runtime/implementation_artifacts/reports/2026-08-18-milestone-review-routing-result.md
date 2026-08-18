# Milestone Review Routing Result

Status: passed provider-free implementation verification.

## Result

AgentTeam no longer models independent review as the default correctness check
for every newly authored task. Directly drafted and Codex-authored taskpacks
now default to `policy.independent_review_mode=milestone`:

- L0/L1 workers implement and self-test without a separate model reviewer;
- controller-owned verification, diff auditing, scope enforcement, and
  integration remain mandatory;
- a taskpack author may declare one reviewer for a substantial L2 milestone;
- that reviewer waits for every pre-review implementation/repair task in the
  milestone and reviews their final integration code state once;
- L3 implementation remains blocked behind semantic architecture authority.

Historical taskpacks without the policy field retain v1 task-review behavior.
An explicit `task` mode remains available when the operator asks for one small
task to receive independent review.

## Runtime Contract

Milestone review uses `independent_semantic_review.v2`. Its controller-owned
contract binds ordered task IDs, attempt IDs, per-task verification evidence,
the milestone, and the final integration HEAD. Decision publication retains
every reviewed task and attempt in scope and rejects a reviewer identity that
matches any implementation agent.

The Codex adapter now emits a dedicated reviewer prompt. It omits generic
implementation, verification-addition, permission, and operator-summary
instructions. Repository context is an optional locator rather than a
mandatory first read, and deterministic Controller checks are not repeated by
default. No fixed tool-call cap was added.

Status, operator reports, follow-up queues, checkpoint events, and decision
records accept both v1 task reviews and v2 milestone reviews.

## Verification

- independent-review regressions: `16` passed;
- complete `test_taskpack` module: `408` tests, `2` skipped;
- complete `test_m0_runtime` module: `299` passed;
- complete provider-free discovery: `1,289` tests, `7` skipped in `176.554s`;
- Python compilation and `git diff --check`: passed;
- provider calls: `0`.

## Remaining Validation

This result proves routing, lineage, compatibility, prompt selection, and
provider-free behavior. It does not yet prove token reduction in a real model
run. The next paid comparison should reuse one frozen substantial task and
compare the old task-shaped reviewer prompt with the new milestone prompt,
reporting total input, cached input, uncached input, tool calls, wall time, and
review quality. No further paid smoke run is justified before that matched
comparison is frozen.

Source merge, push, and release activation were not performed.
