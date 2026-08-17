# Long-Cycle Token Reduction V1 Treatment Result

Status: passed one matched provider-backed treatment. The result is strong
within-instance engineering evidence, not a randomized or cross-task causal
estimate.

## Bound Decision

- Decision: `DEC-long-cycle-token-reduction-v1-treatment`
- Frozen contract:
  [`2026-08-17-long-cycle-token-reduction-v1-treatment.md`](../plans/2026-08-17-long-cycle-token-reduction-v1-treatment.md)
- Historical invocation: `INV-851a5e53e3d44cc18c79ca67f48ba185`
- Treatment invocation: `INV-be0a1da44cff43a2882d3c00236a8c1f`
- Treatment provider calls: exactly `1`
- Model and reasoning profile: `gpt-5.6-sol`, `high`
- Source merge, push, and release activation: not performed

The first local CLI launch omitted `--daemon-run-until-idle` and failed during
argument/preflight handling. It created no invocation directory and consumed no
provider call. The corrected command produced the single treatment invocation
listed above; no retry was launched.

## Input Integrity

The treatment retained the frozen taskpack digest
`8163311665f28cdde05af578958c0f16ca98b1d7d09830cc8a23722260baf093`
and the reviewed repo-map handoff digest
`e1bb393ab82b17e16be388601c47cbad0876bba88837a81df0c2f2aba2cb9a29`.
It used one implementation worker, one attempt, a 1,800-second worker timeout,
and no provider predecessor or resumed provider session.

The historical worker started from `b317304`; the treatment target started
from `15b9779`. Their `experiments/native_agentteam_runtime/m0_runtime` trees
are byte-for-byte identical. The later historical commit adds or updates four
experiment planning/report documents, including a one-line status change in a
document available to the worker. This documentation difference is a residual
historical-control confound and prevents describing the comparison as exact
randomized A/B evidence.

The treatment actually received `repo_context_worker_view.v1`: all 8 selected
files remained visible, 12 of 75 candidate tests were included, 63 candidate
tests were summarized as omitted, and a pointer to the complete context was
retained.

## Provider Usage

| Metric | Historical | Treatment | Change |
| --- | ---: | ---: | ---: |
| Total tokens | 6,353,058 | 1,637,955 | -74.22% |
| Input tokens | 6,317,110 | 1,616,357 | -74.41% |
| Cached input tokens | 6,160,640 | 1,528,320 | -75.19% |
| Uncached input tokens | 156,470 | 88,037 | -43.74% |
| Output tokens | 35,948 | 21,598 | -39.92% |
| Reasoning tokens | 9,230 | 6,731 | -27.07% |
| Wall time | 1,101 s | 462 s | -58.04% |

Provider terminal usage is the token authority. Treatment total usage was
`1,637,955` tokens: `1,616,357` input and `21,598` output. The result exceeds
the preregistered 20% practical-reduction threshold by a wide margin.

## Execution Profile

| Proxy | Historical | Treatment | Change |
| --- | ---: | ---: | ---: |
| Completed tool operations | 67 | 25 | -62.69% |
| Commands | 57 | 19 | -66.67% |
| File changes | 10 | 6 | -40.00% |
| Commands before first change | 30 | 6 | -80.00% |
| Command-output characters | 301,101 | 220,397 | -26.80% |
| Largest single command result | 43,700 | 54,159 | +23.93% |

The worker reached implementation much earlier and repeated the primary source
path 7 times instead of 19. The largest individual source read grew, so the
result supports reducing cumulative repeated exploration, not enforcing that
every command output must be small.

## Quality Review

The worker selected the same high-impact gap as the historical run: durable
continuation of a stopped bounded `pursue` loop without repeating completed
taskpacks. Its isolated patch:

- adds opt-in `pursue --resume` behavior;
- validates pursue identity, goal, work root, persisted round cursor, goal
  memory, and remaining round budget;
- submits only the next deterministic taskpack;
- propagates the previous integration baseline into that next round;
- fails closed through an operator gate when persisted state conflicts;
- records recovery facts in the recap;
- adds two focused regression tests.

The implementation differs from the historical candidate in one semantic
detail. The historical candidate required the operator to settle the latest
stopped run with `agentteam continue` before resuming the parent loop. The
treatment candidate reconstructs the stopped run report and advances directly
to the next deterministic round. The frozen taskpack did not require one of
these policies specifically; both preserve public commands and avoid replaying
completed rounds. The treatment behavior therefore satisfies the frozen
acceptance contract, but choosing one policy for production remains a separate
operator review decision.

Verification evidence:

- worker focused `pursue` suite: 22 passed;
- worker-added continuation replay: 2 passed;
- controller frozen discovery: 1,261 passed, 7 skipped, exit code 0;
- candidate diff audit: matched declared scope;
- generated report artifact: retained and digest-verified;
- isolated integration commit: `6ea8aa741fe155002c328127941dfc9c70b0ead8`;
- target worktree: detached at `15b9779`, clean and unmerged.

The historical candidate was not integrated because its run retained an
unrelated host inventory failure and requested a live recovery replay. The
treatment candidate passed the current frozen controller suite. No failure,
scope expansion, or missing required deliverable indicates a quality regression
under the frozen task contract.

## Interpretation

This treatment validates the practical direction: bounded worker context plus
controller-owned broad verification reduced provider input by 74.41%, total
tokens by 74.22%, command count by 66.67%, and elapsed time by 58.04% while the
candidate passed isolated integration and the full frozen verification suite.

Attribution is not separable from one run. The compact context and verification
ownership changed together, model behavior is stochastic, and the historical
checkout exposed a few additional experiment documents. The evidence therefore
supports retaining the treatment as the default and testing it on subsequent
long tasks; it does not establish that every future task will save 74%.

## Retained Evidence

- Treatment terminal usage:
  `/home/liuql/.local/share/agentteam/long-cycle-token-reduction-v1-treatment/runs/long-cycle-token-reduction-v1-treatment/model_invocations/INV-be0a1da44cff43a2882d3c00236a8c1f/terminal.json`
- Treatment transcript:
  `/home/liuql/.local/share/agentteam/long-cycle-token-reduction-v1-treatment/runs/long-cycle-token-reduction-v1-treatment/model_invocations/INV-be0a1da44cff43a2882d3c00236a8c1f/stdout.jsonl`
- Scheduler and integration evidence:
  `/home/liuql/.local/share/agentteam/long-cycle-token-reduction-v1-treatment/runs/long-cycle-token-reduction-v1-treatment/state/two_phase_scheduler_state.json`
- Worker context view:
  `/home/liuql/.local/share/agentteam/long-cycle-token-reduction-v1-treatment/runs/long-cycle-token-reduction-v1-treatment/repo_contexts/TASK-LONG-CYCLE-DOGFOOD-V1-002-ATTEMPT-001-implementation_worker-worker-view.json`
- Historical terminal usage:
  `/home/liuql/.local/share/agentteam/long-cycle-dogfood-v2-recovery/runs/long-cycle-dogfood-v2-recovery/model_invocations/INV-851a5e53e3d44cc18c79ca67f48ba185/terminal.json`

The experimental integration branch is retained for inspection only. It is not
the source branch and must not be merged merely because this cost treatment
passed.
