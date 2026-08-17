# Long-Cycle Token Reduction V1 Treatment

Status: approved for one provider-backed invocation on 2026-08-17.

## Decision

- Decision ID: `DEC-long-cycle-token-reduction-v1-treatment`
- Operator approval: the user explicitly approved starting the comparison.
- Comparison type: matched historical-control treatment, not a randomized
  experiment.
- Provider-backed attempts: at most one.
- Source merge, push, release activation, and destructive cleanup: forbidden.

## Fixed Inputs

- Historical baseline invocation:
  `INV-851a5e53e3d44cc18c79ca67f48ba185`
- Historical baseline total tokens: `6,353,058`
- Historical baseline input tokens: `6,317,110`
- Historical baseline cached input tokens: `6,160,640`
- Historical baseline uncached input tokens: `156,470`
- Historical baseline output tokens: `35,948`
- Historical baseline wall time: `1,101` seconds
- Historical baseline tool proxy: 57 commands, 10 file changes, 30 commands
  before the first file change
- Target repository commit: `15b9779`
- Treatment runtime commit: `152f423`
- Source taskpack ID: `long-cycle-dogfood-v2-recovery`
- Source frozen taskpack digest:
  `8163311665f28cdde05af578958c0f16ca98b1d7d09830cc8a23722260baf093`
- Reused repo-map handoff SHA-256:
  `e1bb393ab82b17e16be388601c47cbad0876bba88837a81df0c2f2aba2cb9a29`
- Model: `gpt-5.6-sol`
- Reasoning profile: `high`
- Maximum inflight workers: `1`
- Maximum attempts: `1`
- Worker timeout: `1,800` seconds
- Settled aggregate token boundary: `7,000,000`

The provider exposes authoritative token usage only when an invocation settles.
The settled boundary therefore cannot interrupt an already-running invocation.
The enforceable cost control is one launch with no retry or additional model
stage.

## Isolated Paths

- Target worktree: `/tmp/agentteam-token-reduction-v1-target`
- Run root:
  `/home/liuql/.local/share/agentteam/long-cycle-token-reduction-v1-treatment`
- Run ID: `long-cycle-token-reduction-v1-treatment`

The source taskpack is copied into the run root before execution. Its task
semantics, backlog, agent routing, verification, and seeded handoff are retained.
Only the absolute target checkout path differs from the historical execution.

## Verification

The controller owns the frozen command after isolated integration:

```text
python3 -m unittest discover -s experiments/native_agentteam_runtime/m0_runtime/tests -p test*.py
```

Worker-added focused verification remains admissible and is replayed by the
controller. No benchmark gold state or sibling candidate patch is visible.

## Outcome Rules

The treatment is technically valid only when:

1. exactly one implementation-worker provider invocation is launched;
2. the seeded handoff digest and producer binding match the frozen baseline;
3. the candidate patch remains within the original write scope;
4. controller integration and frozen verification pass;
5. terminal provider usage is complete;
6. the target source worktree is not merged or pushed.

A token-saving claim additionally requires no quality regression and lower
provider-reported total input than the historical baseline. A reduction below
20% is reported as directional evidence, not a strong practical improvement.
All cached, uncached, output, tool-round, and wall-time changes remain visible
even when the treatment fails the practical threshold.
