# M29d Inflight Migration Result

Status: implementation and paired reviewer validation passed; source merge,
push, and release activation remain operator-gated.

## Decision Result

Decision `DEC-m29d-inflight-migration-v1` is implemented. The scheduler may
migrate an inflight attempt only when the assigned worker is explicitly
quarantined, the source outbox has no matching result, the logical task has not
consumed its one migration, and a compatible worker is available. Migration
uses normal redispatch with a new attempt and lease while preserving the
ordinary retry ordinal and model route.

The one-migration budget is durable and independent of model retry. A second
qualifying worker failure blocks the task with retained budget evidence,
including when no third worker is available. A result already present before
the migration decision wins; a result published by the closed source attempt
afterward remains transport evidence but cannot be collected or integrated.

## Implemented Changes

- `two_phase_scheduler.py` now owns migration eligibility, durable budget,
  source closure, replacement handoff, restart behavior, event lineage, and
  summary fields.
- `m0_runtime.py` projects migration evidence for both source and replacement
  attempts during event replay.
- Scheduler and integration tests cover eligibility, outbox precedence,
  one-migration exhaustion, no-spare blocking, distinct replacement identity,
  late-result rejection, restart idempotency, and replay lineage.
- Runtime and roadmap documents describe the implemented policy.
- Taskpack authoring now states that `expected_output_artifacts` is only for
  explicit handoff/runtime artifacts. Final validation rejects an artifact
  declared by multiple producer tasks.

The implementation commit chain used by the experiment was:

1. base `d1c167152134cd3ba3132cdf45e3f2a681b7bc78`;
2. policy `6b9171bdf2be9a003cc62d94ac2bc866f6a27648`;
3. scheduler `b2a1999b8e58ccb5b5db0eb145785b6e46f4f625`;
4. observability and operator corrections
   `1b7ae03855fb7d053c721ee59f062fb639b79019`.

## Dogfood Run

AgentTeam produced and integrated the policy and scheduler slices. Operator
review added exhausted-budget blocking without a spare worker, replay
projection assertions, and documentation. The live run then stopped before
the observability and reviewer tasks because the generated taskpack listed
ordinary source files as shared `expected_output_artifacts`; after more than
one task touched those files, immutable artifact publication rejected the
second producer.

That failure led to the author prompt and deterministic single-producer
validation fix in commit `a3347e9`. The run also reconfirmed a separate known
service-lifecycle problem: a completed Codex process can leave an MCP child in
its systemd cgroup, keeping the unit `active (exited)` until explicitly
stopped. Neither issue invalidated the integrated M29d commits, but both made
the original run non-terminal.

Real model usage before the run stopped:

| Stage | Calls | Input | Cached input | Output | Reasoning | Total | Wall time |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| taskpack author | 1 | 202,079 | 166,144 | 7,001 | 681 | 209,080 | 142 s |
| repo map | 1 | 3,550,446 | 3,392,768 | 33,025 | 11,249 | 3,583,471 | 698 s |
| policy worker | 1 | 5,119,066 | 4,941,056 | 37,859 | 14,863 | 5,156,925 | 861 s |
| scheduler worker | 1 | 1,714,093 | 1,545,216 | 20,168 | 8,792 | 1,734,261 | 474 s |
| total | 4 | 10,585,684 | 10,045,184 | 98,053 | 35,585 | 10,683,737 | 2,175 s |

The run used new provider sessions for successive implementation slices. Most
input was cache-hit input, but the 10.6M total confirms that repeated repository
reading remains expensive even with a taskpack and repo-map handoff.

## Reviewer Experiment

Both arms used `gpt-5.6-terra`, medium reasoning,
`independent_semantic_review.v2`, the same controller verification evidence,
and exact commits from the same base. The control reviewed after each real
commit. The treatment reviewed the complete three-commit milestone once. No
marker-only or independently regenerated implementation was used.

| Arm | Calls | Input | Cached input | Uncached input | Output | Reasoning | Total | Provider wall time | Result |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| task-review control | 3 | 849,148 | 700,672 | 148,476 | 6,752 | 1,734 | 855,900 | 180 s | 3 accept, 0 unresolved |
| milestone treatment | 1 | 195,028 | 142,080 | 52,948 | 2,379 | 820 | 197,407 | 58 s | accept, 0 unresolved |

Relative to control, the treatment reduced reviewer calls by `66.7%`, total
tokens by `76.9%`, uncached input by `64.3%`, and measured provider wall time by
`67.8%`. All four outputs passed the framework's strict independent-review
validator and bound themselves to the expected context digest and Git commit.

This is causal evidence for this real L2 task because implementation commits,
model, reasoning profile, schema, verification evidence, and final source tree
were controlled. It is one task, not a general benchmark claim. The result
supports milestone review as the default for multi-slice L2 work, with
task-level review reserved for unusually independent or high-risk slices.

## Verification

- M29d focused regression: `7` tests passed in `0.336s`.
- Taskpack author/validator focused regression: `2` tests passed.
- Complete runtime suite: `1,308` tests passed, `7` skipped in `189.209s`.
- Four live reviewer outputs: strict validation passed `4/4`.
- Python compilation and `git diff --check`: passed.

The originally documented root-level discovery command is not independently
portable because existing tests mix `agentteam_runtime.*` and
`experiments.native_agentteam_runtime.*` imports. The complete run therefore
used both the repository root and `m0_runtime` on `PYTHONPATH`. Runs with only
one path failed during import rather than in M29d behavior. A later maintenance
task should make the test entry point self-contained and update future frozen
contracts.

## Remaining Work

- Fix completed provider units retaining MCP child processes.
- Make the full-test command independent of ambient `PYTHONPATH` and working
  directory.
- Repeat milestone-versus-task review on additional real L2 tasks before
  adopting a benchmark-level cost claim.

No source merge, push, or release activation was performed.
