# Autonomous Implementation Loop SOP

Status: current execution authority for long-running implementation control
after semantic artifacts are approved.

This document starts after `artifact_workflow_sop.md` has produced a semantic
contract and after an implementation pack exists or must be created. It defines
how AgentTeam keeps working without the user manually splitting every task or
issuing every command.

`implementation_workflow_sop.md` owns single-task execution details. This
document owns the control loop around those tasks: backlog generation, task
slicing, agent dispatch, map freshness, progress, recovery, and semantic
feedback.

## Core Principle

Keep state durable. Keep agents disposable.

In the current Codex runtime there is usually one main session. Other agents are
spawned as subagents. AgentTeam therefore treats the main session as the current
runtime supervisor, not as the source of truth.

Long-lived state must live in artifacts:

- implementation roadmap, when the run needs medium/long-term phase guidance
- backlog
- progress
- event log
- repo map and freshness markers
- current task
- agent dispatch/result records
- risk assessments
- semantic feedback CRs

Subagents are launched for bounded work and then discarded. Their hidden
context is never authoritative.

## Runtime Mapping

Logical AgentTeam roles map onto the current Codex execution model as follows:

| Logical component | Physical runtime |
|---|---|
| Implementation Orchestrator | Main Codex session or resumable CLI loop |
| Task Slicer | Ephemeral subagent launched from role spec |
| Repo Map Manager | Tool-driven step, optionally assisted by ephemeral subagent |
| Context Builder | Ephemeral subagent or deterministic pack builder |
| Worker Agent | Ephemeral subagent per bounded task |
| Risk Classifier Gate | Orchestrator rule step in M0/M1; optional subagent/rule engine in M2+ |
| Verification Runner | Deterministic command runner controlled by orchestrator |
| Patch Integration Agent | Orchestrator step or ephemeral integration subagent |
| Semantic Feedback Agent | Ephemeral subagent that drafts CRs only |

The system must be resumable after the main session loses context. Resumption
starts from the local runtime bootstrap and hot compact state, then reads
indexed authority artifacts or full SOP sections only when a process mode,
recovery condition, or conflict requires them.

## End-To-End Loop

```text
semantic contract artifacts
  -> implementation intake
  -> implementation roadmap check
  -> backlog generation
  -> milestone selection
  -> semantic task slicing
  -> process mode classification
  -> repo map freshness check
  -> context build
  -> worker dispatch
  -> compact worker result
  -> risk classification
  -> verification
  -> patch integration
  -> map invalidation or refresh
  -> progress/event update
  -> next task or semantic feedback CR
```

The user should not be asked to split normal tasks. Human intervention is
reserved for explicit stop conditions.

## Runtime Bootstrap And Process Modes

The full SOP set is authority, not the default runtime hot path. After context
compaction or a fresh agent window, the implementation orchestrator should use a
short local bootstrap before reading full SOP documents.

Default bootstrap reads:

1. local `AGENTS.md`, `CODEX_MUST_READ.md`, or equivalent run bootstrap;
2. local machine-readable process policy when present;
3. `current_task.json`;
4. `backlog.json`;
5. the tail of `events.jsonl`;
6. repository status or equivalent workspace snapshot.

Compressed chat summaries are navigation hints only. They must not define
process authority, semantic truth, task status, or completion evidence.

The bootstrap must be enough to execute ordinary work without rereading this
SOP. It should state the authority stack, default evidence mode, allowed and
forbidden routine writes, upgrade triggers, verification minimums, and full-SOP
read triggers.

Every selected task should be classified into one process mode before work
starts:

| Mode | Use when | Default evidence |
|---|---|---|
| `compact_l0_l1` | Main-agent local edit with bounded scope, available verification, and no semantic/API/ABI/config/security/concurrency risk. | Compact event plus generated Git/diff evidence, verification, functional impact, and next action. |
| `exploration_only` | Read-only localization, build/test discovery, or blocker diagnosis. | No event unless task choice, risk, route, or blocker state changes. |
| `subagent_recorded` | A subagent materially reduces context pressure, latency, or risk, with explicit independent scope. | Compact dispatch event and compact result event. |
| `l2_lite` | Cross-file or small cross-module slice with verification available and no semantic-contract or externally visible behavior change. | Compact result, formal risk note, verification summary, and optional orchestrator review. |
| `heavy_l2_l3` | Verification is missing/skipped/inconclusive, scope is uncertain, public/internal API or build/test/config changes materially, or high-risk paths are touched. | Relevant SOP sections, formal risk assessment, required review, and milestone or implementation trace. |
| `semantic_escalation` | Implementation evidence suggests semantic contract ambiguity, contradiction, or required design change. | Design finding, CR path, semantic trace, and artifact workflow gates. |
| `recovery_or_milestone` | Resume detects inconsistent state, orphan diffs, stale/corrupt hot artifacts, or a milestone closes/reopens. | Recovery or milestone trace synthesized from compact events and referenced artifacts. |

Mode classification is a control surface. A task may upgrade mode when evidence
requires it, but the upgrade reason must be recorded. Ordinary L0/L1 tasks must
not be upgraded merely to produce proof-of-work narration.

## Compact Control Layout

M0/M1 should use a compact physical layout. Logical artifacts remain distinct,
but low-risk runs do not need a separate file for every logical record.

```text
output/current/implementation/
  INDEX.json
  implementation_pack.json
  project_roadmap.md        (optional, phase/milestone horizon)
  backlog.json
  repo_index.json
  current_task.json
  events.jsonl
```

Recommended mapping:

| Compact file | Contains |
|---|---|
| `INDEX.json` | Current run id, semantic artifact pointers, current pack, optional roadmap path, current task, progress summary, backlog path, latest checkpoint event, latest event offset, current risk state. |
| `implementation_pack.json` | Source layout contract, build/test contract, milestones, task slicing policy, verification strategy. |
| `project_roadmap.md` | Optional implementation-stage medium/long-term phase and milestone horizon. |
| `backlog.json` | Authoritative backlog snapshot, milestone/task status, dependencies, blockers, and in-flight attempts. |
| `repo_index.json` | Repo manifest, file inventory, unknowns, project detectors, language detector summary, dependency index, test surface, freshness markers. |
| `current_task.json` | Current milestone, current task card, context pack, verification object, write scope, stop conditions. |
| `events.jsonl` | Dispatches, worker results, risk assessments, verification summaries, patch integration records, map invalidations, progress deltas, compact traces. |

Expanded layouts from `implementation_workflow_sop.md` are still valid. M2+
may split compact files into folders when repo size, parallelism, or review
needs justify it.

## Agent Role Specs

Agent roles are persistent templates, not persistent LLM sessions.

Each role should have an `agent.md` style profile containing:

- role purpose
- default model profile
- fallback model profile
- upgrade triggers
- allowed inputs
- output schema
- read scope rules
- write scope rules
- allowed tools
- stop conditions
- risk signals to report
- evidence level expectations

The orchestrator launches subagents by combining:

```text
agent role spec
  + dispatch packet
  + task-local context
  + expected output schema
```

Subagents must not infer missing authority from previous chat history. If
needed state is not in the dispatch, context pack, repo map, or referenced
artifacts, the subagent must return `blocked`.

## Subagent Dispatch Policy

Subagents are not a default worker pool. The main orchestrator executes ordinary
L0/L1 and `l2_lite` work serially unless a subagent has a concrete advantage.

Use subagents when one of these is true:

- large read-only localization would consume too much main-agent context;
- an independent review or risk judgment is needed before L2/L3 integration;
- two or more tasks have genuinely independent read/write scopes and can be
  merged serially;
- a writing worker has an explicit semantic slice, write scope, verification
  object, rollback policy, and isolated workspace or equivalent write policy;
- implementation evidence needs a semantic feedback or CR-drafting agent.

Do not use subagents merely to show progress, produce routine traces, review
ordinary L0/L1 edits, or answer a question the main agent must use immediately
before it can continue. A subagent call without independent scope adds
coordination overhead and should be avoided.

For `compact_l0_l1`, `exploration_only`, and `l2_lite`, subagent evidence may
be recorded as compact `events.jsonl` dispatch/result events. Full
dispatch/result files are required only when the subagent writes code, the
result becomes L2/L3 or semantic evidence, multiple subagents run in parallel,
an external worktree/container is integrated, or a milestone/recovery trace
needs explicit audit material.

## Role Responsibilities

### Implementation Orchestrator

Owns the long-running loop.

Responsibilities:

- read semantic artifacts and implementation pack
- create and maintain backlog
- choose the next milestone/task
- launch task slicer, context builder, workers, reviewers, and feedback agents
- run risk classification
- invoke verification
- integrate or reject patches
- update events, progress, repo freshness, and task status
- stop only on declared human-intervention triggers

The orchestrator may dispatch agents. It does not hide decisions in chat
memory; decisions must appear in `events.jsonl` or indexed artifacts.

### Task Slicer

Turns semantic objectives into milestones and bounded task cards.

A worker task must have:

- one clear objective
- bounded read scope
- bounded write scope
- verification method
- expected evidence level target
- rollback or retry route
- stop conditions

Task slicing is based on semantic or functional closure, not on the smallest
source edit. A task should represent one explainable, verifiable, resumable
capability slice. Helpers, schema fields, static probes, action-plan syncs,
hash refreshes, compact events, and trace updates are substeps when they serve
the same capability slice.

A good implementation slice can touch several files when they share the same
semantic goal, verification stack, risk level, and rollback decision. Split the
slice only when the next step has a different semantic decision, verification
stack, risk level, owner, workspace policy, rollback path, or review boundary.

L2/L3 objectives should normally be represented as capability envelopes or
milestone gates, then executed through a small number of semantic slices. Do
not split a high-risk objective into many micro L0/L1 tasks merely to avoid the
L2/L3 label. Preserve the L2/L3 envelope, use compact evidence for ordinary
inner slices, and synthesize one milestone or high-risk trace at envelope
closeout.

### Repo Map Manager

Maintains repo navigation facts and freshness state.

Responsibilities:

- keep file inventory and manifest facts current enough for context selection
- mark stale files or modules after every patch
- refresh only the slices needed by the next task
- avoid full reindexing for L0/L1 unless stale data is used as edit rationale

The repo map is a navigation cache, not semantic truth.

### Context Builder

Builds the smallest useful task context.

Inputs:

- current task
- repo map
- semantic references
- verification object
- stale markers

Output:

- task-local context
- exact files the worker should read
- allowed write scope
- missing context blockers, if any

### Worker Agent

Implements one bounded task.

Worker output is intentionally compact:

```json
{
  "task_id": "TASK-042",
  "result_status": "completed | blocked | failed | cancelled",
  "changed_files": ["paths"],
  "key_files_read": ["paths"],
  "verification_results": [],
  "risk_signals": [],
  "design_findings": [],
  "assumptions": [],
  "structure_docs": ["paths only when explicitly included in write_scope"],
  "next_action": "integrate_patch | revise_task | create_design_cr | stop"
}
```

Workers do not:

- maintain global backlog
- decide final risk level
- update semantic contract artifacts
- launch authority-writing agents
- write milestone traces for normal L0/L1 tasks

If a worker writes an implementation structure document, that path must be
explicitly present in the task or dispatch `write_scope`. Otherwise the result
is scope-invalid.

### Risk Classifier Gate

Assigns the formal evidence level from task, diff, result, and verification
status.

Worker self-assessment is an input. It cannot lower a rule-triggered level.

### Verification Runner

Runs deterministic checks from verification objects.

It records command, cwd, exit code, output summary, and whether the result
covers the current acceptance criterion.

### Patch Integration Agent

Serially integrates patches after risk and verification gates pass.

It may reject or rebase patches. It does not update semantic contract artifacts
directly.

### Semantic Feedback Agent

Classifies implementation-originated design gaps and drafts CRs.

It produces proposals only. The artifact workflow Integration Agent remains the
only writer of authoritative semantic artifacts.

## Risk And Evidence Model

Risk has two layers:

| Layer | Meaning | Owner |
|---|---|---|
| Worker task risk | Risk of one bounded semantic slice. Prefer L0/L1 or `l2_lite` where possible. | Risk Classifier Gate |
| Milestone risk | Risk of the whole capability envelope or semantic objective. May be L2/L3. | Implementation Orchestrator |

L2/L3 milestones should be decomposed into a small number of semantic slices
whenever possible. Splitting code work reduces context pressure; it does not
erase milestone risk. The milestone or envelope keeps the L2/L3 evidence gate,
while ordinary inner slices use compact evidence unless their own risk
escalates.

Evidence ownership:

| Level | Worker output | Orchestrator output |
|---|---|---|
| L0 | changed files, diff summary, verification result, next action | event entry and map invalidation |
| L1 | L0 plus key files read and assumptions | risk assessment and progress update |
| L2 | compact task result | milestone trace, patch/orchestrator review, context/task hashes |
| L3 | compact task result and design findings if any | design CR path, semantic trace, review, serial integration gate |

For L0/L1, the worker result and its `events.jsonl` entries are the trace. Do
not create a separate `IMPL-TRACE-*` or milestone-trace artifact for normal
L0/L1 tasks unless a higher-risk rule is triggered. For L2/L3, the orchestrator
generates milestone or semantic traces from the event log and referenced
artifacts.

For ordinary local work, Git commits or stable diff snapshots should be the
primary evidence for changed files and diff summaries. Compact events should
link the task to commit ids or diff snapshots, record verification and next
action, and add only the minimum semantic metadata that Git cannot provide:
functional impact, known exclusions, skipped verification, blockers, and route
changes.

Low-risk workers should spend time changing code and running verification, not
writing audit logs.

## Roadmap, Milestones, And Backlog

The implementation roadmap is optional. Create it only when the implementation
run needs medium/long-term guidance beyond the current milestone.

The roadmap belongs to the implementation stage, not the semantic-design stage.
It is `implementation_authority`: it guides phase sequencing and gate selection
for implementation, but it cannot define, edit, or override semantic contracts.

Layering:

| Layer | Artifact | Owns |
|---|---|---|
| Medium/long-term route | `project_roadmap.md` | Implementation phases, deferred work, pause conditions, next milestone direction. |
| Stage goal | milestone record in `implementation_pack.json` or `backlog.json` | One coherent capability and its exit criteria. |
| Task queue | `backlog.json` | Executable tasks, dependencies, blockers, and scheduling state. |
| Current execution | `current_task.json` | The selected bounded task and its task-local context. |
| Execution facts | `events.jsonl` | What actually happened: dispatch, result, verification, integration, invalidation, progress. |

Relationship:

```text
semantic contract
  -> implementation_pack
  -> optional project_roadmap
  -> milestone
  -> backlog
  -> current_task
  -> events
```

The roadmap answers "what direction should implementation take over the next
few phases?" A milestone answers "what capability is this phase trying to
complete?" Backlog answers "which bounded tasks are ready, blocked, done, or
cancelled?" Events answer "what actually happened?"

### Roadmap Creation And Update Rules

Create or update `project_roadmap.md` only when one of these is true:

- implementation needs more than the current milestone to stay oriented;
- a milestone closes and the next phase/gate should be restated;
- the implementation route changes;
- a probe or verification result invalidates the current route;
- cross-phase parallel exploration or independent review begins;
- pause conditions or explicitly deferred work change.

Do not update the roadmap for:

- ordinary L0/L1 local tasks;
- small probes or logging changes that do not change phase sequencing;
- compact event, backlog, or progress bookkeeping;
- evidence generation that only confirms an existing gate;
- proof-of-work narration.

When the roadmap changes, record a compact `events.jsonl` entry. If the change
closes or reopens a milestone, include the update in the milestone trace.
Ordinary L0/L1 task events do not update the roadmap.

Before launching large parallel exploration, independent review, or
cross-phase implementation, the orchestrator should read the roadmap and copy
the relevant phase boundaries into the subagent dispatch.

## Backlog And Progress

Backlog items are generated from semantic objectives and implementation pack
milestones.

`backlog.json` is the authoritative compact backlog snapshot. It is rebuilt from
`events.jsonl` only when the snapshot is missing or fails validation. In
expanded layouts, the same logical records may be split into backlog/progress
folders, but `INDEX.json` must still point to the current backlog snapshot,
progress summary, latest checkpoint event, and latest event offset.

The status vocabulary is deliberately small:

| Record | Status field | Allowed values |
|---|---|---|
| Backlog item | `backlog_status` | `ready`, `running`, `blocked`, `done`, `cancelled`, `rebase_required` |
| Task attempt | `attempt_status` | `created`, `dispatched`, `running`, `completed`, `failed`, `cancelled`, `timed_out` |
| Patch integration | `integration_status` | `not_integrated`, `integrated`, `rejected`, `rebase_required` |

Backlog `done` means the required patch, documentation update, or no-op
decision has passed its verification and integration gate. `integrated` is an
integration status, not a backlog item status.

Minimum backlog item:

```json
{
  "id": "BL-001",
  "semantic_refs": ["artifact ids"],
  "milestone_id": "MILESTONE-001",
  "backlog_status": "ready | running | blocked | done | cancelled | rebase_required",
  "risk_target": "L1 | L2 | L3",
  "depends_on": [],
  "next_task_id": "TASK-001 or null",
  "attempt_id": "ATTEMPT-001 or null",
  "attempt_status": "created | dispatched | running | completed | failed | cancelled | timed_out | null",
  "integration_status": "not_integrated | integrated | rejected | rebase_required",
  "capability_delta": {
    "category": "code_behavior | verification | blocker_removed | workflow_maintenance | discovery_only",
    "expected_system_effect": "short concrete effect or no_code reason"
  },
  "functional_impact": {
    "summary": "one sentence completion effect",
    "new_user_visible_or_system_behavior": true,
    "no_code_reason": null
  },
  "read_closure": ["paths or context ids"],
  "write_scope": ["paths"],
  "blockers": []
}
```

Every completed backlog item must record its functional impact. Valid
completion categories are:

- `code_behavior`: source, model, runtime, compiler, driver, or other system
  behavior changed and verification passed;
- `verification`: no production behavior changed, but a real regression,
  probe, golden test, or executable check was added or strengthened;
- `blocker_removed`: no code behavior changed, but a named blocker was removed
  and the next bounded implementation task is now possible;
- `workflow_maintenance`: process state only; useful when necessary, but not
  counted as functional implementation progress;
- `discovery_only`: read-only result; must produce a bounded next task,
  semantic escalation, or blocker.

Weak completion claims such as "updated trace", "refreshed backlog", or
"localized files" are not sufficient for `done` unless they are classified as
workflow maintenance or discovery and linked to the resulting next task,
blocker, or escalation.

No-code work is allowed only when it removes a real blocker, repairs workflow
state, discovers required build/test facts, routes a semantic finding, or
creates one executable next task. After two consecutive no-code backlog
completions, the orchestrator must either select a code-changing or
verification-strengthening slice, or record why no safe code slice exists. A
third consecutive no-code completion requires a compact status event before the
loop continues.

Minimum progress summary in `INDEX.json`:

```json
{
  "progress": {
    "total_backlog_items": 42,
    "ready": 10,
    "running": 1,
    "blocked": 2,
    "done": 29,
    "cancelled": 0,
    "rebase_required": 0,
    "current_milestone_id": "MILESTONE-001 or null",
    "current_task_id": "TASK-001 or null",
    "current_attempt_id": "ATTEMPT-001 or null",
    "last_event_id": "EVT-0100",
    "last_event_sequence": 100,
    "last_event_offset": 12345,
    "last_checkpoint_id": "CHK-001",
    "verification_state": "passing | failing | skipped | unknown",
    "blocked_reasons": []
  }
}
```

Progress is derived from backlog and events. On resume, recompute it before
selecting the next task and persist a `progress_updated` event if the stored
summary was stale.

Backlog and task status are advanced by events, not by chat memory.

Backlog status transitions:

```text
ready -> running -> done
ready -> running -> blocked
running -> ready
blocked -> ready
running -> cancelled
running -> rebase_required
rebase_required -> ready
rebase_required -> cancelled
```

`running -> ready` is allowed only when an attempt has failed or timed out and
the retry budget permits a fresh attempt. It must be accompanied by a terminal
attempt event.

Attempt status transitions:

```text
created -> dispatched -> running -> completed
created -> dispatched -> completed
created -> dispatched -> running -> failed
created -> dispatched -> failed
created -> dispatched -> running -> cancelled
created -> dispatched -> cancelled
created -> dispatched -> timed_out
created -> cancelled
```

`running` is recorded only when the platform can emit an `attempt_started`
event. If a platform starts work immediately after dispatch and provides no
separate start signal, a `worker_result` may legally close an attempt from
`dispatched`.

`failed` and `timed_out` are terminal for the attempt. A retry creates a new
`attempt_id` instead of reopening the old attempt.

Integration status transitions:

```text
not_integrated -> integrated
not_integrated -> rejected
not_integrated -> rebase_required
rebase_required -> not_integrated
rebase_required -> rejected
```

`integrated` is terminal for that patch result. Follow-up changes create a new
task or attempt.

Status mapping across task records:

| Source status | Attempt status | Backlog status | Integration status |
|---|---|---|---|
| task card `ready` | `created` or null | `ready` | `not_integrated` |
| task card `running` | `running` | `running` | `not_integrated` |
| worker result `completed` | `completed` | `running` until integration gate passes, then `done` | `not_integrated` until `patch_integrated`, then `integrated` |
| worker result `blocked` | `failed` | `blocked` | `not_integrated` |
| worker result `failed` | `failed` | `ready` if retry budget remains, otherwise `blocked` | `not_integrated` |
| worker result `cancelled` | `cancelled` | `cancelled` or `ready` if retry policy explicitly creates a new attempt | `not_integrated` |
| integration `rebase_required` | terminal attempt remains unchanged | `rebase_required` | `rebase_required` |

Implementation task-card status is local execution state. Backlog status is the
global scheduler state. Attempt status is immutable after it reaches a terminal
value.

Unknown statuses are invalid. A resume pass must route them to `blocked` with a
diagnostic event rather than guessing.

## Event Log

`events.jsonl` is the durable execution spine for the autonomous loop.

Minimum event shape:

```json
{
  "run_id": "RUN-20260528-001",
  "event_id": "EVT-0001",
  "sequence": 1,
  "offset": 12345,
  "checkpoint_id": "CHK-0000 or null",
  "time": "ISO-8601",
  "type": "task_created | dispatch_created | attempt_started | dispatch_timed_out | worker_result | risk_assessed | verification_result | patch_integrated | patch_rejected | map_invalidated | attempt_cancelled | attempt_retry_scheduled | orphan_patch_adopted | orphan_patch_discarded | task_rebased | manual_gate_required | design_finding_routed | progress_updated | event_log_recovered | checkpoint",
  "actor": "orchestrator | subagent id | tool id",
  "task_id": "TASK-001 or null",
  "milestone_id": "MILESTONE-001 or null",
  "attempt_id": "ATTEMPT-001 or null",
  "idempotency_key": "stable key for retry-safe replay",
  "event_status": "created | accepted | rejected | applied | blocked | terminal",
  "workspace_snapshot": "git sha, diff id, or null",
  "lease": {
    "lease_id": "LEASE-001 or null",
    "expires_at": "ISO-8601 or null"
  },
  "payload": {},
  "derived_from": ["event ids or artifact ids"]
}
```

For L0/L1, events are the trace. For L2/L3, events feed milestone or semantic
traces.

Compact task completion events should prefer generated evidence pointers over
agent-written prose. For code-changing work, the event should link to a commit
or stable diff snapshot and record only the routing facts Git cannot provide:

```json
{
  "type": "worker_result",
  "payload": {
    "process_mode": "compact_l0_l1",
    "git": {
      "repo": "repository id or path",
      "commit": "abc1234 or null",
      "diff_snapshot": "diff id when no commit exists",
      "changed_files_source": "git show --name-only abc1234"
    },
    "verification": {
      "command": "command or verification id",
      "status": "passed | failed | skipped",
      "summary": "short generated or copied result"
    },
    "functional_impact": {
      "category": "code_behavior | verification | blocker_removed | workflow_maintenance | discovery_only",
      "summary": "one sentence"
    },
    "known_exclusions": ["semantic contract unchanged"],
    "next_action": "continue | revise_task | create_design_cr | stop"
  }
}
```

When a task spans multiple repositories, record one Git pointer per repository.
If work cannot be committed, record a stable workspace snapshot or diff id and
treat it as weaker evidence than a commit. Do not mix unrelated semantic slices
into one commit if that commit will be used as compact trace evidence.

Offset semantics:

- `offset` is the byte offset at the start of this event line in
  `events.jsonl`;
- checkpoint `last_event_offset` is the byte offset immediately after the
  newline of the last fully parsed and applied event;
- replay starts at checkpoint `last_event_offset` and then applies complete
  JSONL records in sequence order;
- a partial final line or corrupt JSON object after the last complete event is
  ignored for replay and must be followed by an `event_log_recovered` event
  before normal dispatch continues.

Event state effects:

| Event type | Attempt effect | Backlog effect | Integration effect |
|---|---|---|---|
| `task_created` | none | create or update item as `ready` | `not_integrated` |
| `dispatch_created` | create `attempt_id` as `dispatched` and start lease | set item `running` | `not_integrated` |
| `attempt_started` | set attempt `running` | keep item `running` | unchanged |
| `worker_result` with `result_status=completed` | set attempt `completed` | keep item `running` until verification/integration | `not_integrated` |
| `worker_result` with `result_status=blocked` | set attempt `failed` | set item `blocked` | `not_integrated` |
| `worker_result` with `result_status=failed` | set attempt `failed` | set item `ready` if retry budget remains, else `blocked` | `not_integrated` |
| `worker_result` with `result_status=cancelled` | set attempt `cancelled` | set item `cancelled` unless retry event follows | `not_integrated` |
| `dispatch_timed_out` | set attempt `timed_out` | keep item `running` until a routing event follows | unchanged |
| `attempt_cancelled` | set attempt `cancelled` | set item `cancelled`, `ready`, or `rebase_required` as declared in payload | unchanged |
| `attempt_retry_scheduled` | create new `attempt_id` as `created` | set item `ready` | `not_integrated` |
| `orphan_patch_adopted` | create or mark adopted attempt `completed` | keep item `running` until verification/integration | `not_integrated` |
| `orphan_patch_discarded` | close or detach orphan attempt in payload | set item `ready`, `blocked`, or `cancelled` as declared in payload | unchanged |
| `verification_result` passed | no status change by itself | keep item `running` | `not_integrated` |
| `verification_result` failed | keep terminal attempt unchanged | set item `blocked` unless retry policy follows | `not_integrated` |
| `patch_integrated` | keep terminal attempt unchanged | set item `done` | `integrated` |
| `patch_rejected` | keep terminal attempt unchanged | set item `blocked`, `ready`, or `rebase_required` as declared in payload | `rejected` |
| `task_rebased` | old terminal attempt remains unchanged; new attempt not created yet | set item `ready` with new context/task hashes | `rebase_required -> not_integrated` |
| `manual_gate_required` | keep attempt unchanged | set item `blocked` | unchanged |

Any event whose payload declares a resulting status must match this table.
Otherwise replay must stop and route the item to `blocked` with a diagnostic
event.

Checkpoint event:

```json
{
  "type": "checkpoint",
  "sequence": 100,
  "payload": {
    "backlog_hash": "sha256:<hash>",
    "repo_index_hash": "sha256:<hash>",
    "current_task_hash": "sha256:<hash>",
    "workspace_snapshot": "git sha or diff id",
    "last_integrated_event": "EVT-0098",
    "last_event_offset": 12345
  }
}
```

Replay rules:

- events are applied in increasing `sequence` order;
- duplicate `idempotency_key` values are ignored after the first successful
  application;
- event `offset` values must be monotonic and match the physical JSONL file
  position for crash recovery;
- every dispatch creates an `attempt_id`;
- every dispatch has a lease; an expired lease with no terminal event produces
  `dispatch_timed_out`;
- an in-flight attempt with no terminal event is routed by policy to one of
  `cancel_attempt`, `retry_attempt`, `adopt_orphan_patch`, `rebase_task`, or
  `manual_gate`;
- every recovery decision must be recorded by one standard terminal or routing
  event: `attempt_cancelled`, `attempt_retry_scheduled`,
  `orphan_patch_adopted`, `orphan_patch_discarded`, `task_rebased`, or
  `manual_gate_required`;
- if there is no worker result and no workspace diff, cancel the attempt and
  retry within the retry budget;
- if workspace diff exists entirely inside the attempt `write_scope`, run risk
  classification and verification before adopting it as an orphan patch;
- if workspace diff touches outside `write_scope`, generated outputs are
  ambiguous, or base/context hashes no longer match, block the backlog item and
  require rebase or manual gate;
- workspace diff without a matching integration event blocks autonomous
  continuation until it is adopted by policy, integrated, or explicitly
  discarded by an approved cleanup action recorded as `orphan_patch_discarded`;
- checkpoint hashes must match reconstructed snapshots before the loop resumes
  from that checkpoint.

## Hot Artifact Compaction

`backlog.json` and `events.jsonl` are hot recovery files. They should stay
small enough for context recovery and routine bootstrap reads. Long-term
history must be archived, not silently discarded.

Compaction should be considered when:

- `backlog.json` or `events.jsonl` reaches about 1 MB;
- roughly 25 completed tasks have accumulated since the last compaction;
- context recovery spends noticeable time scanning old task history;
- a milestone closeout can summarize older compact events.

Compaction rules:

- archive old backlog entries and event ranges under an implementation archive
  directory;
- write a manifest with source path, archived range, retained range, counts,
  byte sizes, SHA-256 hashes, and checkpoint boundary;
- keep recent backlog items and recent events in hot files, plus archive
  pointers sufficient for audit and replay expansion;
- preserve event sequence and offset semantics for the retained hot file;
- add a compact `checkpoint` or `progress_updated` event after compaction;
- classify compaction as `workflow_maintenance`, not functional progress.

Default resume reads hot files only. Archive expansion is reserved for audit,
conflict recovery, stale or missing evidence, milestone review, or explicit
user request.

## Map Freshness Policy

Every integrated code change must produce map freshness information.

`repo_index.json` must keep enough reverse pointers to answer:

- which context packs read this file or module;
- which task cards include it in `read_closure` or `write_scope`;
- which dispatches and in-flight attempts were built from those task cards;
- which repo-index slices or language-pack records contain stale facts.

Minimum map invalidation:

```json
{
  "changed_files": ["paths"],
  "map_invalidation": {
    "files": ["paths"],
    "affected_modules": ["module ids if known"],
    "dependency_index_hits": ["module ids, symbols, or unknown"],
    "read_closure_hits": ["task ids whose read_closure touched changed files"],
    "write_scope_hits": ["task ids whose write_scope touched changed files"],
    "invalidates_context_packs": ["context ids or paths"],
    "invalidates_task_cards": ["task ids"],
    "invalidates_dispatches": ["dispatch ids"],
    "pending_attempts_action": [
      {
        "attempt_id": "ATTEMPT-001",
        "action": "keep | cancel | rebase | manual_gate",
        "reason": "why this attempt is or is not stale"
      }
    ],
    "needs_reindex": false,
    "reason": "changed file content"
  }
}
```

Rules:

- L0/L1: invalidate changed files and affected modules; do not rebuild unless
  the next task needs stale slices.
- If `dependency_index_hits` is `unknown`, conservatively mark dependent
  ready tasks as `rebase_required` and route in-flight attempts to `rebase` or
  `manual_gate` unless the context builder proves the changed files are outside
  their read/write closure.
- Before selecting a ready task, check its `read_closure`, `write_scope`,
  context pack, task card, and in-flight dispatch against the latest
  invalidation records. Stale ready tasks move to `rebase_required` before
  dispatch.
- L2: refresh affected repo index slices, context packs, and task cards before
  dependent work continues.
- L3: invalidate or rebase affected implementation pack, task cards, context
  packs, verification objects, and semantic references after CR integration.

## Semantic Feedback Loop

When implementation discovers a semantic gap:

```text
worker_result.design_findings
  -> orchestrator classification
  -> semantic feedback agent
  -> CR draft
  -> artifact workflow integration gate
  -> affected implementation records invalidated or rebased
```

The worker can report. The orchestrator can route. The semantic Integration
Agent writes authority.

## Human Intervention Triggers

The autonomous loop should continue without user input unless one of these
conditions occurs:

- L3 semantic change requires explicit approval by policy
- required permissions, network, dependency installation, or destructive action
  are unavailable
- repeated verification failure exhausts retry budget
- acceptance criteria conflict with repository reality
- security, data migration, or external protocol risk cannot be bounded
- semantic CR is blocked by missing product decision
- the backlog has no ready task and no safe recovery route

## Resume Procedure

On resume:

1. Read the local bootstrap (`AGENTS.md`, `CODEX_MUST_READ.md`, or equivalent)
   and process policy if present.
2. Read `current_task.json`, `backlog.json`, the tail of `events.jsonl`, and
   repository status.
3. Read `output/current/INDEX.json` and implementation `INDEX.json` only when
   the bootstrap or current task requires authority pointers, hashes, milestone
   state, or recovery checks.
4. Replay `events.jsonl` from the last known valid checkpoint when recovery,
   stale progress, orphan diffs, or inconsistent hot artifacts are detected.
5. Recompute current backlog, current task, map freshness, in-flight attempts,
   progress summary, and risk state as needed for task selection.
6. Check workspace diff against the latest integration event or compact Git
   pointer before selecting a new task.
7. Classify the next task into a process mode.
8. Read full SOP sections only when the process mode, bootstrap trigger, or
   recovery condition requires them.
9. Route in-flight attempts using the attempt policy.
10. Persist corrected progress if the stored summary was stale.
11. Continue from the next ready semantic slice or route the detected
    inconsistency.

## Acceptance Criteria

The autonomous implementation loop is acceptable only if:

- semantic artifacts are the only source of semantic truth;
- backlog and task status can be reconstructed from durable artifacts;
- worker tasks are bounded semantic slices and normally L0/L1 or `l2_lite`;
- milestone L2/L3 risk is owned by the orchestrator, not the worker;
- L2/L3 capability envelopes are preserved even when inner implementation
  slices use compact evidence;
- bootstrap files are sufficient for ordinary resume without rereading the full
  SOP stack;
- each selected task has an explicit process mode or equivalent compact
  classification;
- ordinary L0/L1 tasks use compact events and Git/diff pointers instead of
  full traces unless a heavy-artifact trigger fires;
- completed backlog items record functional impact or a no-code category;
- no-code streaks are bounded or explicitly justified;
- subagents are launched from role specs and dispatch packets;
- subagent hidden context is never authority;
- subagents are used only when they materially reduce risk, latency, or context
  pressure, or when independent scopes permit useful parallelism;
- ordinary worker results are compact;
- hot backlog and event files can be compacted without losing archive,
  checkpoint, hash, or replay information;
- map invalidation exists for every integrated patch;
- design findings route through CRs before semantic authority changes;
- the loop can pause and resume without losing state.
