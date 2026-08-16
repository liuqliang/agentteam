# Long-Cycle Semantic Authority Boundary

Status: operator-approved architecture correction.

## Decision

- Decision ID: `DEC-long-cycle-semantic-authority-boundary-v1`
- Parent direction: decision-centric long-running AgentTeam execution
- Authority: `L3` architecture direction

AgentTeam exists to carry a broad, ambiguous goal through a long sequence of
planning, implementation, review, recovery, and replanning. The runtime makes
that process durable and controllable. Agents retain responsibility for
semantic engineering judgment.

The framework guarantees process continuity; it does not attempt to prove the
semantic correctness of every agent decision with repository-independent
rules.

## Responsibility Boundary

The deterministic runtime owns:

- durable goal, decision, milestone, task, attempt, and artifact lineage;
- scheduling, leases, worker lifecycle, stop, resume, and crash recovery;
- Git/worktree isolation, retained code-state references, and integration gates;
- model, token, time, permission, and machine-resource budgets;
- safe execution and retention of commands proposed by authorized agents;
- compact progress, evidence, usage, and operator notifications;
- enforcement of merge, push, release, destructive-operation, and architecture
  authority boundaries.

Agents own:

- interpreting a broad goal and identifying missing information;
- producing and revising the roadmap, milestone plan, and task decomposition;
- reading the repository and selecting implementation and verification methods;
- diagnosing code, test, environment, and design failures;
- reviewing patches and deciding whether evidence supports task or milestone
  acceptance;
- proposing semantic or architecture changes and escalating unresolved L3
  choices to the operator.

The runtime may validate schemas, command safety, lineage, Git state, resource
limits, and explicit frozen contracts. It must not turn heuristic repository
conventions into a claim that verification is complete.

## Long-Cycle Control Loop

```text
broad operator goal
  -> planning agent creates or revises roadmap and current milestone
  -> task author produces bounded executable tasks
  -> implementation agents modify isolated code state
  -> runtime executes requested tools and records bounded evidence
  -> review agent evaluates code, evidence, and milestone intent
  -> controlling agent records an acceptance, repair, or replanning decision
  -> runtime persists the decision and schedules the next authorized work
  -> unresolved architecture or direction conflict reaches the operator
```

Roles may use separate provider sessions and model profiles. The scheduler is a
software process; it does not acquire semantic authority merely because it
dispatches those roles.

## Artifact Policy

Durable artifacts remain centered on decisions:

1. a direction or execution contract states the current goal, constraints, and
   authorized scope;
2. a code-state artifact identifies the recoverable Git state;
3. selected evidence supports a later acceptance, repair, or replanning
   decision;
4. a bounded report explains the outcome to the operator and the next agent.

Ordinary commands, complete provider transcripts, heartbeats, and scheduler
snapshots are execution facts, not semantic artifacts. They may be retained for
bounded debugging but are not mandatory context for the next worker.

A milestone handoff contains only:

- the active goal and accepted decisions;
- completed outcomes and their Git/evidence references;
- unresolved questions, constraints, and rejected approaches;
- the next milestone or task objective.

It does not copy the full history or require every worker to consume every
earlier artifact.

## Verification Boundary

An authorized agent selects or proposes verification appropriate to the task.
The runtime may execute those commands without a model call, preserve their
results, and enforce an explicitly frozen benchmark or project contract.

Generic repository detection may suggest available tools, but it is advisory.
It cannot silently replace agent judgment or claim complete coverage. A
benchmark-specific official evaluator remains authoritative only for that
benchmark.

Review and controlling agents interpret the evidence. The core scheduler does
not need a universal classifier for every test failure and does not need to
derive a complete validation plan for every language and repository.

## Checkpoint Boundary

A checkpoint exists for continuity, not because a timer, token count, or tool
count elapsed. Create one when:

- a meaningful decision or milestone settles;
- a coherent code state must survive worker replacement or shutdown;
- work crosses a real subsystem or responsibility boundary;
- a recoverable interruption or resource boundary requires a handoff.

Do not split a coherent implementation solely to manufacture checkpoints. Git
remains code-state authority; the semantic handoff explains why that state
exists and what remains.

## Reliability Model

AgentTeam does not assume that one agent is infallible. It obtains practical
reliability through bounded role separation, evidence, review, retry, and
replanning:

- implementation output is reviewable and not merged by its worker;
- reviewers may reject evidence or request a focused repair;
- repeated failure may trigger a stronger model, a new plan, or operator review;
- only high-impact authority boundaries are deterministic hard gates;
- uncertain semantic conclusions remain visible instead of being converted into
  false mechanical certainty.

## Cost Boundary

Token reduction must preserve agent autonomy where semantic judgment is needed.
Prioritize:

- reusing accepted decisions and milestone handoffs;
- avoiding repeated repository reading across roles and follow-up rounds;
- bounding irrelevant tool output and raw history in model context;
- routing routine roles to lower-cost models;
- using deterministic execution only for already-decided operations;
- measuring token cost per accepted milestone, not per isolated invocation.

Do not add controller rules merely to remove a model call when those rules move
task semantics into brittle repository-independent heuristics.

## Disposition Of The Checkpoint Experiment

The completed adaptive checkpoint/controller-verification experiment remains
valid evidence about one possible execution optimization. Its implementation
may remain available for later controlled comparisons, but it is not the core
AgentTeam architecture and is not the next default development route.

No broader verification compiler, universal failure classifier, or additional
checkpoint insertion policy is authorized by that experiment. A later
experiment must justify such work against the long-cycle objective and isolate
its effect on accepted-task token cost and quality.

## Next Route

The next system-level work should exercise the existing decision-centered
runtime as one complete long-cycle loop:

1. start from one broad goal and create a roadmap plus current milestone;
2. execute multiple bounded implementation and review rounds;
3. persist only decision-relevant handoffs and recoverable Git state;
4. replan from review evidence without operator prompting;
5. stop only at completion, a budget boundary, or an unresolved L3 decision;
6. measure accepted milestones, operator interventions, recovery success,
   repeated repository reads, total tokens, and wall time.

Implementation gaps discovered by that exercise become the next runtime tasks.
The framework should not pre-build detailed controls for failures that the
long-cycle exercise has not shown to be material.
