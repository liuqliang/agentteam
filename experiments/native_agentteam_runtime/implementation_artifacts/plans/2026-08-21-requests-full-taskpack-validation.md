# Requests Full Taskpack Validation

## Objective

Execute the complete planning result for
`psf__requests_v2.4.0_v2.4.1` through AgentTeam and determine whether the new
goal-scale, milestone-risk, and worker-risk split produces a complete candidate
without collapsing the release goal into one worker turn.

This is an execution validation of the accepted planning artifact, not a
single-worker baseline and not a re-authoring experiment.

## Frozen Input

- Repository: `https://github.com/psf/requests.git`
- Source commit: `95161ed313db11296c3bd473336340dbb19bb347`
- Planning authority:
  `experiments/native_agentteam_runtime/implementation_artifacts/acceptance/task-scale-routing-planning-v1/requests-plan.json`
- Whole-goal scale: `S2`
- Public requirements: 4
- Implementation milestones: 3
- Implementation tasks: 3

Workers may read only the public goal, task-specific scopes, the source
repository, and controller-published runtime evidence. Benchmark gold patches,
evaluator-only state, sibling-mode artifacts, and existing outcome artifacts
are forbidden.

## Execution Shape

Run three independent implementation tasks from the same source commit:

1. `TASK-012`, `MS-01`, `L2`: optional security extra and Certifi/fallback CA
   selection;
2. `TASK-022`, `MS-02`, `L1`: urllib3 `ProtocolError` translation at the
   Requests adapter boundary;
3. `TASK-032`, `MS-03`, `L2`: bounded self-redirect-cache handling.

Use adaptive cost-aware routing so the runtime selects the model from role and
worker risk. Allow up to three implementation attempts in flight. Do not add a
repo-map model call: the accepted planning artifact already supplies bounded
read/write scopes and the repository is compact.

Use milestone-level independent review. `MS-01` and `MS-03` each receive one
reviewer after their implementation task integrates. `MS-02` uses worker
focused verification plus controller verification because it is `L1`.

## Verification

Controller verification must be frozen before execution and must not use a
public network service. It must check:

- package metadata exposes a non-empty `security` extra without making all
  security dependencies mandatory for ordinary installation;
- Certifi is preferred when importable and the bundled CA file remains the
  fallback when Certifi is unavailable;
- an urllib3 `ProtocolError` raised by the adapter connection is translated to
  a Requests-facing `ConnectionError` carrying the prepared request;
- a redirect-cache self-cycle terminates and reaches the adapter instead of
  spinning forever;
- `git diff --check` passes.

Workers may add focused deterministic tests. The controller replays accepted
worker verification additions. The complete target test command remains
`pytest --continue-on-collection-errors -rA`, but the host Python 3.12 result is
not authoritative because Requests 2.4.0 imports removed `collections`
aliases and much of its historical test suite requires external HTTP services.

After AgentTeam integration completes, run the candidate in the frozen
SWE-Bench evaluator image
`ghcr.io/epoch-research/swe-bench.eval.x86_64.psf__requests-2193`, whose pinned
manifest digest is recorded in the existing evaluator authority. Keep that
evaluation outside worker-visible state.

## Acceptance

The validation is successful only if:

- all three implementation tasks reach terminal accepted results;
- both required milestone reviews accept the integrated milestone or produce a
  bounded repair that later passes;
- all four public requirements retain task-level and final evidence;
- the integration baseline contains the combined candidate without unresolved
  patch conflicts;
- frozen controller verification passes;
- provider-reported usage is available for every model invocation;
- the official evaluator result is recorded separately from runtime evidence;
- no source merge, push, or release activation occurs.

An incomplete implementation, missing requirement, unresolved review,
unavailable token record, infrastructure-only failure, or taskpack/runtime bug
is retained as an experimental result rather than manually hidden.

## Stop Boundary

Stop after candidate integration, controller verification, official evaluator
execution, and operator review. Do not merge the candidate into the source
checkout, push it, inspect the gold patch from a worker context, or modify the
frozen taskpack after launch.

## Execution Result

The validation executed on 2026-08-21. The corrected runtime path completed
all three implementation tasks and both milestone reviews, combined their
patches in one integration baseline, and retained provider usage for every
model call. The candidate passed the operator-owned public-contract verifier
but did not resolve the frozen official evaluator. It is therefore retained as
a failed quality result, not an accepted Requests solution.

The run also found two orchestration defects and one task-contract defect:

- release-wide verification had initially been applied after every isolated
  task patch instead of only after the complete candidate was assembled;
- explicit model-output error codes could be hidden by incidental transient
  words in free-form stdout, preventing the intended model escalation;
- the manually authored execution taskpack strengthened the accepted planning
  artifact's unresolved security-dependency requirement into an unsupported
  requirement that the extra contain Certifi.

Full evidence and token accounting are recorded in
`implementation_artifacts/acceptance/requests-full-taskpack-validation-v1/`.

## Runtime Remediation

The defects found by this validation are now represented as runtime contracts,
not one-off Requests taskpack conventions. The implementation and migration
rules are recorded in
`implementation_artifacts/plans/2026-08-21-taskpack-execution-correctness-hardening.md`.

The accepted Requests planning artifact remains unchanged. A future execution
taskpack must preserve its unresolved `security` dependency-set gap, route that
gap through semantic architecture, and only then freeze a v2 implementation
taskpack with separate task-delta and final-candidate verification commands.

## V2 Contract Rerun

The v2 rerun completed on 2026-08-22. It added the required semantic preflight,
operator resolution, explicit semantic authority, per-task delta verification,
one final-candidate verifier, strict artifact-worker output schemas, and a
repo-map handoff. Protocol and redirect tasks integrated concurrently-produced
patches into one baseline. A bounded recovery taskpack then reused that
baseline and handoff to complete the security task after a controller-language
false rejection.

The complete candidate passed the digest-pinned public verifier. The frozen
official evaluator accepted the patch but reported `1/2` F2P, `129/136` P2P,
and score `0.639706`; the candidate therefore remains rejected. The recovery
reviewer also covered only the current run's security delta, not the inherited
protocol and redirect deltas. Full v2 evidence, frozen taskpacks, verifier
sources, token accounting, and review are retained in
`implementation_artifacts/acceptance/requests-full-taskpack-validation-v2/`.
