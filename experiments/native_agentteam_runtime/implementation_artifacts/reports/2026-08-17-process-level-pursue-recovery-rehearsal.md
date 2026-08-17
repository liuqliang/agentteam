# Process-Level Pursue Recovery Rehearsal

Status: passed with a recovery defect found and repaired.

## Bound Decision

- Decision ID: `DEC-process-level-pursue-recovery-rehearsal`
- Scope: provider-free process replacement for one bounded two-round pursue loop
- Provider calls: none
- Source merge, push, and release activation: not authorized by this rehearsal

## Question

Can a long-goal execution survive replacement of its Linux processes while
preserving the logical taskpack and parent-loop state?

The required sequence was:

1. start `agentteam pursue` in one process;
2. hold a fake worker in an active attempt;
3. invoke `agentteam stop` from a second process;
4. let the original pursue process persist its stopped recap and exit;
5. invoke `agentteam continue --run-dir ...` in a new process;
6. invoke `agentteam pursue --resume --taskpack-id ...` in another new process;
7. verify that only the interrupted attempt is repeated and that the completed
   first round is not submitted again.

## Method

The test uses the ordinary CLI and nested runtime subprocesses. A temporary
`sitecustomize.py` wraps `FakeRuntimeAdapter.run` only inside the test
environment. The first fake invocation records its process ID, task ID, and
attempt ID, then sleeps long enough for the external stop command to act.
Later invocations run immediately. No model command or provider endpoint is
available to the scenario.

The test asserts:

- the stop command terminates the registered worker and the original pursue
  process exits with `stop_reason=stopped`;
- the recap contains the exact continue and parent-resume commands;
- continue runs in a replacement process and retries the same interrupted task
  and attempt rather than creating unrelated work;
- the retry worker PID differs from the interrupted worker PID;
- the active stop request remains on disk but changes to
  `request_status=consumed` with consumption metadata;
- parent resume reconstructs two ordered rounds and reports zero repeated
  completed rounds;
- every invocation created after parent resume belongs to the new round, not a
  task ID already completed in round one;
- a scheduler stopped between tasks can resume even when no inflight lease
  exists.

## Defect Found

The first execution failed at the continue step. `continue` refreshed inflight
leases and changed scheduler state to `running`, but the durable
`state/run_stop_request.json` still represented an active stop request. The new
scheduler process read that old request immediately and returned to `stopped`.

This showed that the previous feature passed state-level tests but did not yet
support a real stop-to-continue process chain.

## Repair

The runtime now treats the stop request as a durable state transition:

- `stop` writes `request_status=active`;
- `continue` marks the request `consumed` before launching workers and records
  `consumed_at` and `consumed_by`;
- the scheduler ignores consumed requests while retaining the original stop
  decision and timestamps for audit;
- continue records `continued_from_scheduler_status` and `continued_at` and
  resets a stopped scheduler even when there are no inflight attempts.

Legacy stop-request files without `request_status` remain active until a
continue operation consumes them.

## Verification

- process-level stop, continue, and parent-resume test: passed;
- no-inflight stopped scheduler recovery test: passed;
- seven focused stop/continue/scheduler compatibility tests: passed;
- combined `test_m0_runtime` and `test_taskpack`: `702` tests run, `2` skipped,
  no failures;
- full unittest discovery: `1,264` tests run, `7` skipped, no failures;
- `compileall`: passed;
- `git diff --check`: passed.

## Result Boundary

Provider-free process recovery is now demonstrated end to end. The result
proves reconstruction from persisted run, decision, taskpack, and pursue state;
it does not resume the same Linux PID or Python stack.

This does not establish that a real Codex worker can complete a multi-round
long task within budget. The v2 token-ceiling failure remains valid, and any
provider-backed recovery run still requires a separate budget decision.
