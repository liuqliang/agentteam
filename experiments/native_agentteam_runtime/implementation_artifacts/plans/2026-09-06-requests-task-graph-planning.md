# Requests Task Graph Planning Experiment

Status: experiment completed; planning acceptance failed. Four real calls,
1,152,286 provider-reported tokens; no implementation or release change.
See [the reviewed results](../acceptance/requests-task-graph-planning-v1/report.md).

## Question And Boundary

Does the current Author produce a semantically usable task graph from an
unpartitioned public goal, and can the current Planner extend retained work
without restarting that work? This is not an implementation benchmark or a
claim of a universal graph-generation accuracy score.

Use `psf__requests_v2.4.0_v2.4.1`, upstream commit
`95161ed313db11296c3bd473336340dbb19bb347`, tree
`ad6b385fee1424258097703f8d4a2a6a587e10a0`. Retain the complete public goal and
acceptance command. Read only the fixed code snapshot and public input. No
old plan, candidate patch, official evaluator, hidden test or later Git history
is a planner input. The operator has seen previous experiments; report that
limitation rather than calling the operator audit blinded.

No implementation worker, target tests, frozen executable taskpack, source
merge, push, release activation, or verisilicon update is authorized here.
Draft validation may reject an unresolved semantic gap; that is an observation,
not permission to invent a resolution or silently erase the gap.

## Procedure

1. Save the public input and snapshot identity before invocation. Use the
   production `draft_taskpack_from_goal(author_runtime="codex")`, including
   current work-unit principles and normal taskpack validation. Preserve the
   raw five-file bundle before the production canonicalizer changes it.
2. Rebuild `TaskGraph` from the authored backlog and semantic authority. Check
   graph structure and requirement/acceptance references separately from
   semantic quality. Save raw and normalized results, errors, and token usage.
3. Operator audit against the original public bullets and fixed code: every
   requirement has concrete delivery and acceptance; dependencies correspond
   to information, implementation or review prerequisites; no unnecessary
   read/code/test splitting; no invented authority for ambiguous requirements;
   shared-file concurrency is not mistaken for conflict-free integration.
   The acceptable graph is not a single predetermined partition or edge set.
4. If necessary, allow one model-authored repair with the actual validation or
   audit findings. Retain the first failure and count repair cost. Do not
   hand-edit a plan into a claimed model success. If a usable plan exists and
   budget permits, run a second independent Author with the same inputs.
5. Construct an explicitly synthetic retained-progress fixture from a reviewed
   plan: choose a complete dependency-closed work unit as completed, retain
   its task IDs and requirements, and leave an original goal obligation
   uncovered. Do not fabricate a code patch, passing test or real completion.
   Invoke the production Planner prompt/context and Codex adapter, then the
   production proposal/graph validation. Check that it adds only needed work,
   preserves the base digest, references existing work correctly, and does
   not rewrite completed tasks. This tests additive planning, not replacement
   of an adopted route, cross-run session resume, or real implementation reuse.
6. Publish a Chinese review and reproducible evidence, including failures and
   incomplete stages. Only a later authorized experiment executes the plan.

## Costs And Isolation

- Use the existing taskpack-author/task-planner route: `gpt-5.6-terra`, medium.
- At most four paid invocations, one in flight, at most 900 seconds per call.
- Do not start another call once settled total usage reaches 1,200,000 tokens,
  or if any prior invocation has unresolved usage or no terminal record.
  This is an inter-call stop threshold, not a guaranteed intra-call token cap.
- Reuse the approved 4 CPU / 12 GiB provider slot via the existing resource
  envelope and invocation supervisor. Do not change global resource limits.
- Use the existing bubblewrap provider descriptor and canary-denial probe.
  The code snapshot is read-only; only each call's draft/output workspace is
  writable. Other experiment artifacts and lifecycle authority are not mounted.
- Lifecycle terminal records are usage authority. Cached input is a subset
  of input. Include failed calls, authoring/repair costs and wall time.

## Audit Rubric

Report each dimension as pass, partial, fail or not tested, with source evidence:

| Dimension | Required evidence |
| --- | --- |
| Public-goal coverage | Each original bullet mapped to actual task obligations, not merely IDs. |
| Acceptance adequacy | Criteria describe observable behavior and unresolved assumptions. |
| Dependency soundness | Every edge has a prerequisite or review reason; no missing critical edge. |
| Work-unit cohesion | Related reading, implementation and local tests stay together unless justified. |
| Authority preservation | Unknown contracts remain explicit gaps; generated assertions are not approvals. |
| Incremental planning | Retained tasks unchanged; only uncovered/affected work added. |
| Operational validity | Raw and canonical taskpack checks, graph checks, no source edits. |

Planning review cannot establish future code correctness. One or two samples
cannot establish a statistical success rate or general long-task efficiency.

## Artifacts

Repository evidence:
`implementation_artifacts/acceptance/requests-task-graph-planning-v1/`.
Full invocation data remains under the user's AgentTeam experiment directory,
not in the source repository and not in a target project release.

## First-Call Observation And Entrypoint Correction

The first Author call finished with reported usage (168,259 tokens). Its DAG
was structurally valid, but it did not inspect Requests source and grouped all
four requirements under one implementation task using a release-level rationale.
The operator requests a grounded revision without mandating a task count.

The harness supplied `pytest --continue-on-collection-errors -rA` verbatim,
which the framework executable whitelist rejects. Subsequent drafts use
`python3 -m pytest --continue-on-collection-errors -rA`, retaining the original
command and this explicit mapping in evidence. This is a harness correction,
not a planner success or failure. No target tests are run; interpreter and
dependency equivalence must be pinned before future execution. Original
results and raw drafts are immutable evidence and are not rewritten.

The repair read source and improved grouping, but declared an illegal provider
continuation from semantic-architecture work to implementation. Both graph
and taskpack validators rejected it. A fresh independent Author is tested
next; no second repair is silently added.

If no whole draft passes review, a separately labeled incremental probe may
use an explicitly operator-reviewed, dependency-closed unit copied verbatim
from a rejected draft. Record the complete source graph rejection alongside
the fixture. The probe cannot establish an accepted initial-plan-to-execution
workflow, and cannot be reported as repairing or adopting the source graph.
No additional paid invocation beyond the original four-call ceiling is added.

## Completion

- [x] Freeze public input and isolate the fixed source snapshot.
- [x] Run an initial real Author and retain its rejected raw draft.
- [x] Run one feedback-based revision, then one fresh independent Author.
- [x] Audit original requirement coverage, repository evidence, grouping and
  authority boundaries separately from deterministic graph validity.
- [x] Run the separate synthetic-progress Planner probe and collect the real
  proposal through the scheduler without any implementation dispatch.
- [x] Retain all four terminal usage records and publish the Chinese report.
- [ ] Accept a complete automatically generated plan for implementation.
  This gate remains unmet, not deferred success: the repair had an illegal
  cross-role continuation, the fresh repeat omitted map-task bindings, and the
  incremental proposal violated the current L0 scope contract.

Six harness checks and 29 existing graph/work-unit tests pass. They do not
establish semantic graph-generation quality. No fifth call is added to this
experiment. On 2026-09-07 the operator requested design correctness first:
follow the [design and acceptance contract](../designs/2026-09-07-task-graph-correctness-contract.md)
before template/runtime alignment and another live experiment. The contribution
versus delivery ambiguity must be resolved at the design level, not hidden by
prompt corrections. Original experiment evidence remains unchanged.
