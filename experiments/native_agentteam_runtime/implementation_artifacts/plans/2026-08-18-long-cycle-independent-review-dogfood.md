# Long-Cycle Independent Review Dogfood

Status: execution completed as a failed live dogfood; the candidate was
operator-reviewed, repaired, and integrated provider-free.

## Decision

- Decision ID: `DEC-long-cycle-independent-review-dogfood-v1`
- Parent authority:
  `DEC-long-cycle-semantic-authority-boundary-v1`
- Target repository: AgentTeam
- Target source branch: `agentteam/phase3b-swe-evo-calibration`
- Source merge, push, release activation, and destructive cleanup: operator only

This is an implementation of the already approved long-cycle authority
boundary. It does not authorize a new architecture. Any unresolved L3 choice
must stop at a semantic architecture gate.

## Observed Gap

The current runtime can create deterministic acceptance records after worker
validation and isolated integration, but ordinary long-cycle taskpacks do not
reliably include an independent semantic reviewer. As a result, a passing test
command or worker-authored report can become the practical basis for the next
round without a separate role evaluating the patch, evidence, and milestone
intent.

The approved architecture requires this sequence:

```text
implementation result
  -> independent semantic review
  -> accept, repair, replan, or L3 escalation recommendation
  -> controller persists the decision and schedules only authorized work
```

The reviewer advises on semantic quality. It does not receive source merge,
push, release, or architecture authority.

## Broad Goal

Implement a compatible independent-review stage for ordinary AgentTeam
long-cycle execution. Read the approved semantic-authority design, the current
taskpack authoring, scheduler, integration, decision, pursue, and reporting
paths, and the retained long-cycle/token-reduction results. Choose the smallest
coherent design that makes a reviewer role evaluate implementation output
before the parent loop treats a milestone as accepted or chooses repair or
replanning.

The review handoff must be compact and decision-oriented. It may reference Git
state, the diff, focused evidence, controller verification, task intent, and
unresolved risks. It must not require the reviewer to consume complete provider
transcripts or all scheduler trace files.

## Required Behavior

1. The implementation worker cannot review or approve its own patch.
2. A separate reviewer role emits a structured recommendation: `accept`,
   `repair`, `replan`, or `escalate_l3`.
3. The recommendation identifies its reviewed code state, task or milestone,
   evidence references, rationale, and unresolved items.
4. The controller validates identity and lineage, persists the review decision,
   and permits integration or follow-up only when that decision allows it.
5. Mechanical verification remains controller-owned execution evidence; a
   passing command does not synthesize semantic acceptance.
6. `repair` and `replan` produce bounded next work without repeating accepted
   tasks. `escalate_l3` stops for operator authority.
7. Existing taskpacks and public commands remain compatible.
8. Final operator output explains the review outcome and actual model usage in
   Chinese.

The agent may narrow the first implementation slice when a complete version is
unsafe, but it must deliver executable runtime behavior rather than a
documentation-only change.

## Execution Envelope

- Pursue ID: `long-cycle-independent-review-v1`
- Work root:
  `/home/liuql/.local/share/agentteam/long-cycle-independent-review-v1`
- Maximum taskpack rounds: `2`
- Review-gate follow-up inside the isolated integration chain: allowed
- Maximum inflight attempts: `1`
- Maximum attempts per task: `1`
- Worker timeout: `1,800` seconds
- Model routing: `gpt-5.6-cost-aware.v1`
- Settled aggregate observation boundary: `4,000,000` tokens
- Notifications: existing AgentTeam Feishu project bot

The ordinary pursue path does not yet enforce a cross-round aggregate token
limit. The operator monitors terminal usage and does not authorize another
provider launch after settled usage reaches the boundary. A running invocation
may settle above the remaining amount; that overrun remains evidence rather
than being hidden or retried.

## Multi-Role Requirement

The authored work must contain real role separation, not merely role labels in
one worker report. The preferred first taskpack contains:

1. a `repo_map_agent` task that identifies the existing review and decision
   surfaces and publishes a bounded handoff;
2. an `implementation_worker` task that consumes the handoff and implements the
   selected slice;
3. a `reviewer` task, dependent on the implementation result, that reviews the
   isolated code state and publishes the structured recommendation.

If taskpack validation cannot represent this dependency safely, that is a
material framework defect. Record it before changing task semantics merely to
make the run pass.

## Verification

The frozen project command remains controller-owned after isolated integration:

```text
python3 -m unittest discover -s experiments/native_agentteam_runtime/m0_runtime/tests -p test*.py
```

Workers and reviewers may add focused commands. The controller replays accepted
additions. Review must inspect both semantic intent and deterministic evidence.

## Cost Replication

This run is the second sample for the context-reduction treatment, but feature
quality has priority over cost. Record provider terminal usage separately for:

- taskpack author and follow-up author;
- repo-map agent;
- implementation worker;
- reviewer or repair worker.

Also record tool operations, commands before first code change, repeated source
reads, wall time, accepted milestones, retries, operator interventions, and
whether any role opened the full repo context. Do not claim a stable percentage
from this run alone.

## Acceptance

The dogfood succeeds only when:

- at least two distinct semantic roles execute through separate provider
  invocations;
- the implementation produces a scope-valid code change with focused coverage;
- an independent review recommendation is retained and bound to the reviewed
  code state;
- isolated integration and the frozen controller verification pass, or a
  reviewer-supported repair/replan decision explains why they should not;
- no completed task or provider invocation is repeated;
- final usage is complete and attributable by role;
- the source branch remains unchanged until operator review.

A taskpack-authoring failure, missing review dependency, invalid handoff, budget
stop, or unresolved L3 decision is a valid result. It must not be papered over
with an operator-authored success artifact.

## Recorded Outcome

The first round launched taskpack author, repo-map, and implementation roles.
It stopped before reviewer dispatch because the author used directory paths as
required output files and represented dependency ordering as a permanent
review blocker. Settled usage was `8,752,776` tokens, so no second provider
round was authorized.

The worker candidate was reviewed in an isolated operator worktree. The core
independent-review design was retained; role/taskpack canonicalization,
directory-output rejection, and a read-only reviewer validation path were
added before integration. Full provider-free discovery passed `1,280` tests
with `7` skips. The live acceptance criterion requiring a retained reviewer
recommendation remains unmet.

The complete execution, repair, verification, and cost record is
[`2026-08-18-long-cycle-independent-review-dogfood-result.md`](../reports/2026-08-18-long-cycle-independent-review-dogfood-result.md).
