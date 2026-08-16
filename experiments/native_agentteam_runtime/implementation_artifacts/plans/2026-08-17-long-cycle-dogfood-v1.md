# Long-Cycle Dogfood V1

Status: executed; stopped after the first task exposed a runtime validation defect.

Execution evidence and disposition are recorded in
[`2026-08-17-long-cycle-dogfood-v1-result.md`](../reports/2026-08-17-long-cycle-dogfood-v1-result.md).

## Authority

- Decision ID: `DEC-long-cycle-dogfood-v1`
- Parent direction: `DEC-long-cycle-semantic-authority-boundary-v1`
- Architecture authority:
  [`2026-08-16-long-cycle-semantic-authority-boundary.md`](../designs/2026-08-16-long-cycle-semantic-authority-boundary.md)
- Accepted architecture baseline: Git commit `ce9bbec`
- Target repository: AgentTeam itself
- Source merge, push, and release activation: operator only

## Broad Goal

Improve AgentTeam's ability to carry a broad goal through a long sequence of
planning, implementation, review, recovery, and replanning. Read the approved
long-cycle semantic-authority boundary and the current runtime implementation,
identify the most important concrete obstacle to that outcome, implement a
coherent improvement, review the evidence, and continue with the next justified
step without requiring the operator to issue one command per round.

The framework and its agents choose the implementation area. They must not
assume that checkpoint insertion, universal verification planning, or failure
classification is the desired solution. Those mechanisms may be changed only
when observed execution evidence makes them a material blocker.

## Operator Prompt

The live `pursue` invocation uses the following semantic goal:

```text
Read experiments/native_agentteam_runtime/implementation_artifacts/designs/2026-08-16-long-cycle-semantic-authority-boundary.md and experiments/native_agentteam_runtime/implementation_artifacts/plans/2026-08-17-long-cycle-dogfood-v1.md. Improve AgentTeam's long-cycle autonomous execution against that contract. Inspect the existing pursue, decision, task authoring, worker, review, recovery, and reporting paths; choose the most important evidenced gap; implement and verify a coherent improvement; then produce a concrete next step so the bounded pursue loop can continue autonomously. Preserve existing public commands and compatibility. Do not merge into the source branch, push, activate a release, or make a documentation-only change when a concrete runtime gap is evidenced.
```

## Execution Envelope

- Initial taskpack ID: `long-cycle-dogfood-v1`
- Work root:
  `/home/liuql/.local/share/agentteam/long-cycle-dogfood-v1`
- Maximum taskpack rounds: `3`
- Review-gate follow-up: allowed inside the isolated integration chain
- Source branch integration: forbidden during the live run
- Model routing: ordinary AgentTeam role/risk routing, not benchmark-fixed mode
- Maximum settled aggregate model usage: `1,500,000` tokens
- Worker attempts per task: existing bounded profile policy
- Parallelism: existing profile limit, with machine resource controls retained
- Notifications: existing project Feishu configuration

The round limit is enforced by `pursue`. Until aggregate token enforcement is a
runtime capability, the operator observes settled usage and stops before
starting another model invocation when the ceiling is reached. One invocation
may settle above the remaining budget; the run must report that overshoot rather
than erase it.

## Controlled Recovery Injection

After the first round has produced durable state and a later model-backed round
is active, the operator requests one graceful `agentteam stop`. The experiment
then attempts to resume the same long-cycle identity.

Success requires:

- no completed task or settled provider invocation is repeated;
- Git code state and accepted decisions remain reachable;
- the current taskpack resumes or is deterministically replaced;
- the parent pursue loop can continue to its remaining round budget;
- the final report identifies the interruption and recovery path.

If current commands cannot resume the parent pursue loop, record that as an
observed product gap. Do not hide it by manually reconstructing a successful
recap. A repair may then be implemented and the controlled exercise repeated.

## Acceptance Questions

The experiment evaluates the system, not one predetermined patch:

1. Can an agent turn the broad goal into a roadmap or milestone-level direction
   and a bounded first implementation task?
2. Can at least two taskpack rounds advance automatically from retained semantic
   handoff and Git state?
3. Does a role other than the implementation worker evaluate whether the result
   should be accepted, repaired, or replanned?
4. Is the resulting choice retained as a decision rather than only as prose in
   a worker report?
5. Can stop/resume restore the same long-cycle execution without repeating
   completed work?
6. Can the final Chinese report explain changes, evidence, unresolved risks,
   integration state, and actual token usage?
7. Does the target source branch remain unchanged until operator review?

An unsupported capability is a valid experimental result. The run must not
fabricate an artifact merely to make an acceptance question appear satisfied.

## Evidence To Retain

Retain only decision-relevant evidence:

- the frozen taskpacks and their source/integration Git identities;
- pursue recap and bounded goal memory;
- decision records and task bindings when present;
- task-level code, verification, and review summaries;
- stop/resume lifecycle facts;
- model usage by role and round;
- final operator report and integration recommendation.

Raw provider streams and complete command logs remain bounded debug material.
They are not required context for later workers and are not promoted merely
because the experiment is long-running.

## Stop Conditions

Stop the automatic loop when:

- the settled aggregate token ceiling is reached;
- an unresolved L3 architecture choice requires operator authority;
- a permission, infrastructure, or resource failure prevents safe progress;
- two consecutive rounds produce no meaningful code or decision progress;
- a worker attempts source merge, push, release activation, or destructive
  cleanup outside its authority;
- the maximum three rounds complete.

## Evaluation

The operator reviews the isolated integration chain after the run. Record:

- rounds started and completed;
- tasks accepted, blocked, repaired, or replanned;
- autonomous transitions versus operator interventions;
- recovery success and repeated-work count;
- total, cached, uncached-input, output, and reasoning tokens by role and round;
- accepted code and decision outcomes per token;
- missing capabilities revealed by actual execution.

The experiment does not automatically merge its own changes. A later acceptance
decision may integrate a reviewed coherent batch.
