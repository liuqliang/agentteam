# Independent Review Live Test v2

Status: frozen for provider-backed execution.

## Decision

- Decision ID: `DEC-independent-review-live-v2`
- Parent authority: `DEC-long-cycle-independent-review-dogfood-v1`
- Target repository: an isolated worktree at the current AgentTeam source HEAD
- Source merge, push, release activation, and destructive cleanup: operator only

This run tests the repaired independent-review execution path. It does not
authorize an architecture change or a broad framework audit.

## Question

Can the runtime execute an implementation worker and a distinct read-only
reviewer in sequence, bind the review to the exact integrated implementation
state and controller verification, retain the resulting decision, and expose
the latest recommendation through `agentteam status`?

## Bounded Change

The implementation worker may change only:

- `experiments/native_agentteam_runtime/m0_runtime/agentteam_runtime/agentteam.py`
- `experiments/native_agentteam_runtime/m0_runtime/tests/taskpack_test_cases_reporting.py`

The worker must add a compact `independent_review` object to the structured run
status when a completed scheduler step contains a valid independent review.
The text status must print one concise line containing the recommendation,
reviewed task, reviewed attempt, and review decision ID. Runs without a review
must keep their current output. Focused regression coverage is required.

The reviewer must not change repository files. It must inspect the isolated
integration code state, task intent, diff, worker evidence, and
controller-owned verification, then return exactly one lineage-bound
recommendation: `accept`, `repair`, `replan`, or `escalate_l3`.

## Execution

- Taskpack: `independent-review-live-v2`
- Provider roles: one `implementation_worker`, then one `reviewer`
- Taskpack author and repository-map roles: intentionally omitted
- Model routing: adaptive, with both tasks classified as `L1`
- Maximum inflight attempts: `1`
- Maximum attempts per task: `1`
- Provider timeout: `1,200` seconds
- Maximum provider invocations: `2`
- Retries and automatic follow-up rounds: forbidden
- Settled token observation boundary: `3,000,000` tokens

The two required role invocations are pre-authorized. The token boundary is an
observation threshold because authoritative usage is known only after an
invocation settles; an already-running invocation is not interrupted. No third
provider invocation may be launched.

## Controller Verification

The frozen controller runs only the focused status regression in the isolated
integration worktree. The operator runs the complete provider-free suite before
deciding whether to integrate the candidate into the source branch.

## Acceptance

The live test passes only when all of the following are true:

1. implementation and review use different agent IDs and separate provider
   invocation records;
2. the implementation diff stays within the two frozen files and passes the
   focused controller verification;
3. the reviewer makes no repository changes;
4. the retained review names the exact implementation task, attempt, integrated
   commit, and controller-verification evidence it inspected;
5. the runtime persists the review artifact and review decision;
6. `agentteam status` projects the retained recommendation without adding noise
   to runs that have no review;
7. provider token usage is complete and attributable by role;
8. no source merge, push, or release activation occurs before operator review.

A rejected candidate, invalid review, timeout, provider failure, or observation
threshold overrun is a valid failed result and must remain visible. The
operator must not manufacture a passing review artifact.
