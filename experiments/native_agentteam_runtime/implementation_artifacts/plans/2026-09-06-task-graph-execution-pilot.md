# Task Graph Execution Pilot

Status: first implementation verified locally, without live model calls.
The operator requested task-graph integration and verification on 2026-09-06.
No benchmark, release activation,
target-project update, or automatic source merge is authorized by this pilot.

2026-09-07 follow-up: the live planning audit exposed that requirement
contributions are not sufficient to identify complete delivery arrangements.
The results below remain historical evidence, not a semantic-correctness claim.
Before another experiment, apply the
[design and acceptance contract](../designs/2026-09-07-task-graph-correctness-contract.md).
Its new delivery semantics are not yet implemented by this pilot.

## Objective

Make the existing task dependency graph participate in execution and rolling
planning, not just reporting. Preserve decisions as choice and authorization
authority. Follow the approved
[decision/task-graph boundary](2026-08-06-decision-centric-execution-graph.md#goal-decision-and-task-graph).

## Existing Mechanisms

Backlog items already contain `depends_on`; the two-phase scheduler dispatches
ready tasks and accepts additive planner proposals in bounded waves. Frozen
taskpacks can bind tasks to semantic requirements and decisions. Reuse these
sources rather than inventing a second editable graph or a graph database.

## Scope

1. Build a deterministic graph view from the backlog and declared goal and
   requirements. Separate requirement contributions from execution dependencies.
   Validate duplicate IDs, unknown dependencies, and cycles using the standard
   library. A structural digest excludes runtime progress.
2. Use graph readiness in the two-phase scheduler, retaining existing review,
   permission, resource, and decision gates. Expose blocked dependencies and
   unmet requirements to the existing planner context with bounded excerpts.
3. Accept additive graph revisions through the existing planner proposal path.
   Preserve requirement/acceptance bindings, reject stale plan revisions before
   mutation, and record the planner's rationale as an execution decision when
   the run has decision authority. Ordinary progress creates no new decisions.
4. Reconstruct the graph on restart from retained plans and state. Reuse done
   tasks; do not require a second full graph file per tick or per worker.
5. Distinguish work completion from goal acceptance. Child completion is not
   proof of the parent goal. Keep final verification and post-backlog gates;
   expose missing coverage rather than inventing successful acceptance.

First-version revisions add tasks and dependencies without rewriting existing
tasks. Replacing an adopted route, changing goals, and invalidating already
accepted results remain explicit follow-up design work. No universal semantic
decomposition algorithm, guaranteed correctness, or token-saving claim follows
from this pilot.

## Verification

- [x] Graph unit tests: readiness, fan-out/fan-in, invalid graphs, stable plan
  identity across progress, requirement coverage, bounded context.
- [x] Scheduler integration: real dispatch/collect paths with deterministic
  worker results, additive second wave, decision provenance, and restart.
- [x] Negative integration: stale proposal and invalid requirement references
  cannot partly mutate the backlog; child completion cannot accept a root goal.
- [x] Compatibility: existing runtime, planning, decision, and taskpack tests.
- [x] Record results and limitations here. A deterministic worker fixture is
  not evidence of model planning quality or long-task token efficiency.

## Results

The runtime/decision regression group passes 345 tests, including 17 focused
task-graph tests and the existing 311-test runtime suite. No model is invoked.

The separate taskpack suite ran 420 tests: 416 passed, two were skipped by
their existing conditions, and two tracked-blueprint tests initially failed
because the workspace Git directory is `.git-real`, not `.git`. Those two
tests passed on rerun with explicit `GIT_DIR` and `GIT_WORK_TREE`. No tests,
repository checks, or Git layout were changed to conceal the environment
issue. `git diff --check` also passed.

Reproduce the graph/runtime group from the repository root:

```bash
env PYTHONPATH=experiments/native_agentteam_runtime/m0_runtime:experiments/native_agentteam_runtime/m0_runtime/tests \
  python3 -m unittest test_task_graph test_decision_runtime \
  test_decision_artifact_lifecycle test_decision_ledger test_monolith_ownership test_m0_runtime
```

The taskpack suite uses `python3 -m unittest discover` with the same runtime
`PYTHONPATH`, the `m0_runtime/tests` directory, and pattern `test_taskpack.py`.
Only the two tests named `test_tracked_phase1_blueprint_dry_run_has_exact_task_and_edge_counts`
and `test_tracked_phase2_blueprint_dry_run_has_exact_task_and_edge_counts` need
the explicit Git environment in this workspace. Do not export that environment
for the whole suite: other tests deliberately create independent Git fixtures.

### Execution Contract

`TaskGraph` is rebuilt from `backlog.items` and the authorized goal/requirements
in `task_graph_contract`, retained in the existing scheduler state. The native
two-phase execution path uses it without a new CLI switch:

1. The planner receives goal gaps, dependency states, a structural plan digest,
   and the decisions associated with current tasks. The initial taskpack still
   defines the goal and authority.
2. A proposal adds tasks under the same milestone. Each declared requirement
   contribution needs an acceptance binding. Existing write-scope, role, risk,
   and review checks remain in force.
3. The scheduler validates the proposal against the planner's base digest and
   the current DAG. For decision-bound runs, it publishes one planner-authored
   execution decision and one immutable revision contract, then adopts the
   tasks in its retained backlog. Workers inherit that execution decision.
4. The scheduler dispatches graph-ready tasks subject to existing runtime
   capacity and gates. Workers receive their dependencies and acceptance
   bindings, not a copy of the entire graph.
5. Completion updates progress, not plan identity. A remaining unassigned
   requirement can trigger the next existing bounded planning wave. Reaching
   the configured wave limit does not imply the goal was achieved.
6. All contributions being done produces `awaiting_acceptance`, not proof of
   goal completion. Existing final verification and milestone gates still
   decide acceptance. Missing contributions or unfinished work prevent a
   goal-linked run from emitting normal completion.

The planner graph excerpt includes at most 48 nodes and 48 requirements, with
320-character text excerpts, omission counts, and a full-state locator for
selective reading. This bounds the new graph excerpt, not all legacy planner
context fields or the model's subsequent reading. It is not a token budget.

### Storage And Recovery

- Existing scheduler state retains the adopted backlog, goal contract, and
  compact `task_graph_revisions` references. It is the operational state, not
  a new semantic authority.
- `<run>/contracts/task_graph/<digest>.json` records the tasks added by one
  adopted planner revision, its reason, author, parent decision, and old/new
  plan digests. It does not copy the whole graph or execution history.
- The existing decision ledger links that contract under artifact kind
  `contract`; no new decision kind or artifact kind is introduced.
- No standalone graph file is written per tick. Normal task progress does not
  create an extra graph decision. Existing evidence and acceptance records
  remain unchanged.
- Restart rebuilds graph state and task/decision bindings. Revision contracts
  must match the ledger artifact digest, and retained task structure must
  match the adopted revision. Frozen taskpack bindings are not rewritten.
- Revision publication is idempotent when the same accepted proposal is
  replayed. This pilot does not claim an atomic transaction spanning the
  filesystem, decision ledger, and scheduler state under every crash point.

### Verified Scenario

The integration fixture uses actual scheduler dispatch, mailbox collection,
validation, state persistence, and decision-ledger paths with simulated worker
results. It runs two parallel tasks `A` and `B`, releases dependent task `C`
only after both are accepted, reconstructs the scheduler during execution,
then lets a second planner wave add `D` for the remaining requirement.
There are two structural revision contracts, not one per task or progress
update. The goal proceeds to the existing completion path only after `D`.

Negative tests cover stale proposals, dependency cycles, unknown references,
unbound requirement claims, missing rationale, failed prerequisite work,
missing goal coverage, altered revision contracts, and retained task drift.
Planner completion now comes from actual backlog status; a merely processed
failed attempt is no longer reported as completed work.

A local synthetic probe over 1,000 nodes and 999 dependencies measured roughly
4.4 ms per reconstruction (best of three groups of five repetitions). Its
default planner graph excerpt was 12,686 JSON bytes. This is a small in-process
overhead probe, not a concurrent-runtime benchmark or model-cost comparison.

### Next Experiment

No live model or SWE-EVO evaluation is included in this pilot. The next
separate experiment should use a small, fully specified task with at least two
independent contributions and one joint acceptance step. Let Codex author the
initial plan and a follow-up revision, then measure missing requirement
coverage, repeated work, operator interventions, outcome, tokens, and elapsed
time. A later Requests comparison should use the same complete goal and
budgets across routes, not a hand-selected partial task.

Legacy backlogs without declared requirements retain dependency scheduling;
the graph does not invent requirements or claim semantic completeness. The
pilot also does not implement arbitrary subtree replacement, invalidation of
accepted work, or automatic rewriting of goal acceptance criteria.
