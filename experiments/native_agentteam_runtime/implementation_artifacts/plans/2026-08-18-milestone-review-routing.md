# Milestone Review Routing

Status: completed; provider-free verification passed.

## Decision

- Decision ID: `DEC-milestone-review-routing-v1`
- Historical review contracts remain replayable.
- New taskpacks default to `policy.independent_review_mode=milestone`.
- Source merge, push, and release activation remain operator gates.

Independent model review is not a per-task correctness check. Routine workers
must verify their own changes, and the controller must independently execute
the declared deterministic verification. An independent reviewer is reserved
for a substantial L2 milestone boundary or an explicit operator request.

## Routing Contract

Under milestone mode:

- an L0/L1-only milestone has no independent reviewer;
- the taskpack author may declare one reviewer for a substantial L2 milestone;
- that reviewer depends on every pre-review `implementation_worker` or
  `repair_worker` task in the same milestone;
- all of those tasks may execute in parallel before the reviewer becomes ready;
- the reviewer evaluates the final integration code state after all declared
  dependencies have passed controller verification;
- a later repair and re-review belongs to a new milestone or follow-up taskpack;
- an L3 task still stops for semantic architecture authority before normal
  implementation. Its authorized implementation is reviewed at its later
  milestone boundary.

The explicit legacy/task mode remains available for an operator-requested
single-task review. A taskpack without the new policy field keeps historical
task-level semantics so frozen runs can still be validated and replayed.

## Aggregate Review Contract

Milestone review uses `independent_semantic_review.v2`. The controller owns and
the reviewer must echo:

- the ordered reviewed task and attempt identifiers;
- the milestone identifier;
- the final integrated code-state commit;
- one controller-verification record per reviewed task;
- the reviewer identity.

The reviewer remains read-only. Its recommendation remains one of `accept`,
`repair`, `replan`, or `escalate_l3`. Decision-ledger publication binds the
review to the latest integrated acceptance decision while retaining every
reviewed task and attempt in the decision scope.

## Authoring Rules

The taskpack author must not add a reviewer merely because a small task has
tests. It should add one milestone reviewer when the change is cross-cutting,
changes a public or semantic contract, combines several implementation tasks,
or the operator explicitly requests independent review. Missing a reviewer is
not mechanically repaired from natural-language heuristics; the author owns
that semantic choice, while validation owns the declared structure.

## Reviewer Prompt Boundary

Reviewer dispatch uses a dedicated prompt rather than the generic
implementation-worker prompt. It must consume the controller-owned review
contract first, avoid repeating deterministic verification by default, and
expand repository exploration only when the retained evidence is insufficient
for a semantic judgment. No fixed tool-call cap is introduced.

## Acceptance

- legacy v1 single-task reviews remain valid;
- milestone mode rejects reviewers for L0/L1-only milestones;
- milestone mode rejects duplicate reviewers or incomplete dependency coverage;
- v2 binds all reviewed tasks and the final integration code state;
- reviewer and every reviewed implementation agent are distinct;
- status, reports, queue follow-up, and decision records represent both v1 and
  v2 without losing lineage;
- focused review/taskpack tests and the complete provider-free suite pass;
- no paid provider call is required for this implementation task.

## Recorded Outcome

The runtime now supports backward-compatible task review and aggregate
milestone review, defaults directly drafted and Codex-authored taskpacks to
milestone mode, and uses a dedicated reviewer prompt. See
`implementation_artifacts/reports/2026-08-18-milestone-review-routing-result.md`
for the verification record and remaining live-cost question.
