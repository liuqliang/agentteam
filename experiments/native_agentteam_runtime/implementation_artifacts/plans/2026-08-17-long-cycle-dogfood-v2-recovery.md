# Long-Cycle Dogfood V2 Recovery

Status: executed; useful implementation recovered, but the complete recovery
acceptance contract did not pass.

Execution evidence and operator disposition are recorded in
[`2026-08-17-long-cycle-dogfood-v2-recovery-result.md`](../reports/2026-08-17-long-cycle-dogfood-v2-recovery-result.md).

## Authority

- Decision ID: `DEC-long-cycle-dogfood-v2-recovery`
- Parent result: `DEC-long-cycle-dogfood-v1-result`
- Runtime repair commit: `15b9779`
- Source merge, push, and release activation: operator only

## Purpose

Continue the useful work selected by v1 without paying for a second equivalent
repository-map invocation. This run validates that a controller-verified
runtime artifact can cross the repaired semantic boundary and unblock the
already-authored implementation task.

This is a recovery run, not a replacement success claim for the original
multi-round experiment.

## Inputs

- Reuse the frozen v1 taskpack as immutable source history.
- Mark only its repository-map producer as already completed for the recovery
  copy.
- Seed the exact reviewed v1 `repo_map_handoff.v1` payload into the new run's
  immutable runtime-artifact store, bound to the original producer task ID.
- Execute the existing dependent implementation task against source commit
  `15b9779` or a documented descendant containing only reviewed preparation.

No model may regenerate the repository map in this recovery run.

## Execution Envelope

- Work root:
  `/home/liuql/.local/share/agentteam/long-cycle-dogfood-v2-recovery`
- Provider-backed tasks: at most one implementation-worker invocation
- Settled aggregate model ceiling: `1,500,000` tokens
- Wall-time ceiling: `1,800` seconds
- Existing machine resource controls remain active
- Source merge, push, release activation, and destructive cleanup are forbidden

## Acceptance

1. The seeded handoff digest and producer binding are retained in the runtime
   artifact manifest.
2. The dependent implementation task is dispatched without a repository-map
   model call.
3. Missing semantic summary labels, if any, remain visible but do not block a
   verified expected artifact.
4. Any code patch is applied only to the isolated integration baseline and
   passes the frozen verification command before the task is done.
5. The final report states the concrete change, evidence, unresolved risks,
   integration state, and exact provider token usage.
6. The target source branch remains unchanged until operator review.

After this recovery run, the operator reviews the patch and decides whether a
new full pursue exercise is justified. The recovery run must not fabricate a
second taskpack round or claim parent-loop recovery.
