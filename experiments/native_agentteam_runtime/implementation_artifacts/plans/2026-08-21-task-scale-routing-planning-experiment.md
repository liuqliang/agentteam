# Task Scale And Risk Routing Planning Experiment

## Purpose

This experiment tests whether AgentTeam can distinguish whole-goal workload
from milestone risk and bounded worker-task risk before any implementation is
dispatched. It addresses the observed failure where a release-sized SWE-EVO
goal was routed as one `L1` task because a benchmark PR-record proxy labeled
the instance `low`.

The experiment is planning-only. It may inspect the public task and repository
snapshot, but it must not edit a target repository, run implementation workers,
run acceptance tests, inspect evaluator-only data, or produce a candidate
patch.

## Inputs

Use the three already selected SWE-EVO instances so the new plans can be
compared with the frozen proxy strata:

| Instance | Historical proxy | Historical runtime route |
| --- | --- | --- |
| `psf__requests_v2.4.0_v2.4.1` | `high`, 15 PR records | `L3` |
| `dask__dask_2023.3.2_2023.4.0` | `low`, 0 PR records | `L1` |
| `iterative__dvc_2.19.0_2.20.0` | `medium`, 3 PR records | `L2` |

The historical fields are comparison data only. A planner must not use them to
derive the new classification.

## Three Independent Classifications

### Whole-goal scale

`goal_scale` estimates workload and planning horizon, not semantic risk:

| Level | Meaning |
| --- | --- |
| `S0` | One localized obligation with a known verification surface. |
| `S1` | One bounded capability or a few tightly coupled obligations in one module family. |
| `S2` | Several capabilities, multiple module families, or multiple distinct verification surfaces. |
| `S3` | A release/program-sized goal requiring multiple milestones or sustained replanning. |

The planner must derive this level from the public requirements and bounded
repository inspection. Useful signals include independent requirement count,
semantic groups, module families, dependency boundaries, verification
surfaces, uncertainty, and whether one worker turn can plausibly close the
goal. File count alone is not decisive.

### Milestone risk

`milestone_risk` controls semantic and integration review for one capability
envelope:

- `L0`: mechanical or documentation-only change with deterministic checks;
- `L1`: bounded implementation with no material contract or cross-module risk;
- `L2`: cross-module behavior, public API/configuration/compatibility impact,
  uncertain verification, or substantial integration risk;
- `L3`: architecture or semantic authority is unclear and implementation must
  wait for an authority decision.

### Worker risk

`worker_risk` applies only to one bounded implementation slice. A large `S3`
goal may contain ordinary `L0/L1` worker tasks while retaining `L2` milestone
risk. Splitting a milestone must not erase its review requirements.

## Planning Procedure

For each instance, one fresh planner must:

1. read only `worker_visible` task and repository identity from the tracked
   candidate bundle;
2. inspect the corresponding repository snapshot without modifying it;
3. atomize every explicit public requirement into a stable requirement ID;
4. group requirements into semantically closed milestones;
5. divide milestones into bounded worker tasks using shared behavior,
   verification, dependencies, and rollback boundaries;
6. classify whole-goal scale, each milestone risk, and each worker risk
   independently;
7. map every requirement to one or more tasks, or explicitly mark it
   `verify_existing`, `documentation_only`, `external`, or `unclear`;
8. declare the plan incomplete if any requirement is uncovered;
9. recommend initial exploration and execution shape without dispatching it.

A worker task should normally cover one to three strongly coupled obligations.
Larger groups require an explicit coupling explanation. A task may touch
multiple files when they share one semantic and verification boundary.

## Acceptance

The experiment passes planning review only when all three outputs:

- validate against `task_scale_routing_plan.schema.json`;
- retain every explicit public requirement with source text;
- report exact, internally consistent requirement coverage counts;
- contain at least one milestone and one bounded worker task;
- separate `goal_scale`, `milestone_risk`, and `worker_risk`;
- do not use PR-record count as classification evidence;
- contain no target-repository modifications or implementation results;
- make old/new classification differences inspectable.

The comparison must answer:

1. Did the historical proxy understate or overstate whole-goal workload?
2. Did any generated worker task absorb unrelated requirements?
3. Did task slicing preserve milestone-level risk?
4. Were any requirements omitted, ambiguously deferred, or assigned only to a
   generic final verification task?
5. Would the generated documents be sufficient to guide later implementation
   without claiming that implementation has begun?

## Stop Boundary

Stop after publishing the three planning documents and their comparative
review. Do not freeze them as executable AgentTeam taskpacks, invoke an
implementation or review worker, execute target tests, generate a candidate
patch, score a benchmark mode, merge, push, or activate a release.
