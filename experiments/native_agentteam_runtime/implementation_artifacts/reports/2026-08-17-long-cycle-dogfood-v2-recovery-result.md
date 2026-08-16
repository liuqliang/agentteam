# Long-Cycle Dogfood V2 Recovery Result

Status: completed recovery run; partial acceptance followed by operator review
and repair.

## Bound Decision

- Decision ID: `DEC-long-cycle-dogfood-v2-recovery-result`
- Contract:
  [`2026-08-17-long-cycle-dogfood-v2-recovery.md`](../plans/2026-08-17-long-cycle-dogfood-v2-recovery.md)
- Run root:
  `/home/liuql/.local/share/agentteam/long-cycle-dogfood-v2-recovery`
- Recovered feature commit: `95550c8`
- Evidence-boundary repair commit: `9e44e14`

## Execution Result

The controller seeded the reviewed v1 `repo_map_handoff.v1` payload into the
new immutable runtime-artifact store. Its record retained the original producer
task ID, authority decision, byte count, and SHA-256. The repository-map task
was treated as completed, so no repository-map model invocation ran.

One `implementation_worker` invocation ran on `gpt-5.6-sol` with high
reasoning. It implemented an opt-in parent-loop recovery path:

1. `agentteam continue --run-dir <latest-run>` settles the stopped frozen run;
2. `agentteam pursue --resume --taskpack-id <pursue-id>` validates the persisted
   recap, goal memory, run paths, round cursor, original goal, and total-round
   budget;
3. only the next unexecuted round is submitted, carrying the latest verified
   integration baseline;
4. inconsistent or still-stopped state fails closed;
5. the recap and compact terminal output retain both recovery commands and the
   no-repeat recovery facts.

The worker changed only `agentteam.py`, its pursue regression tests, and the
declared ignored report artifact. Operator review added the command reference
and compact terminal guidance.

## Runtime Blocker

Worker validation accepted the result, but the historical runtime did not
apply the patch to its isolated integration baseline. The worker correctly
reported two unresolved evidence items: a future provider-backed live recovery
replay and one then-observed repository-wide host error. The generic L2 policy
treated any `missing_evidence` as an integration hard gate, so verification was
never requested and the task was marked blocked.

This repeated the architecture problem seen in v1: the controller converted a
semantic review concern into a process blocker before deterministic integration
verification could run. Operator commit `9e44e14` changes the default boundary:

- L2 incomplete evidence remains visible in events and reports but may proceed
  through isolated integration verification;
- L3 incomplete evidence remains a hard integration gate;
- scope, artifact, Git, permission, deterministic verification, source merge,
  push, and release gates are unchanged.

## Verification

After operator application and review:

- focused pursue suite: `22` passed;
- focused evidence-boundary tests: `4` passed;
- combined runtime and taskpack suites: `700` passed, `2` skipped;
- frozen repository-wide discovery: `1,262` passed, `7` skipped;
- `compileall` and `git diff --check`: passed.

The worker's earlier `/usr` inventory-bound error did not reproduce in the
reviewed source worktree and was not caused by the patch.

## Cost Result

The single implementation invocation settled:

- `6,353,058` total tokens;
- `6,317,110` input tokens;
- `6,160,640` cached input tokens;
- `35,948` output tokens;
- `9,230` reasoning output tokens;
- `1,101` seconds wall time.

This exceeded the frozen `1,500,000` ceiling by `4,853,058` tokens. Limiting the
run to one provider invocation prevented retries but did not bound that
invocation's cumulative context. The result is valid cost evidence, not an
authorized budget success. No additional provider call was launched.

## Acceptance

- Reviewed handoff reuse without a second repo-map model call: passed.
- Dependent implementation dispatch: passed.
- Expected artifact and changed-file reconciliation: passed.
- Automatic isolated integration and frozen verification: did not pass in the
  historical run because the old L2 evidence rule blocked before verification.
- Operator review and independent source verification: passed.
- Source branch unchanged before operator review: passed.
- Token ceiling: failed.
- Full multi-round pursue and live stop/continue/resume replay: not performed.

The recovered feature is accepted as reviewed code, but neither v2 nor v1 is a
successful full long-cycle sample. A later live replay must be separately
budgeted and must not use this run as evidence that per-invocation token cost is
controlled.
