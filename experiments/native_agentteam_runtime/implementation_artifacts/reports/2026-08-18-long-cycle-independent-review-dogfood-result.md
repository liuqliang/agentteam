# Long-Cycle Independent Review Dogfood Result

Status: the provider-backed dogfood stopped before the reviewer invocation, so
the frozen live acceptance contract did not pass. The worker candidate was
retained, independently reviewed by the operator, repaired, and integrated
into the source branch with provider-free regression evidence.

## Bound Decision

- Decision: `DEC-long-cycle-independent-review-dogfood-v1`
- Frozen contract:
  [`2026-08-18-long-cycle-independent-review-dogfood.md`](../plans/2026-08-18-long-cycle-independent-review-dogfood.md)
- Work root:
  `/home/liuql/.local/share/agentteam/long-cycle-independent-review-v1`
- Run: `long-cycle-independent-review-v1`
- Worker candidate commit after operator materialization: `504eff2`
- Operator repair commit: `5659776`
- Source merge: performed only by the operator after review
- Push and release activation: not performed

## Live Execution Outcome

The run launched exactly three provider invocations: taskpack author,
repository mapper, and implementation worker. The repository-map artifact was
accepted with digest
`acb1ca20dcc3e884d93ac396348078b8072a952230b16900a4c117a8aef7abac`.
The implementation worker produced a substantive ten-file patch implementing
the independent-review stage and focused tests.

The implementation task was then rejected as `diff_mismatch`. Its declared and
actual changed-file sets matched exactly. The only mismatch was that the
taskpack author put these existing directories in
`expected_output_artifacts`:

- `experiments/native_agentteam_runtime/m0_runtime`
- `experiments/native_agentteam_runtime/m0_runtime/tests`

The diff auditor correctly could not find directory names in the changed-file
set. The reviewer task also remained permanently blocked because the authored
contract used role `semantic_reviewer`, work type `audit`, and blocker
`isolated_integration_and_controller_verification_required`, while the worker
candidate recognized only `reviewer` and `code_reviewer`. The dependency edge
already represented the required ordering, so the blocker was redundant.

No reviewer provider invocation ran, no independent recommendation was
retained, no second pursue round was launched, and the run stopped with one
done task and two blocked tasks. This is a valid failed dogfood result, not a
successful independent-review sample.

## Operator Review And Repair

The worker patch was materialized in an isolated review worktree before it
touched the source branch. Its core design was retained:

- a strict lineage-bound `independent_semantic_review.v1` result;
- four recommendations: `accept`, `repair`, `replan`, and `escalate_l3`;
- identity checks that prevent an implementation worker from reviewing its
  own result;
- exact reviewed code-state and controller-verification binding;
- immutable run artifact and decision-ledger persistence;
- scheduler authorization of only recommendation-compatible next work;
- Chinese completion reporting and follow-up queue projection;
- operator-only source merge, push, and release gates.

Operator review found and repaired four executable defects:

1. taskpack authoring now canonicalizes `semantic_reviewer` and
   `code_reviewer` to the internal `reviewer` role and routes it to the balanced
   model profile;
2. the redundant structural blocker is removed, while unknown real blockers
   still fail closed;
3. existing directories cannot be frozen as required output files, and model
   output that repeats a write-scope directory is deterministically discarded;
4. reviewer results use a separate read-only validation path: they must
   complete with no repository changes and satisfy the strict review schema,
   but are not rejected for lacking implementation-worker deliverables.

The reviewer output is runtime-owned. Taskpack canonicalization therefore sets
`expected_output_artifacts=[]`, uses one compact
`independent_semantic_review` deliverable, and lets the controller persist the
review outside the source diff.

## Verification

The original candidate, once committed in the review worktree so nested test
copies could see it, passed `1,276` tests with `7` skips. After operator repair:

- focused independent-review and routing tests: `28` passed;
- real failed taskpack copied and canonicalized: validation accepted;
- scheduler-level dispatch/collect regression: reviewer dispatched, read-only
  result accepted, task completed, review artifact retained;
- Python compilation: passed;
- `git diff --check`: passed;
- full discovery: `1,280` tests passed, `7` skipped, no failures, `178.990s`.

No provider call was used for the repair or final verification.

## Provider Usage

Provider terminal records are the token authority.

| Role | Model | Total | Input | Cached input | Uncached input | Output | Reasoning | Wall time |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| taskpack author | `gpt-5.6-terra` medium | 311,136 | 304,806 | 277,504 | 27,302 | 6,330 | 765 | 140s |
| repo map | `gpt-5.6-luna` medium | 1,324,068 | 1,314,565 | 1,241,344 | 73,221 | 9,503 | 1,350 | 261s |
| implementation | `gpt-5.6-sol` high | 7,117,572 | 7,076,975 | 6,889,728 | 187,247 | 40,597 | 12,145 | 1,030s |
| **aggregate** | | **8,752,776** | **8,696,346** | **8,408,576** | **287,770** | **56,430** | **14,260** | **1,431s** |

The settled total exceeded the `4,000,000` observation boundary because the
ordinary pursue loop cannot interrupt one already-running invocation using
usage that is only authoritative after settlement. No additional invocation
was launched after the overrun became visible.

The implementation invocation performed 43 commands and 13 file-change
operations, with 12 commands before its first change. It emitted 608,597
characters of command output and referenced `two_phase_scheduler.py` in 15
commands. The repo-map invocation alone consumed 1,324,068 tokens.

The preceding matched treatment used 1,637,955 tokens for one implementation
worker. This sample used 7,117,572 for a broader cross-cutting implementation
worker despite the compact worker view. Therefore the earlier reduction is not
a stable task-independent guarantee. Context shaping remains useful, but task
breadth, repeated exploration, and model behavior still dominate cost.

## Acceptance Assessment

- separate provider roles executed: yes;
- substantive scope-valid candidate patch produced: yes;
- independent reviewer provider invocation executed: no;
- lineage-bound reviewer recommendation retained: no;
- frozen live integration and verification completed: no;
- operator-isolated review and full provider-free verification completed: yes;
- completed provider invocation repeated: no;
- token usage complete and attributable by role: yes;
- source remained unchanged until operator review: yes;

The live dogfood acceptance contract remains open. Repeating the paid run now
would add little information: the observed structural failures have deterministic
regression coverage, while the cost boundary was already exceeded. A future
provider-backed sample should be a new long-cycle task using the repaired
runtime, not a replay whose sole purpose is to turn this report green.

## Retained Evidence

- Final run report:
  `/home/liuql/.local/share/agentteam/long-cycle-independent-review-v1/runs/long-cycle-independent-review-v1/reports/final_report.md`
- Scheduler state:
  `/home/liuql/.local/share/agentteam/long-cycle-independent-review-v1/runs/long-cycle-independent-review-v1/state/two_phase_scheduler_state.json`
- Candidate patch:
  `/home/liuql/.local/share/agentteam/long-cycle-independent-review-v1/runs/long-cycle-independent-review-v1/attempts/TASK-LONG-CYCLE-INDEPENDENT-REVIEW-002-ATTEMPT-001/worktree.patch`
- Taskpack author terminal:
  `/home/liuql/.local/share/agentteam/long-cycle-independent-review-v1/drafts/.long-cycle-independent-review-v1-author/model_invocations/INV-62f7621e58884e099b0e017488f2c26f/terminal.json`
- Repo-map terminal:
  `/home/liuql/.local/share/agentteam/long-cycle-independent-review-v1/runs/long-cycle-independent-review-v1/model_invocations/INV-1cfc3d3224be4142bdc898b37e812327/terminal.json`
- Implementation terminal:
  `/home/liuql/.local/share/agentteam/long-cycle-independent-review-v1/runs/long-cycle-independent-review-v1/model_invocations/INV-f9181eaf357e4e2ba8c5d378c357e074/terminal.json`
