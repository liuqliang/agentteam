# Long-Cycle Token Reduction V1 Result

Status: provider-free treatment passed; actual provider-token reduction is not
yet claimed.

## Bound Decision

- Decision: `DEC-long-cycle-token-reduction-v1`
- Contract:
  [`2026-08-17-long-cycle-token-reduction-v1.md`](../plans/2026-08-17-long-cycle-token-reduction-v1.md)
- Model calls used by this treatment: `0`
- Merge, push, and release activation: not performed

## Baseline Diagnosis

The new offline profiler replayed the retained v2 Codex JSONL and reproduced
the provider terminal record without summing intermediate snapshots:

- total tokens: `6,353,058`;
- input tokens: `6,317,110`;
- cached input tokens: `6,160,640`;
- uncached input tokens: `156,470`;
- output tokens: `35,948`;
- reasoning tokens: `9,230`.

The invocation completed 57 commands and 10 file changes. Thirty commands ran
before the first file change. Command results contained 301,101 characters;
the largest single result contained 43,700 characters. The most frequently
referenced implementation path appeared in 19 commands.

This confirms that the dominant mechanism is cumulative conversation replay
across many model continuations. Artifact persistence itself is not the main
cost.

## Implemented Treatment

### Bounded repository context

The controller still writes the complete `repo_context.v1`. Ordinary
implementation workers now receive a separate
`repo_context_worker_view.v1` containing:

- every selected file, with bounded symbol samples and omitted counts;
- the first 12 ranked candidate tests and the total/omitted counts;
- task-scope and repository summaries;
- warning count and warning kinds;
- a pointer to the complete context for exceptional follow-up reads.

Repository-map agents keep the complete context because repository exploration
is their assigned role. Frozen experiment runs also keep their legacy context,
so this change does not silently alter preregistered benchmark inputs.

Applied to a temporary copy of the v2 context, the worker input changed from
50,709 bytes across hundreds of pretty-printed lines to one 10,988-byte JSON
line, a 78.33% reduction. It retained all 8 selected files, exposed 12 of 75
candidate tests, recorded 63 omitted tests, and represented 70 warning records
as 3 warning kinds.

### Verification ownership

Normal integrated dispatch now carries `verification_ownership.v1`:

- the worker runs focused implementation and regression checks;
- the worker reports additional focused commands in
  `verification_additions`;
- the controller replays additions and runs the frozen taskpack verification
  once after isolated integration;
- taskpack authoring no longer asks the worker to duplicate that full frozen
  command.

The runtime still does not infer repository-specific commands. Semantic test
selection stays with the author/worker, while execution of the frozen command
remains deterministic.

### Cost profiler

`agentteam_runtime.invocation_cost_profile` now produces a deterministic
diagnostic projection from retained `stdout.jsonl`. It reports provider usage,
tool-operation counts, pre-change exploration, output volume by command
category, and repeated path references. Provider terminal usage remains the
token authority.

Example:

```bash
PYTHONPATH=experiments/native_agentteam_runtime/m0_runtime \
python3 -m agentteam_runtime.invocation_cost_profile \
  /path/to/model_invocations/INV-.../stdout.jsonl
```

## Verification

- New profiler and worker-view tests: 4 passed.
- Focused dispatch, prompt, observability, and authoring tests: 8 passed.
- `test_m0_runtime`: 298 passed.
- `test_taskpack`: 405 passed, 2 skipped.
- Complete discovery: 1,269 passed, 7 skipped, no failures.
- `compileall`: passed.
- `git diff --check`: passed before final report publication.

## Interpretation

The provider-free treatment proves three structural facts: the default worker
context is materially smaller, broad frozen verification is no longer assigned
to both worker and controller, and future runs can be profiled reproducibly.

It does not prove that a worker will use fewer tool calls or fewer provider
tokens. A worker may open the full context or perform additional exploration
when the task requires it. The next evidence step is one separately authorized
matched provider comparison; quality and final verification must remain at
least equal before accepting a token-saving claim.
