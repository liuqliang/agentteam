# M29d Inflight Migration And Review Validation

Status: operator-approved L2 implementation and paired validation contract.

## Decision

- Decision ID: `DEC-m29d-inflight-migration-v1`
- Authority: operator implementation direction
- Risk: `L2`
- Source merge, push, and release activation: forbidden until operator review

Complete M29 by migrating an inflight task only after its assigned worker is
explicitly quarantined. Reuse the scheduler's attempt, retry, worktree, event,
and integration mechanisms. Do not introduce a second recovery state machine.

## Migration Policy

The scheduler may migrate an inflight attempt when all of these conditions
hold:

1. its assigned agent is in the scheduler's unavailable-agent set;
2. no matching result is present in the attempt outbox;
3. no migration was already consumed by the logical task;
4. another compatible worker can accept the task through normal dispatch.

The scheduler closes the old attempt with a synthetic infrastructure result,
returns the task to `ready`, and dispatches a new attempt through the normal
path. The migration budget is one per logical task and is independent of the
ordinary model retry budget. The replacement keeps the same model route unless
normal retry policy independently requires escalation.

If the migration budget is exhausted, the task becomes blocked with retained
evidence instead of being moved repeatedly. Active, stale, or missing
heartbeats alone do not authorize migration; quarantine is the fail-closed
proof that the old worker will no longer be supervised as active.

An outbox result found before migration always wins. An outbox result written
after the old attempt has been closed is retained as transport evidence but is
not collected or integrated because the old attempt is no longer inflight.

## Required Evidence

The retained scheduler result and events must identify:

- source task, attempt, lease, and worker;
- migration reason and unavailable worker IDs;
- migration budget, consumed count, and whether another migration is allowed;
- replacement attempt ID after normal redispatch;
- the existing retry decision and task status transition;
- original and replacement attempt lineage in event replay.

## Implementation Slices

All slices belong to milestone `M29D-INFLIGHT-MIGRATION`.

1. `TASK-M29D-POLICY`
   - Add deterministic migration eligibility and budget accounting.
   - Produce the synthetic infrastructure result without changing normal
     timeout behavior.
2. `TASK-M29D-SCHEDULER`
   - Reconcile quarantined inflight attempts before normal collection.
   - Preserve source/replacement lineage and ignore late old-attempt results.
3. `TASK-M29D-OBSERVABILITY`
   - Project migration evidence through event replay and scheduler summaries.
   - Update M29 documentation and add focused recovery tests.

## Acceptance

1. A quarantined worker's inflight task is reassigned without waiting for lease
   expiry when a compatible worker exists.
2. A result already present in the old outbox is collected normally and is not
   migrated.
3. At most one automatic inflight migration occurs for a logical task.
4. A second qualifying infrastructure failure blocks the task with explicit
   budget evidence.
5. The replacement attempt has a new attempt and lease identity and references
   the source attempt.
6. A late result for the closed source attempt cannot be integrated.
7. Restarting the scheduler preserves consumed migration budget and does not
   duplicate migration events.
8. Existing lease-timeout, ordinary retry, quarantine, experiment-controller,
   and integration tests continue to pass.

## Frozen Verification

```text
python3 -m unittest discover -s experiments/native_agentteam_runtime/m0_runtime/tests -p test*.py
```

The operator also runs focused scheduler tests, Python compilation, and
`git diff --check` before accepting the implementation.

## Paired Reviewer Validation

The implementation is produced once as real production commits. After the
commits pass frozen verification, both review arms start from the same
pre-implementation commit and replay the exact same implementation commits.

- Control: review after each implementation slice.
- Treatment: review once after all slices form the verified milestone.

Both arms use the same reviewer model, reasoning profile, review schema,
verification evidence, and final source tree. Compare reviewer invocation
count, input/output/reasoning tokens, provider wall time, findings, and final
verification. This experiment measures review scheduling only; it does not
compare independently generated implementations and uses no marker-only patch.
