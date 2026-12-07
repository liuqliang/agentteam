# Native Runtime Long-Term Roadmap

Status: active implementation roadmap for the native AgentTeam runtime
experiment.

This document records the medium and long-term direction for the native
runtime implementation after M22. It is not a semantic architecture authority
document and it is not a per-milestone implementation plan. Its job is to keep
the implementation sequence coherent across multiple milestones.

## Artifact Role

The roadmap answers:

- what capability layer should be built next;
- what milestone-level acceptance means;
- which design risks require an explicit decision before implementation;
- which tempting features are intentionally outside the current route.

The roadmap does not replace:

- `system_framework.md`, which explains the top-level system architecture;
- `runtime_model.md`, which explains the runtime actor and message model;
- `implementation_artifacts/m0_file_runtime.md`, which records implemented
  runtime behavior;
- milestone design and plan files under `implementation_artifacts/designs/` and
  `implementation_artifacts/plans/`.

Milestone plans may refine the details of a roadmap item. If implementation
evidence shows that the roadmap is stale, the controller or integrator should
update this file after the milestone result is validated. A worker agent may
emit a roadmap feedback proposal, but it should not directly mutate this
roadmap as part of ordinary code work.

## Current Baseline

The task-graph execution pilot now has a bounded follow-up for coherent work
units and declared session continuation. See
[the implementation and experiment contract](plans/2026-09-06-cohesive-work-units.md).
It preserves decision authority and independent review; automatic continuation
is initially limited to compatible accepted predecessors within one run.
The controlled small-task experiment does not establish long-task planning
quality or general token savings.
The planning-only audit used the complete public Requests goal and actual
Author/Planner calls; see
[the graph-generation experiment](plans/2026-09-06-requests-task-graph-planning.md).
It separates structural validity, semantic plan quality, and synthetic
incremental planning; target implementation remains outside that experiment.
All four calls are complete; planning acceptance failed. Before another live
experiment, follow the
[execution-graph design and acceptance contract](designs/2026-09-07-task-graph-correctness-contract.md):
distinguish requirement relevance, planned delivery, task completion, and goal
acceptance; preserve authorization and integration boundaries. The ordered
work is design audit, minimal contract/runtime alignment, provider-free
counterexample verification, then a separately bounded planning experiment.
The approved minimal `task_graph.v2` contract is now implemented: explicit
requirement delivery is separate from task relevance, revisions are additive
and recoverable, and acceptance stays bound to the actual code/plan contract.
Provider-free graph checks passed (126 tests). Full runtime discovery passed
with 1,466 successful tests and seven conditional skips; see the design
document's implementation record for reproduction and limitations.
This is not evidence of improved real-model planning quality or approval for
arbitrary graph replacement. Historical results and existing releases stay
unchanged. The new planning-only Requests validation result follows.

That separately bounded [v2 planning experiment](acceptance/requests-task-graph-planning-v2/report.md)
is now complete, with planning acceptance failed: two fresh Authors and one
operator-feedback repair produced no valid complete taskpack. Two graphs were
structurally valid, and all drafts separated mapping relevance from delivery,
but reviewer role/scope representation and a cross-role continuation failed
the production contract. The repair also received incompatible operator scope
feedback; do not attribute all failures to model ability. All three invocations
reported usage, totaling 1,498,401 tokens; the inter-call stop prevents a fourth
call. Real incremental Planner and Requests execution remain untested.
Next: align the reviewer and continuation prompt/schema/validator contract,
regress the retained failures through full five-file validation, then conduct
a newly bounded planning retest. Do not hide failures with graph rewriting,
force extra nodes, or proceed to implementation based only on DAG validity.

The implementation has already proven these layers:

1. File-backed scheduler state, mailbox dispatch, event replay, and SQLite
   state index.
2. Runtime adapters for fake workers, shell commands, and Codex CLI execution.
3. Attempt-scoped worktrees, diff audit, patch capture, integration worktree
   apply, verification, and opt-in integration commit checkpoints.
4. Scheduler and daemon loops, worker registry, one-shot mailbox subprocess
   workers, and long-running mailbox worker processes.
5. Static worker pools and two-phase dispatch/collect scheduling with retry,
   timeout, and bounded inflight execution.
6. Integration gate separation: task result acceptance, patch integration,
   integration verification, and integration commit remain distinct gates.
7. Worker health supervision with restart accounting and failed-worker state.
8. Planner-generated backlog proposals for decomposition tasks.
9. Bounded planner context packages that expose current state, available roles,
   allowed scopes, and proposal contract hints without dumping the full repo.
10. Codex planner prompt contract, no-worktree fallback execution, fallback
    dirty-check rejection, and fake Codex planner worker-pool coverage.
11. Selected semantic artifact context ingestion with digest, timestamp,
    heading, bounded excerpt, and warning metadata.
12. Proposal quality gate for self-dependencies, generated dependency cycles,
    risk-target enforcement, L0/L1 scope size limits, L2 review blocking, and
    inspectable decomposition rejection details.
13. Rolling milestone decomposition waves with generated task lineage,
    milestone decomposition state, max-wave terminal status, and default
    single-wave compatibility.
14. File-backed worker-pool resume from process registry with attached PID
    health and stop-file shutdown.
15. Durable accepted-patch integration queue with `pending`, `applied`,
    `verified`, `blocked`, and `committed` states, plus replay visibility.
16. Batch integration verification over queued patch sets in a dedicated batch
    worktree, with persisted batch results.
17. Verified batch fast-forward merge back to the source branch, with source
    cleanliness, batch commit, and `--ff-only` safety gates.
18. Worker-pool restart budgets with quarantine state after repeated process
    exits.
19. Two-phase dispatch avoidance for quarantined agents, allowing new work to
    route to another compatible idle agent.
20. Codex role runtime profiles, prompt contracts, and bounded context packages,
    so scheduler and resident worker-pool paths can inherit Codex model,
    sandbox, timeout, command, fallback worktree settings, model-facing role
    guidance, and explicit context references from the agent pool.
21. Repository-map-backed context generation with tracked-file inventory,
    Python AST symbol summaries, task-scoped `repo_context.v1` packages,
    dispatch payload paths, Codex prompt references, and conservative cache
    reuse for clean same-HEAD repositories.
22. Repo-context observability with attempt-level `repo_context_path` replay,
    SQLite state-index visibility, and a CLI `repo-contexts` drilldown view.
23. Repo-context quality improvements beginning with candidate test selection
    derived from selected source files, Python imports, test paths, and task
    objective tokens.
24. A gated live-Codex pipeline smoke that exercises one real implementation
    attempt through repo context, role context, patch capture, integration
    queue, batch verification, verified merge, and source-repo verification.
25. Read-only language-aware repository grounding with detected languages,
    project tools, test entrypoints, and candidate verification commands for
    operator inspection before taskpack authoring.

This means the experiment is no longer only a file-format prototype. It is now a
small local multi-process runtime with a deterministic scheduler, durable
communication files, scoped worker execution, proposal validation, and Codex as
the only live LLM backend on the current implementation route.

## Backend Constraint

Current implementation constraint: all live LLM worker execution must use Codex.
This is not a permanent architecture ban on other models. The user may later
introduce API-based models such as DeepSeek or Claude Opus, but those backends
are not active targets now.

Role differentiation is implemented through Codex runtime profiles and prompt
contracts: different roles can carry different Codex model, sandbox, timeout,
command, worktree policy, model-facing role guidance, and bounded role context
packages. Fake and shell adapters remain test harnesses, not production
multi-agent backends.

## Roadmap Principles

- The scheduler remains deterministic software. LLM agents propose work and
  results; they do not own leases, retries, artifact authority, or merge policy.
- Context packages are bounded. The planner receives selected state, role,
  scope, and artifact summaries instead of the full repository.
- Each writable attempt owns one isolated worktree. Long-lived role identity is
  independent from short-lived runtime processes.
- Planner output is a proposal, not authority. The scheduler validates role,
  scope, shape, dependency, and risk constraints before adding tasks to the
  backlog.
- Live model calls are opt-in smoke coverage. Local tests must remain
  deterministic with fake or shell adapters.
- A milestone should deliver one independently verifiable runtime capability.

## Near-Term Route

### M23: Codex Planner Prompt Contract

Status: implemented.

Goal: make the real Codex runtime able to produce the same structured
`task_proposal` shape that the fake planner currently returns.

Scope:

- add a planner-specific prompt path for `task_kind == "decompose_backlog"`;
- include the planner context file path and result schema in the prompt;
- require Codex to write one JSON proposal through the existing
  `--output-last-message` contract;
- keep fake Codex command coverage for deterministic tests;
- add a gated live smoke that can be enabled for one real planner call;
- preserve scheduler-side role and write-scope enforcement.

Acceptance:

- fake planner, fake Codex planner, and scheduler loop tests pass;
- invalid Codex planner output is rejected without mutating backlog authority;
- a live planner smoke is skipped unless the live gate is enabled;
- when enabled, the live smoke produces at least one accepted bounded worker
  task inside the allowed scope.

### M24: Semantic Artifact Context Ingestion

Status: implemented.

Goal: let decomposition use selected design and implementation artifacts without
placing large documents or source files directly into the model context.

Scope:

- define a small allowlist of source artifacts for planner context;
- summarize roadmap, architecture, backlog, and milestone state into compact
  context sections;
- include source path, source digest, timestamp, and excerpt budget metadata;
- keep source-code indexing out of the planner context unless a later milestone
  adds a dedicated repo map source.

Acceptance:

- planner context includes compact artifact summaries with source provenance;
- context size is bounded by explicit per-section limits;
- stale or missing artifacts produce clear context warnings instead of silent
  hallucinated state;
- tests verify that full document bodies are not embedded by default.

### M25: Proposal Quality Gate

Status: implemented.

Goal: reject bad automatic task splits before they become executable backlog
state.

Scope:

- enforce task size and risk rules for generated L0/L1/L2 work;
- reject duplicate task ids, self-dependencies, dependency cycles, and
  impossible role or scope combinations;
- require high-risk generated tasks to route through review before execution;
- record compact rejection reasons in events and scheduler state.

Acceptance:

- malformed, cyclic, duplicate, over-broad, and out-of-policy proposals are
  rejected deterministically;
- accepted proposals contain enough fields for execution without asking the
  user to manually split the task;
- rejection events are inspectable from the state index.

### M26: Rolling Milestone Decomposition

Status: implemented.

Goal: turn automatic decomposition from a one-shot generated task into a
milestone-level loop.

Scope:

- generate a bounded batch of executable tasks for the current milestone;
- mark milestone decomposition status separately from worker task status;
- prevent infinite decomposition loops;
- update backlog state after a milestone completes;
- open the next decomposition task only when evidence shows the current batch
  is done, blocked, or insufficient.

Acceptance:

- a scheduler run can decompose, execute, collect, and advance one milestone
  without manual task injection;
- generated tasks remain bounded and executable;
- completed milestone state records the proposal source, accepted task ids, and
  validation outcome;
- the scheduler does not generate repeated duplicate decomposition tasks.

## Mid-Term Route

### M27: Persistent Runtime Process Model

Status: implemented.

Goal: make resident role agents feel like durable workers rather than short
experiments launched only for a CLI run.

Scope:

- define process lifecycle state for long-running workers;
- support resume after scheduler restart;
- separate worker process health from logical agent availability;
- make mailbox consumption idempotent across restarts.

Decision gate: choose whether the first persistent supervisor is still file
based or moves worker/session state into SQLite.

### M28: Worktree Isolation And Integration Queue

Goal: make parallel writable work practical for real repositories.

Status: implemented with feature-level verified batch merge.

Scope:

- create one worktree per writable attempt;
- retain rejected worktrees for inspection;
- queue accepted patches for integration;
- verify an integrated batch before merge;
- require the whole task or feature slice to pass before merging to the main
  branch.

Decision: use feature-level verified batch merge. Task-level integration commits
remain checkpoints for audit and debugging, while final source-branch delivery
is gated by batch verification and fast-forward merge.

### M29: Health-Driven Reassignment

Goal: let the scheduler react to unhealthy workers without user intervention.

Status: implemented. Restart budgets, quarantine, new-dispatch avoidance,
explicit reassignment lineage, and bounded inflight migration are available.

Scope:

- restart failed worker processes within policy;
- quarantine repeatedly failing runtime profiles;
- reassign eligible tasks to another compatible role or backend;
- preserve the original attempt lineage.

Decision: permit one automatic inflight migration per logical task, independent
of the ordinary model retry budget. A second quarantined attempt blocks with
retained budget evidence instead of migrating again.

### M30: Runtime Observability

Goal: make long-running operation inspectable without reading raw JSONL files.

Status: implemented for the current route. CLI-only summary, resource-specific
drilldown views, current milestone visibility, and next decomposition visibility
are available.

Scope:

- add CLI views for backlog, leases, workers, events, sessions, and integration
  queue;
- expose latest failure reasons and blocked tasks;
- show current roadmap milestone and next scheduled decomposition;
- keep the underlying event log as the source of truth.

Decision: the first monitor remains CLI-only. A local dashboard is deferred
until the CLI views prove the data shape.

### M31: Codex Role Runtime Profiles

Goal: make resident role agents configurable without duplicating runtime
settings onto every agent entry.

Status: implemented for the current route. M31a added runtime profiles, M31b
added prompt contracts, M31c added bounded role context packages, and M31d
exposes effective runtime profile source in session state. M31e adds runtime
profile source counts to the observability summary. M31f allows role context
packages to reference repo map files as navigation pointers without embedding
repo content.

Scope:

- add `agent_pool.role_runtime_profiles` keyed by role name;
- keep profile precedence deterministic: `agent.runtime_profile`,
  `role_runtime_profiles[role]`, runtime defaults, then fake;
- route both core scheduler execution and resident worker-pool startup through
  the same role profile rule;
- attach role prompt contracts to dispatch payloads and render them explicitly
  in Codex prompts;
- write bounded role context files and pass `role_context_path` in dispatch
  payloads;
- record the effective runtime profile source on runtime sessions for state
  index and observability queries;
- summarize runtime profile source counts in the default runtime observability
  view;
- optionally add repo map manifest, inventory, and symbol-map references to a
  role context package as navigation pointers;
- keep Codex as the only live LLM backend on this route;
- keep CLI/default Codex command settings usable as local environment defaults.

Acceptance:

- a scheduler run can use a role-level Codex profile when the selected agent has
  no agent-level runtime profile;
- a resident worker pool starts a role agent as a Codex worker from the role
  profile;
- a dispatch payload can carry the selected agent role and role prompt contract;
- Codex prompts include a dedicated role contract section;
- a dispatch payload can point to a bounded role context file;
- Codex prompts include a dedicated role context package section;
- runtime session state can distinguish explicit adapters, factories,
  agent-level profiles, role-level profiles, defaults, and the fallback fake
  adapter, plus the two-phase external mailbox adapter path;
- the default observability summary reports runtime profile source counts;
- a role context package can point to repo map artifacts without including
  source bodies or task-specific selected files;
- agent pool schemas accept role runtime profiles, prompt contracts, and
  context packages.

Remaining follow-up work:

- add verification-summary references to role context packages once integration
  batch summaries have a stable compact index.

### M32: Repository Map Context Generation

Goal: give implementation workers a compact navigation map for the target
repository without dumping source files into planner or worker prompts.

Status: implemented for the current route. M32a added tracked-file inventory,
M32b added Python AST symbol summaries, M32c added task-scoped repo context
packages, M32d wired context paths into scheduler dispatch and Codex prompts,
and M32e added clean-cache reuse with dirty worktree invalidation.

Scope:

- build `state/repo_map/inventory.json` from `git ls-files`, with `rg --files`
  fallback when Git metadata is unavailable;
- record path, size, extension-derived language, broad category, and bounded
  content digest metadata;
- build `state/repo_map/symbols.json` for Python files using the standard
  library `ast` module;
- keep unsupported languages inventory-only;
- build bounded `repo_context.v1` packages under `repo_contexts/` using task
  objective, `read_scope`, `write_scope`, and symbol/path matches;
- attach `repo_context_path` and `repo_context_schema_version` to dispatch
  payloads when `project_root` is available;
- prompt Codex workers to read the repo context file before selecting
  implementation files;
- reuse repo maps only for clean worktrees at the same HEAD with matching scan
  options and symbol extraction version.

Acceptance:

- repo inventory, Python symbols, task context selection, dispatch wiring,
  prompt rendering, and cache invalidation are covered by deterministic unit
  tests;
- repo context files contain bounded metadata and symbol summaries, not full
  source bodies;
- dirty or unversioned worktrees rebuild the map and record an explicit warning;
- normal unit tests do not require live Codex calls.

Remaining follow-up work:

- measure whether live Codex workers actually inspect and use selected files;
- add language-aware extractors through compilers, LSPs, Tree-sitter, ctags, or
  build-system queries only after the bounded MVP proves useful.

### M33: Repo Context Observability And Effectiveness Smoke

Goal: make M32 context attachment inspectable without opening raw mailbox files
or guessing from filenames, then provide a gated smoke path for checking
whether Codex workers can actually consume attached repo context packages.

Status: M33a-M33c implemented. Dispatch events now record
`repo_context_path` when a repo context is attached, event replay restores that
field onto attempt state, the SQLite state index exposes it on attempts,
runtime observability has a `repo-contexts` drilldown view, and a gated
repo-context Codex smoke can verify that a worker reads the attached context
package. The `repo-contexts` view also reports selected-file hit metrics from
diff audit. The gated repo-context smoke has completed successfully against the
local Codex CLI in a controlled run. M33d keeps role context and repo context as
separate prompt sections and artifact files.

Scope:

- include `repo_context_path` and `repo_context_schema_version` on
  `message_dispatched` events when present in the dispatch payload;
- restore repo context fields into attempt state during event replay;
- include `repo_context_path` in the SQLite `attempts` state-index table;
- add `build_runtime_observability(..., view="repo-contexts")`;
- add CLI support for `--observability-view repo-contexts`;
- summarize selected files, selection reasons, omitted count, warnings, and
  repo-map manifest path without embedding source bodies.
- add `agentteam_runtime.live_codex_repo_context_smoke`, gated by
  `AGENTTEAM_RUN_LIVE_CODEX=1`;
- keep fake-Codex coverage deterministic by using a fake command that reads
  `repo_context_path` and reports the selected file.
- compare `diff_audit.actual_changed_files` with repo-context selected files to
  report changed-selected hits, changed-unselected files, and hit rate.
- document the boundary decision that role context packages should not
  automatically inline or absorb repo context packages on the current route.

Acceptance:

- a completed run with `project_root` exposes the attached repo context path in
  replayed attempt state and in the SQLite state index;
- the `repo-contexts` view links repo context files back to attempt ids;
- the CLI can print the same view as JSON;
- deterministic tests cover direct API, CLI behavior, env-gated smoke skipping,
  fake-Codex repo context consumption, and diff-audit hit metrics.

### M34: Repo Context Selection Quality

Goal: improve repository context usefulness while preserving bounded context
packages and deterministic scheduler authority.

Status: M34a-M34c implemented. Repo context packages now include
`candidate_tests` for selected source files. Source ranking also gives stronger
weight to objective matches against Python symbols than to path-only objective
matches. The `repo-contexts` observability view exposes candidate test
summaries without requiring operators to open the raw context JSON.

Scope:

- keep source-file selection and test-candidate selection as separate context
  fields;
- infer Python module names from selected source paths;
- rank test files higher when they import a selected module;
- add path-name and objective-token matches as weaker signals;
- rank selected source files with weighted objective signals: symbol/import
  matches outrank path-only matches;
- report candidate test count and candidate test summaries in repo context
  observability;
- keep unsupported languages on the existing inventory-only fallback path.

Acceptance:

- a task selecting `pkg/module.py` can report `tests/test_module.py` as a
  candidate test when the test imports `pkg.module`;
- candidate tests do not consume the `selected_files` budget;
- a source file defining an objective-matched symbol outranks a path-only file
  with the same objective term;
- the `repo-contexts` view reports candidate tests with path, language, and
  selection reasons;
- no compiler, LSP, or live model call is required.

Remaining follow-up work:

- add language-specific extractors behind conservative fallbacks.

### M35: Language-Aware Symbol Extractors

Goal: broaden repository context usefulness beyond Python while keeping the
repo map deterministic and dependency-light.

Status: M35a-M35b implemented. The repo map now extracts lightweight JavaScript
and TypeScript symbol summaries with conservative regex scanning. Python
continues to use the standard-library AST extractor. Candidate test selection
can use JS/TS relative imports to detect tests that import selected source
files.

Scope:

- keep the shared `repo_symbols.v1` shape: imports, top-level functions,
  classes, and methods;
- extract ES module imports, exported or top-level function declarations, class
  declarations, and simple class methods for JavaScript and TypeScript files;
- resolve JS/TS relative import paths from test files to selected source file
  module paths for candidate test ranking;
- update the symbol extraction version so clean-cache reuse does not mix old
  Python-only summaries with multi-language summaries;
- keep unsupported languages on inventory-only fallback until they have a
  dedicated extractor.

Acceptance:

- a tracked `.ts` source file appears in `symbols.json`;
- extracted summaries include imports, exported function declarations, class
  declarations, and methods with line numbers;
- a TypeScript test importing `../src/service` can be ranked as a candidate
  test for selected source file `src/service.ts`;
- symbol summaries do not embed source bodies;
- no Node, LSP, Tree-sitter, compiler, or live model call is required.

Remaining follow-up work:

- add CommonJS and re-export import signals if repository evidence shows they
  are needed.

### M36: End-To-End Implementation Pilot

Goal: move from isolated runtime capabilities to a small but complete
implementation workflow that can prove whether the current Codex-only route is
usable on real code changes.

Status: M36a and M36b implemented. Both have completed once against the local
Codex CLI.

Scope:

- M36a adds `agentteam_runtime.live_codex_pipeline_smoke`, gated by
  `AGENTTEAM_RUN_LIVE_CODEX=1`;
- create a temporary Python repository with a failing stdlib `unittest` suite;
- dispatch one implementation task with role context and repo context paths;
- require the Codex worker to edit exactly one source file and report that file
  in `changed_files`;
- accept the result only after diff audit and write-scope validation;
- queue the accepted patch, apply it in a batch worktree, run verification,
  fast-forward merge the verified batch back to the source repository, and run
  source-repo verification again;
- support exact-file `write_scope` entries as well as directory write scopes;
- M36b adds `agentteam_runtime.live_codex_multifile_pipeline_smoke`, also gated
  by `AGENTTEAM_RUN_LIVE_CODEX=1`;
- create a small multi-file fixture where the worker must implement
  `src/toc.py` and update `docs/guide.md` while tests live under `tests/`;
- verify multi-file exact write scopes, repo context selection, role context
  consumption, patch capture, batch verification, and source merge on the same
  pipeline as M36a;
- keep deterministic fake-Codex coverage in normal tests while leaving real
  Codex calls opt-in.

Acceptance:

- the smoke skips without the live gate and creates no output directory;
- with a fake Codex command, the pipeline reports accepted validation, pending
  integration queue status, verified batch status, passed verification, merged
  batch status, exact changed files, repo context path, role context path, and
  passing source-repo tests;
- exact-file write scopes such as `src/text_utils.py` are accepted when the
  changed file matches exactly;
- a multi-file task can report and merge exactly `docs/guide.md` and
  `src/toc.py`, with unit tests confirming that generated documentation content
  matches source behavior;
- normal unit tests still require no live model call.

Remaining follow-up work:

- select the first non-fixture pilot repository or add one more workflow
  capability if the fixture-level live results expose a blocker.

### M37: Operator Control Plane And Versioned Update

Status: implemented in the native-runtime branch, including the follow-up
notification and release lifecycle telemetry listed below. Immutable
prelaunch selection of a run's recorded release remains incomplete and is
tracked by Phase 1 preflight PRE-04.

Goal: make long-running operation understandable and controllable while allowing
the AgentTeam framework itself to be updated without breaking active runs.

Scope:

- make `agentteam status` and `agentteam taskpack list` distinguish true live
  runs from stale `running` state;
- add `agentteam watch` for compact terminal progress and important runtime
  events;
- add scoped `agentteam stop` and stale cleanup without killing unrelated Codex
  sessions;
- expand Feishu notification policy from manual gates to sparse run-level
  operator events;
- add `agentteam update` as a side-by-side release installer for future runs,
  not an in-place overwrite of code used by active runs;
- record the runtime release id after new run state exists and warn when a run
  was started from an unmanaged development worktree; PRE-04 replaces this
  post-run observation with an immutable prelaunch binding.

Acceptance:

- liveness-aware status reports `running-alive` versus `running-stale`;
- watch can show progress without mutating the run;
- stop can stop a scoped fake worker run and clean stale state safely;
- Feishu receives only sparse run-level notifications by default;
- update installs immutable releases, switches the active release for future
  commands, and leaves existing run release metadata unchanged. This does not
  yet prove that `continue` imported the recorded release; PRE-04 adds that
  launcher guarantee.
- taskpack delete supports dry-run cleanup and requires explicit run deletion.

Completed follow-up:

- emit dedicated `integration_blocked` and `run_stale_detected` events for the
  sparse notification policy;
- add more lifecycle telemetry for release activate/rollback.

### M38: Git-Backed Runtime Release Store

Status: implemented in the native-runtime branch.

Goal: make AgentTeam runtime updates reproducible and storage-efficient for
local long-term use by installing framework releases from explicit local or
remote git refs into a global immutable release store.

Decision: do not introduce binary packaging or cross-platform release artifacts
yet. Use git as the version authority. A release is identified by source repo,
source ref, resolved commit SHA, and a generated release id. The release code is
stored once under a global cache, while each project stores only active release
pointers, release events, and run-level release metadata. A durable pin that is
selected before runtime import is still pending PRE-04.

Scope:

- add `agentteam update --from-git <repo> --ref <ref>` for both local git repos
  and remote git URLs;
- resolve every requested ref to an exact commit before installation;
- install the resolved source tree into
  `~/.local/share/agentteam/runtime-releases/<source-key>/<release-id>/`;
- keep project-local release state as pointers under
  `<work_root>/releases/`, not full framework copies;
- write project-local ref metadata so `update --status`, `rollback`, and run
  pinning continue to work per project;
- protect globally cached releases that are active or pinned by any known
  project before global cleanup deletes them;
- preserve the intended side-by-side update rule: after PRE-04, existing runs
  keep using the release they started with and new runs use the active release.

Acceptance:

- installing from a local repo ref records `source_repo`, `source_ref`,
  `source_commit`, `source_key`, `release_id`, and global `release_root`;
- installing from a remote git URL resolves the ref, downloads the matching
  source into the global release store, and activates the project pointer;
- re-installing the same source commit reuses the existing global release store
  entry instead of copying code into every project;
- `agentteam update --status` clearly shows active, latest installed, known
  project references, and whether the active release is latest;
- `agentteam update --rollback <release-id>` activates a project-local pointer
  to an already installed global release;
- cleanup can report and avoid deleting releases referenced by active project
  pointers or nonterminal run pins;
- normal unit tests use local temporary git repositories and require no network.

Short-term slices:

- M38a implemented: global release store layout, local `--from-git --ref`
  install, manifest format, project pointer refs, and status/rollback
  compatibility.
- M38b implemented: remote git URL resolution and download with deterministic
  temporary checkouts, plus reuse of an already installed source commit.
- M38c implemented: global release reference discovery and cleanup protection
  across known work roots, with dry-run explanations and explicit-force orphan
  deletion through `agentteam gc --global-releases`.

### M39: Runtime SOP Evidence Contract

Status: implemented.

Goal: adapt the single-agent implementation SOP into a native runtime contract
that the scheduler can enforce before introducing a database projection layer.

Decision: do not copy the outer `design/` SOP file layout into the runtime.
The runtime should preserve the same risk/evidence intent through its own
objects: taskpacks, backlog items, dispatch events, worker results, reports,
integration gates, and semantic escalation events.

Scope:

- define the runtime-owned evidence levels for `L0`, `L1`, `L2`, and `L3`;
- make `L3` an escalation-only path owned by a dedicated
  `semantic_architecture_agent`, not an ordinary implementation-worker task;
- let the semantic architecture agent maintain semantic design proposals and
  authority-update drafts, while the scheduler pauses for the user only when
  that agent cannot resolve the architecture question;
- require missing `L2` evidence to block integration, not merely worker result
  capture;
- add result/report fields such as `evidence_level`, `evidence_status`,
  `trace_carrier`, and `missing_evidence`;
- expose evidence status through `status`, `report`, and important lifecycle
  events without requiring long per-task trace files;
- keep `events.jsonl` and compact worker results sufficient for normal `L0`
  and `L1` work.

Acceptance:

- implemented: the roadmap and runtime design docs explicitly distinguish worker task risk,
  milestone risk, and semantic architecture risk;
- implemented: task proposal validation can represent or reject `L3` without dispatching it
  to ordinary writable workers;
- implemented: a generated `L3` proposal is routed to semantic escalation state, produces an
  inspectable event, and waits for semantic architecture handling;
- implemented: `L2` results with missing required evidence are visible but cannot enter
  verified integration;
- implemented: `status` and `report` can summarize evidence completeness for completed,
  blocked, and escalated work;
- implemented: normal unit tests use fake/shell workers and require no live model calls.

Short-term slices:

- M39a implemented: runtime SOP contract document and risk/evidence data model.
- M39b implemented: proposal validation and scheduler routing for `L3` semantic
  escalation.
- M39c implemented: `L2` evidence gate, result/report evidence summaries, and regression
  tests.

### M40: Artifact Projection Database

Status: M40a, M40b, and M40c implemented.

Goal: add a local SQLite projection layer that makes long-running project state
fast to query, summarize, clean up, and diagnose while keeping file-backed
artifacts as the audit authority.

Decision: use a hybrid store. `events.jsonl`, frozen taskpacks, patch files,
reports, and integration baseline metadata remain authoritative artifacts.
`agentteam.db` is a rebuildable projection and index. DB corruption must not
invalidate an existing run, and DB writes must not be required for a worker
attempt to finish.

Scope:

- create `<work_root>/agentteam.db` as a project-local projection database;
- define schema-versioned tables for runs, taskpacks, tasks, attempts, events,
  artifact metadata, integrations, reports, token usage, manual gates,
  permission requests, releases, and evidence summaries;
- keep rebuild writes atomic with a temporary database and short transactions;
- index existing authoritative artifacts by physical path, logical type,
  content hash, run id, task id, attempt id, size, and retention policy;
- add `agentteam db check` and `agentteam db rebuild` so the projection can be
  validated and regenerated from `frozen/`, `runs/`, reports, state files, and
  event logs;
- make `status`, `logs`, `taskpack list`, `report`, `update --status`, and
  `gc` eligible to read from the DB first, with file replay fallback;
- expose aggregate statistics for token usage, attempts, failures, runtime
  duration, evidence completeness, and integration outcomes through a small
  `stats` command or view;
- improve `gc` so it can distinguish authoritative artifacts, rebuildable
  caches, old releases, orphaned runs, and protected active or nonterminal
  state.

Acceptance:

- deleting `agentteam.db` and running rebuild recreates the same run/task/event
  summaries from authoritative files;
- `status` and `logs` return correct results when the DB is present and when it
  is absent;
- DB writes are best-effort projections and never replace append-only event
  writes;
- artifact metadata records content hashes and sizes for reports, patches,
  taskpacks, state snapshots, role contexts, repo contexts, and evidence
  summaries;
- `gc --dry-run` can explain what would be deleted and why using indexed
  artifact metadata;
- normal unit tests use temporary SQLite files and require no live model calls.

Short-term slices:

- M40a implemented: schema, event/taskpack/run/evidence projection,
  `db check`, and `db rebuild`.
- M40b: read-through query path for `status`, `logs`, `taskpack list`, and
  report metadata with file replay fallback.
- M40c implemented: artifact metadata hashes, token/stat aggregation, and
  DB-backed `gc --dry-run` explanations for authoritative and rebuildable
  artifacts. M40c does not delete run artifacts; it only indexes and explains
  them.

### M41: Project Stats Command

Status: implemented.

Goal: expose the M40 projection as a compact read-only operator summary.

Implemented:

- added `agentteam stats` with JSON and compact text output;
- reads a fresh `<work_root>/agentteam.db` when available;
- falls back to direct `frozen/` and `runs/` file scanning when the DB is
  missing, stale, or unreadable;
- reports run, taskpack, event, task, evidence, artifact, artifact byte,
  retention policy, artifact type, and token usage summaries;
- keeps the command diagnostic only: no automatic rebuild, cleanup, or runtime
  mutation.

### M42: Artifact Retention Planning

Status: implemented.

Goal: show a bounded, explicit retention plan for rebuildable artifacts without
deleting run artifacts.

Implemented:

- added `agentteam gc --artifacts` and `--artifact-limit`;
- added a projection reader that lists rebuildable role/repo context artifacts
  from a fresh `agentteam.db`;
- returns `deletion_enabled: false` for artifact retention plans, including
  when `--force` is present;
- explains authoritative, protected, and rebuildable retention policies;
- reports an unavailable plan when the projection DB is missing or stale,
  rather than falling back to unsafe path guesses.

### M43: Projection Guidance

Status: implemented.

Goal: make stale or missing projection states directly actionable.

Implemented:

- `agentteam stats` file-scan fallback now includes
  `projection_warning: projection_db_unavailable` and
  `next_action: run agentteam db rebuild`;
- human `agentteam stats` text prints `next_action` when present;
- `agentteam gc --artifacts` unavailable plans include the same warning and
  next action;
- no automatic rebuild was added, preserving read-only command behavior.

### M45: Deterministic Chinese Operator Brief

Status: implemented in the native-runtime branch.

Goal: add a deterministic Chinese-language operator brief to completion reports
and Feishu `run_completed` notifications so Chinese-speaking operators can
quickly scan what changed, what was verified, the merge recommendation, and the
next action without treating localized prose as runtime authority.

Decision: the M45 brief is additive and rule-based. It reads existing structured
completion/report fields, emits bounded Chinese text with stable labels and
ordering, and preserves the existing JSON result, English report content,
evidence fields, and integration gates as the authoritative record. It must not
call an LLM, translate raw transcripts or patches, infer unstated results, or
approve a merge.

Scope:

- add a report-facing Chinese brief derived from existing operator completion
  fields;
- render the same bounded brief in Feishu `run_completed` notifications;
- keep Feishu outbound-only and notification failures non-blocking;
- document the exact contract in
  `implementation_artifacts/designs/2026-06-12-m45-chinese-operator-brief.md`.

Acceptance:

- completion reports preserve existing structured fields and include the
  Chinese brief as an additional operator-facing view;
- Feishu `run_completed` messages include the same brief while preserving
  existing redaction, size, and sparse-notification constraints;
- deterministic tests prove identical input produces identical output without
  live model calls or network calls;
- the brief never changes task status, evidence status, integration policy,
  merge behavior, resume behavior, or artifact retention behavior.

### M46: Native Runtime Verification Command Inference

Status: implemented in the native-runtime branch.

Goal: ensure AgentTeam self-runs and native-runtime target projects execute a
real verification command instead of silently accepting an empty unittest
discovery result.

Implemented:

- project-aware profile initialization now infers the native runtime verification
  command as explicit module tests instead of generic discovery;
- legacy profile loading upgrades stale native-runtime verification commands;
- integration verification injects the native runtime `PYTHONPATH` when running
  against an integration worktree;
- full verification now reports `Ran 368 tests ... OK` for the native runtime
  validation path rather than `Ran 0 tests`.

### M47: Self-Run Validation And Operator Report Tightening

Status: implemented in the native-runtime branch.

Goal: validate M45/M46 with a real AgentTeam run against the AgentTeam runtime
itself, then only accept a minimal safe fix if the run finds a concrete gap.

Implemented:

- ran AgentTeam against a temporary clone of the native runtime with a bounded
  audit taskpack;
- confirmed taskpack authoring, worker result collection, evidence summary,
  integration verification, Chinese operator brief, and Feishu `run_completed`
  notification events are coherent;
- accepted one minimal worker-report fix: `FakeRuntimeAdapter` now emits
  Chinese `operator_summary` prose for human-facing fields;
- added a focused regression test for the fake runtime operator summary
  contract;
- verified the integrated result with the native runtime two-module suite:
  `Ran 368 tests ... OK`.

### M48: Operator Summary Language Quality Gate

Status: implemented in the native-runtime branch.

Goal: reduce low-quality completion reports by rejecting completed worker
results that satisfy required deliverables but return English-only
operator-facing prose.

Implemented:

- extended semantic validation to return
  `operator_summary_language_issues` for tasks with `required_deliverables`;
- rejected accepted-scope completed results with failure category
  `operator_summary_language` when human-facing `operator_summary` text lacks
  zh-CN content;
- kept the gate narrow and heuristic: file paths, commands, adapter names, and
  metric symbols may remain literal, and tasks without deliverable tracking are
  not affected;
- updated fake runtime and fake Codex worker fixtures to emit Chinese
  operator-facing prose;
- added regression coverage for English-only rejection and Chinese-summary
  acceptance.

### M49: AgentTeam-Target Goal-Directed Implementation Policy

Status: implemented in the native-runtime branch.

Goal: let AgentTeam handle functional or semantic implementation requirements
when the target repository is the AgentTeam runtime itself, while keeping final
source-branch merge, commit, push, and release activation under operator
control.

Decision: do not add a dedicated `agentteam self-improve` command in this
milestone. AgentTeam-as-target work is ordinary goal-directed implementation
with stronger taskpack, reporting, and review constraints. The operator uses
existing commands such as `agentteam start`, `agentteam next`,
`agentteam report`, and `agentteam integrate`.

Scope:

- add taskpack author guidance for AgentTeam-as-target functional and semantic
  requirements;
- distinguish concrete code requests, goal-directed implementation requests,
  and open-ended audit/planning requests;
- require the taskpack author to preserve the original operator requirement
  while translating it into repo-directed read scopes, write scopes,
  deliverables, and verification;
- make no-merge/no-push and operator-review requirements explicit in generated
  AgentTeam-as-target taskpacks;
- keep workers able to produce patches, evidence summaries, and verification
  results;
- keep source-branch integration, commit, push, and release activation outside
  worker authority;
- make completion reports and notifications clearly state that review is
  required before source integration;
- document the policy in
  `implementation_artifacts/designs/2026-06-14-m49-agentteam-target-goal-directed-implementation-policy.md`.

Implemented:

- author prompts detect AgentTeam target repositories and instruct taskpack
  authors to translate functional or semantic requirements into bounded
  repo-directed tasks;
- open-ended improvement requests are explicitly routed to audit/planning or
  clarification rather than broad source edits;
- canonicalization adds no-merge/no-push/no-release-activation restrictions and
  an `agentteam_target_review_gate` deliverable for AgentTeam-as-target
  taskpacks;
- scheduler operator reports preserve an
  `agentteam_target_review_required` signal when the worker delivers that gate;
- final reports and concise terminal summaries render the operator review
  requirement;
- command reference documentation states that AgentTeam-as-target work uses
  ordinary `start` and `next` commands, not a special `self-improve` command.

### M50-M54: Runtime Usability Loop

Status: implemented in the native-runtime branch.

Goal: close the next operator usability loop after M49 without changing the
native control-plane authority model.

Implemented:

- retention dry-runs now validate rebuildable artifact candidates against the
  fresh projection DB rows using existence, size, and sha256 checks;
- artifact deletion remains disabled, and stale or missing projection states
  still require `agentteam db rebuild` before retention planning is trusted;
- completion summaries now include a deterministic Chinese `operator_digest`
  built only from structured task report fields;
- task reports preserve structured `measured_result` values so reported metric
  deltas can appear in summaries without inference from logs;
- optimization taskpack validation now rejects generic code-facing optimization
  tasks that do not express baseline/profile/candidate/metric decomposition
  intent;
- the taskpack author prompt now explicitly asks optimization task authors to
  include baseline/current behavior, profiling, candidate matrix, metrics,
  measurements, or hotspots in task objective/alignment;
- completion summaries now include `follow_up_recommendation` with suggested
  `integrate`, `next`, or blocker-review commands derived from structured
  report state;
- `agentteam status` and `agentteam explain-status` expose waiting permission
  request details and ready-to-run approve/deny commands;
- Feishu permission request messages now include both approve and deny commands
  using the normal `agentteam permissions ...` CLI form.

### M55: Bounded Long-Running Pursue Loop

Status: implemented in the native-runtime branch.

Goal: let an operator give a long-running goal and have AgentTeam execute
bounded taskpack rounds without creating a new scheduler or bypassing review
authority.

Implemented:

- added `agentteam pursue` as a thin loop over existing taskpack authoring,
  runtime execution, reports, and follow-up context;
- each round remains a normal frozen taskpack and run under the project work
  root, with ordinary report and artifact generation;
- `--max-rounds` sets a hard round budget so pursue cannot run indefinitely;
- the default stop policy halts at manual gates, permission requests, blocked
  reports, failed statuses, and integration/source review gates;
- `--allow-review-gate-follow-up` allows another follow-up taskpack to be
  authored from the previous report while still leaving merge/release authority
  with the operator;
- JSON output records `pursue_status`, `rounds_completed`, `stop_reason`, and
  per-round taskpack/report/run paths;
- text output stays compact for terminal use.

### M56-M59: Pursue Control Loop Hardening

Status: implemented in the native-runtime branch.

Goal: keep bounded pursue follow-ups goal-directed and review-gated while
making the next implementation task measurable from prior evidence.

Implemented:

- pursue recap artifacts now preserve the loop id, round budget, stop reason,
  latest taskpack/report paths, and compact operator next action for status and
  report surfaces;
- review-gate follow-up handling keeps merge, push, and release activation with
  the operator while still allowing explicitly requested next taskpack rounds;
- long-goal memory captures bounded round history, latest run ids, current
  hypothesis, next step, blockers, and a compact prompt context for later
  follow-up authoring;
- taskpack validation rejects generic long-running implementation follow-up
  tasks that do not tie a measurable next-step objective to previous report,
  verification, blocker, or goal-memory evidence;
- taskpack author prompts now require preserving the operator goal, decomposing
  broad or long-running goals into measurable next-step tasks, and avoiding
  safe-but-trivial documentation-only work unless documentation was requested.

### M60: Projection Read-Through Reliability

Status: implemented in the native-runtime branch.

Goal: make projection-backed operator commands prefer a fresh
`<work_root>/agentteam.db` while falling back clearly and safely to
authoritative files whenever the DB is missing, stale, corrupt, or unreadable.

Implemented:

- `agentteam.db` remains a rebuildable projection. Frozen taskpacks, run
  directories, `events.jsonl`, reports, patches, and state snapshots remain the
  source of truth;
- projection checks expose normalized read-through metadata:
  `projection_source`, `projection_status`, `projection_db_path`, optional
  `projection_warning`, `next_action: run agentteam db rebuild`, and an
  operator rebuild hint where the JSON surface carries it;
- fresh projection reads report `projection_source` set to `db` and
  `projection_status` set to `fresh`;
- stale, missing, corrupt, or unreadable DB states report `projection_source`
  set to `files` and `projection_warning` set to
  `projection_db_unavailable`, then use file replay or file scans instead of
  returning stale DB rows;
- `status`, `logs`, `report`, `taskpack list`, `stats`, and artifact retention
  planning surfaces use consistent projection source/warning/rebuild guidance
  while preserving live liveness and scheduler reads from files;
- no automatic DB rebuild was added to read-only commands, so operators can run
  commands normally and rebuild only when warned.

Validation:

- tests cover fresh, missing, stale, and corrupt projection states;
- tests compare fresh-DB command output with file-fallback command output for
  equivalent run/taskpack/event content;
- tests assert compact text and JSON warning fields for fallback paths;
- normal verification runs through `test_taskpack` and `test_m0_runtime` with
  `PYTHONPATH=experiments/native_agentteam_runtime/m0_runtime`.

Explicit M60 non-goals:

- no artifact deletion;
- no DB-primary authority model;
- no requirement that operators maintain `agentteam.db` manually for
  correctness;
- no merge, push, or release activation as part of AgentTeam-as-target worker
  implementation.

Remaining route: keep the hybrid file-authoritative model until evidence shows
file replay is a real bottleneck. A future DB-primary design should require
separate operator approval, stronger migration/rebuild evidence, and proof that
the projection layer can preserve auditability better than the current
file-backed authority.

### M61: Multi-Task Operator Report Aggregation

Status: implemented in the native-runtime branch.

Goal: make completed runs report meaningful Chinese operator summaries when a
taskpack contains multiple accepted tasks, without requiring the operator to
read long logs or infer results from per-task details.

Implemented:

- completion summaries now aggregate unique task-level changes, changed files,
  verification evidence, measured results, merge guidance, and next steps into
  bounded Chinese `operator_digest` lines;
- `agentteam report` and concise report lines render aggregate values instead
  of only the first structured task item;
- `agentteam start`, `continue`, `next`, and `pursue` completion text use the
  same bounded aggregate fields in the compact `work_report` and
  `recommendation` lines;
- Feishu `run_completed` messages reuse the aggregate digest, so completion
  notifications summarize all structured task reports while preserving detailed
  task identifiers below the summary;
- existing structured report lists and per-task report sections remain
  authoritative and are not collapsed or deleted.

Validation:

- focused red/green tests cover completion summary aggregation, concise report
  aggregation, CLI completion text aggregation, and Feishu multi-task messages;
- normal verification runs through `test_taskpack` and `test_m0_runtime` with
  `PYTHONPATH=experiments/native_agentteam_runtime/m0_runtime`.

Next route: improve follow-up queue ergonomics so broad goals can continue as
bounded, review-gated taskpack rounds using the improved reports as durable
round context.

### M62: Follow-Up Queue Inspection

Status: implemented in the native-runtime branch.

Goal: let operators inspect the next bounded task after a completed run without
starting another worker or bypassing review gates.

Implemented:

- added a bounded follow-up queue helper that merges structured report
  `next_steps`, `follow_up_recommendation`, and long-goal
  `goal_memory.follow_up_queue`;
- added `agentteam queue show` for read-only queue inspection with text and JSON
  output;
- added `agentteam queue next` for read-only next-goal and suggested
  `agentteam next --from-taskpack ... --goal ...` command output;
- queue commands resolve by `--taskpack`, `--run-dir`, or the latest run, and
  reuse existing final reports and goal-memory artifacts;
- queue commands do not draft taskpacks, start workers, integrate code, push, or
  mutate run artifacts.

Validation:

- focused red/green tests cover queue helper merging, `queue show --json`, and
  `queue next` text output;
- normal verification runs through `test_taskpack` and `test_m0_runtime` with
  `PYTHONPATH=experiments/native_agentteam_runtime/m0_runtime`.

Next route: continue with guarded artifact retention cleanup and semantic
feedback proposal artifacts. Both should remain review-gated and must not make
the projection DB authoritative.

### M63: Guarded Artifact Cleanup

Status: implemented in the native-runtime branch.

Goal: let operators reclaim space from rebuildable derived artifacts without
weakening the audit trail.

Implemented:

- added `agentteam gc --artifacts --delete-artifacts --force` as the only path
  that deletes run artifacts;
- deletion requires a fresh projection DB and a ready artifact retention plan;
- deletion is blocked if any rebuildable candidate validation fails;
- deletion is limited to listed candidates whose retention policy is
  `rebuildable` and whose size/hash validation status is `passed`;
- authoritative artifacts remain protected: event logs, reports, state
  snapshots, patches, frozen taskpacks, and integration evidence are not
  deletion candidates;
- deletion results report deleted paths/count/bytes and set the next action to
  `run agentteam db rebuild`.

Validation:

- focused red/green tests cover successful deletion of validated rebuildable
  repo/role context files while preserving authoritative artifacts;
- focused red/green tests cover validation-failure blocking when a candidate
  changes after projection rebuild;
- normal verification runs through `test_taskpack` and `test_m0_runtime` with
  `PYTHONPATH=experiments/native_agentteam_runtime/m0_runtime`.

Next route: add semantic feedback proposal artifacts so implementation evidence
can request architecture/document updates without giving ordinary workers direct
authority over semantic design documents.

### M64: Semantic Feedback Proposals

Status: implemented in the native-runtime branch.

Goal: let implementation evidence request semantic architecture or design
updates through bounded review artifacts, while preserving authority boundaries.

Implemented:

- added semantic feedback proposal artifacts under
  `<work_root>/semantic_feedback/`;
- added `agentteam feedback propose` to create a `pending_review` proposal from
  a source run/report, target authority artifacts, summary, and rationale;
- added `agentteam feedback list` to inspect proposal artifacts;
- proposal payloads include source taskpack/report paths, target artifacts,
  summary, rationale, created metadata, and an explicit authority boundary;
- feedback commands do not modify design authority documents, roadmap files,
  source code, taskpacks, reports, or run evidence.

Validation:

- focused red/green tests cover helper proposal writing, CLI proposal creation,
  and proposal listing;
- normal verification runs through `test_taskpack` and `test_m0_runtime` with
  `PYTHONPATH=experiments/native_agentteam_runtime/m0_runtime`.

Next route: implement language-aware repository grounding, then continue with
bounded long-running queue consumption and semantic feedback review flow. Model
adapters beyond Codex are intentionally postponed until explicit
credential/configuration work.

### M65: Language-Aware Repository Grounding

Status: implemented in the native-runtime branch.

Goal: let operators and future taskpack authors inspect the target repository's
language and verification shape without dumping the full repository into model
context.

Implemented:

- added `repo_grounding.v1` summaries with tracked-file counts, language
  counts, sample paths, project tool detections, test entrypoint hints, and
  candidate verification commands;
- added static detection for common Python, Node, Make, CMake, Rust/Cargo,
  Go modules, Java/Maven/Gradle, and Meson project markers;
- added `agentteam grounding` with compact text output and `--json` structured
  output;
- grounding is read-only: it does not execute candidate commands, install
  dependencies, draft taskpacks, start workers, or mutate the target
  repository;
- profile loading is best-effort, so the command can still report repository
  shape when `.agentteam/profile.json` is unavailable.

Validation:

- focused red/green tests cover mixed-language helper detection and CLI JSON
  output;
- normal verification runs through `test_taskpack` and `test_m0_runtime` with
  `PYTHONPATH=experiments/native_agentteam_runtime/m0_runtime`.

Next route: continue validating bounded long-running queue consumption on real
target repositories. M68 multi-model adapters remain out of the current
implementation route per the latest operator decision.

### M66: Pursue Follow-Up Queue Consumption

Status: implemented in the native-runtime branch.

Goal: make `agentteam pursue` advance long-running goals from the same bounded
follow-up queue that operators can inspect with `agentteam queue`.

Implemented:

- after each successful non-stopping pursue round, the loop builds a
  `follow_up_queue.v1` summary from the latest report and current goal memory;
- the selected queue item is recorded compactly in the pursue round and recap,
  including queue status, source taskpack id, next goal, next command, item
  count, and selected item provenance;
- the selected `next_goal` becomes the raw goal for the next follow-up
  taskpack, while the existing follow-up prompt still includes previous report
  context and bounded long-goal memory;
- review gates, blocked runs, manual gates, permission requests, and failed
  runs still stop the loop unless the operator explicitly allows review-gate
  follow-up;
- when `pursue` stops because `--max-rounds` is reached, the operator next
  action points to `agentteam queue next --taskpack <latest>` so continuation
  remains inspectable before another run starts.

Validation:

- focused red/green tests cover queue-summary selection from reports plus goal
  memory, two-round fake-runtime pursue queue recording, and follow-up prompt
  propagation;
- existing pursue review-gate, max-round, compact text, and queue command tests
  continue to pass;
- normal verification runs through `test_taskpack` and `test_m0_runtime` with
  `PYTHONPATH=experiments/native_agentteam_runtime/m0_runtime`.

Remaining route: run more live target-repository loops to evaluate whether the
queue selection is specific enough for optimization work. If reports still
produce generic next steps, harden taskpack authoring and report quality before
adding broader orchestration features.

Post-M66 route note: `implementation_artifacts/plans/2026-06-15-m67-agentteam-dogfood.md`
maps the roadmap and command-reference evidence into pursue-ready follow-up
tasks for taskpack authors. Prioritize `next_goal` specificity, Chinese
next-step rationale, queue provenance/readiness, and roadmap-derived taskpack
author guidance before broader live calibration. Keep M68 multi-model adapters,
DB-primary storage, and direct semantic authority edits out of this route.

M67 follow-up status: `next_goal` specificity, Chinese next-step rationale,
`agentteam queue next` selected-item provenance/readiness, and taskpack-author
route-template guidance for roadmap-derived follow-ups are implemented with
focused runtime tests. A bounded live authoring calibration is recorded in
`implementation_artifacts/reports/2026-06-15-m67-dogfood-calibration.md`: the
prompt contained the route-template guidance, but Codex authoring timed out
before writing taskpack files. The next route is to harden taskpack authoring
with a direct artifact-production mode and better timeout diagnostics before
broader dogfood loops.

Post-calibration hardening status: taskpack author prompts now include a direct
artifact-production protocol that tells Codex to write the five required files
before optional exploration and avoid external planning workflows. Author
timeouts now record required-file counts, missing files, largest output stream,
and a compact next action in `author_result.json` and `author_state.json`.
A bounded re-run with direct mode completed and validated the generated
taskpack, but still took 283 seconds of a 300-second budget. The next
reliability route is author-latency reduction and more mechanical five-file
generation before broader live loops.

Post-template hardening status: Codex taskpack authoring now creates a
`required_file_templates.json` scaffold in the author context and references it
from the prompt. The scaffold makes the five-file output shape explicit without
placing placeholder files in the taskpack directory. If Codex times out after
writing all five required files, the author path now attempts a safe salvage:
canonicalize files, apply the verification profile, and accept the draft only
when validation passes. A live smoke on 2026-06-16 generated and validated a
bounded AgentTeam diagnostics taskpack in 287 seconds with normal Codex exit;
latency remains high, but complete valid output is no longer discarded solely
because the child process misses the timeout boundary.

Post-output-spooling hardening status: Codex author stdout/stderr are now
written to `author_stdout.log` and `author_stderr.log` under the author context
directory. `author_result.json` and `author_state.json` keep the output paths,
byte counts, and bounded excerpts instead of embedding full raw streams, so
operator-facing diagnostics remain compact while raw evidence stays available.
Non-timeout author failures now use the same compact required-file diagnostic
and result/state path reporting as timeout failures.

Deterministic skeleton experiment status: a unit-level helper can generate a
valid conservative taskpack skeleton for low-semantic implementation goals while
marking `semantic_authoring_required`, preserving supplied context references,
and avoiding inferred write scopes. It explicitly rejects optimization and
long-running follow-up goals because those require semantic authoring before a
safe executable task can be generated.

Semantic materialization status: deterministic skeletons remain valid
authoring artifacts and can be frozen for storage, but runtime launch now
rejects any taskpack or backlog item that still carries
`semantic_authoring_required`. A new `agentteam taskpack materialize` path
converts a skeleton plus explicit semantic completion JSON into an executable
taskpack, clears the semantic blocker, re-validates the result, and optionally
freezes it for the normal run path.

Post-dogfood queue correction status: queue selection now downgrades
operator-review and process-maintenance next steps, reports
`no_auto_dispatchable_items` when no concrete worker goal remains, preserves a
missing selected item in compact pursue recaps, and lets `status` recompute a
stale saved pursue queue before recommending the next operator action. When a
historical `pursue_next_action` is superseded by integration-baseline review,
status marks it as superseded instead of presenting two competing actions.
Operator integration acknowledgement is now explicit: `agentteam integrate
--record-only` marks a baseline as `acknowledged` without merging or rebasing,
so manually handled integration baselines stop appearing as the primary status
action.

### Post-M67: Cost Attribution And Long-Run Validation

Status: planned measurement-first route. Risk-aware repo-map handoff routing is
implemented; complete model-usage attribution and comparative validation are
not yet implemented.

Research claims, experiment boundaries, and continue/narrow/stop criteria are
governed by the operator-approved
[`agentteam_research_positioning.md`](../research/agentteam_research_positioning.md).
This roadmap remains implementation authority and must not broaden or
reinterpret those claims.

Decision: do not start an unbudgeted long-running benchmark or broaden the
runtime with more adapters, roles, dashboards, protocols, or artifact types
until AgentTeam can explain its model cost by run, round, stage, role, task, and
attempt.

A 2026-07-11 read-only scan of the existing `verisilicon` work root found five
runs and four worker results, but zero of four expected attempts had reported
token usage. The current aggregate therefore cannot distinguish taskpack
authoring, planning, repo mapping, implementation, repair, or follow-up cost.
M67 live author calibration also showed 283-287 second authoring latency, which
makes attribution a prerequisite for judging net benefit.

The ordered route is:

1. capture one correlated provider-usage record for every supported Codex
   invocation, including taskpack authoring;
2. project usage by stage, role, round, model, task, and attempt, with explicit
   collection coverage;
3. add optional budget warnings and resumable hard stops at safe scheduler
   boundaries;
4. compare `single_codex`, `agentteam_direct`, and `agentteam_full` through a
   reproducible experiment manifest;
5. reach 100% benchmark-counted usage coverage in short-task calibration before
   a medium multi-round comparison;
6. complete fault-injection and inflight-resume validation;
7. run one budgeted real long-running task with a semantic feedback round;
8. use the evidence to continue the native runtime, narrow it to an
   artifact-governance layer, or archive the experiment.

Detailed objectives, schemas, acceptance gates, stop conditions, comparison
metrics, maintainability follow-up, and explicit non-goals are recorded in
`implementation_artifacts/plans/2026-07-11-cost-attribution-and-long-run-validation.md`.
The semantically complete Phase 1 taskpack is
`implementation_artifacts/plans/2026-07-23-phase1-model-invocation-usage.md`,
with its deterministic task graph in
`implementation_artifacts/plans/2026-07-23-phase1-model-invocation-usage.blueprint.json`.
Execution remains blocked by
`implementation_artifacts/plans/2026-07-24-phase1-execution-preflight.md`,
which first verifies the host's crash-safe invocation supervision, repairs
verified dependency dispatch, and then adds strict multi-item blueprint
materialization and enforced post-backlog integration gates. Phase 1 treats
usage capture and invocation projection as one
review-gated milestone with ordered internal tasks.
Crash-safe invocation recovery in this milestone is intentionally local-Linux
specific: PRE-00 must prove pidfd plus systemd user transient-service
authority with user linger enabled. Cross-platform supervision remains outside
this phase.
M68 multi-model adapters remain deferred. Model-usage records must remain
compact structured events and DB projections, not new per-invocation prose
trace files.

## Longer-Term Route

These items should wait until M23-M30 have made the local runtime reliable:

- MCP tool and context compatibility as adapter capabilities, not as the native
  control plane, and initially around Codex runtime sessions.
- Richer repository analysis using actual compilers, LSP, build systems, and
  static analyzers, with compact summaries fed to repo and role context
  packages after the read-only M65 grounding path proves useful.
- Moving from a rebuildable DB projection to a DB-primary artifact store, if the
  hybrid M40 path proves reliable and file-backed replay becomes the bottleneck.
- Policy-governed semantic feedback where implementation evidence can propose
  updates to design authority artifacts without letting ordinary workers edit
  those artifacts directly.
- API or executable backend adapters for DeepSeek, Claude Opus, Claude Code, or
  other models only after credentials, contracts, and result extraction paths
  are available.

## Explicit Non-Goals For The Current Route

- No full-repository JSON dump as planner context.
- No unrestricted planner writes to backlog, roadmap, design, or source code.
- No automatic edits to semantic authority artifacts by implementation workers.
- No live-model call requirement in normal unit tests or CI.
- No distributed multi-host orchestration before the local runtime is stable.
- No A2A dependency for the native control plane.

## Update Policy

Update this roadmap when one of these events occurs:

- a milestone changes what the next milestone should be;
- a validation result exposes a missing capability or invalid assumption;
- the user makes an explicit product or architecture decision;
- implementation evidence shows that a listed milestone should be split,
  reordered, or removed.

Do not update this roadmap for ordinary local implementation details that are
already captured in milestone plans, events, or test output.

PRE-00 through PRE-04 in
`implementation_artifacts/plans/2026-07-24-phase1-execution-preflight.md`
are complete in the reviewed `phase1-pre04-7f6121d` runtime release.

The next ordered route is:

1. complete P0-A from
   `implementation_artifacts/plans/2026-07-25-p0a-experiment-readiness-guard.md`;
2. complete the Phase 1 contract approval, materialize the tracked blueprint,
   and execute its capture, replay, projection, controller, and query gates as
   one milestone;
3. implement P0-B experiment harness, reset/isolation, budgets, operator
   ledger, and result bundle;
4. begin short calibration only after the machine-readable readiness guard
   reports all seven P0 experiment-readiness capabilities passed.

`P0 experiment readiness`, research `Phase 0`, and execution-preflight
`PRE-00` through `PRE-04` are distinct terms. Phase 1 usage attribution is a
component of P0 closure, not work that starts after P0 is complete. Do not
begin the real long-running comparison until short calibration reaches the
usage-coverage and reconciliation gates in the linked route note.

<!-- phase1-model-invocation-usage:start -->
### Phase 1 model invocation usage

- Status: `finalization_pending`
- Validated code: `c6bd4868cc83a23d3182d281273d6efb0bfa83b4`
- Evidence digest: `5350114b77a1013d3691e22eb894e0551a8be8def190135f564a149d46f10ec3`
- Merge recommendation: conditional; wait for the external P1-06E finalization artifact and immutable operator approval.
<!-- phase1-model-invocation-usage:end -->

<!-- phase2-experiment-harness:start -->
## Phase 2 Experiment Harness

- Finalized: `2026-08-05T12:40:00Z`
- Status: `ready_for_operator_review`
- Live calibration usage coverage: `100%`
- Next phase: research benchmark execution and comparison.
<!-- phase2-experiment-harness:end -->

### Decision-Centric Execution Graph

Status: architecture approved; D0-D2 decision authority and projection are
implemented at `0ce9fdb`; D3 runtime propagation and the acceptance integration
gate are implemented at `b36714c`; D4 Git-backed recovery is implemented at
`835aee4`; D5 measured artifact reduction and additive legacy indexing are
implemented at `467f073` and verified by `984` passing tests (`4` skipped).

Before expanding long-running benchmark execution, reorganize durable runtime
state around decisions rather than runs or files. Git becomes code-state
authority, the compact decision ledger becomes intent-lineage authority,
events remain execution facts, and SQLite remains a rebuildable projection.
Only contract, code-state, evidence, and report objects remain durable
artifacts.

Implement D0 through D5 in order from
[`2026-08-06-decision-centric-execution-graph.md`](plans/2026-08-06-decision-centric-execution-graph.md).
The completed migration is additive: it does not rewrite historical runs or
change benchmark claims. New decision-bound runs use Git code-state, bounded
decision-linked evidence, and one content-addressed report as terminal
authority; legacy runs remain readable and may receive deterministic additive
indexes through `agentteam artifacts migrate-legacy`.

On 2026-09-06, the operator clarified the architecture boundary: decisions are
the first-class source of choices and authorization, while the task graph
expresses current work structure and progress. Both serve the authorized goal.
The decision provenance view is not the task-dependency DAG. See
[Goal, Decision, And Task Graph](plans/2026-08-06-decision-centric-execution-graph.md#goal-decision-and-task-graph)
for responsibilities, revision rules, and non-duplication boundaries. This is
an approved design clarification only; it does not extend D0-D5 completion
claims, modify frozen contracts, or schedule a new implementation milestone.

The subsequent operator request to integrate and verify the execution graph
is tracked separately in
[`Task Graph Execution Pilot`](plans/2026-09-06-task-graph-execution-pilot.md).
It reuses the native two-phase backlog/planner path for graph-ready dispatch,
goal coverage, and decision-linked additive planning. Its provider-free tests
do not extend the historical D0-D5 or benchmark completion claims; live model
planning quality and long-task cost remain separate experiments.

### Post-D5 Phase 3 Route

Phase 3A is complete. Its decision-bound contract is in
[`2026-08-06-phase3-decision-bound-benchmark-readiness.md`](plans/2026-08-06-phase3-decision-bound-benchmark-readiness.md).
Its approved blueprint materialized four tasks: one bounded repo-map handoff,
SWE-EVO adapter and deterministic selection, immutable preregistration, and a
provider-free readiness gate. The blueprint binds every task to an active
execution decision and requires a separate authorization for any live scored
pilot.

The controller-only `phase3a-readiness-closure-v4` run passed `P3-READY` at
gate epoch `1` against integration head `ebce7b10a0ab7b2f9dc3e3936df3f7c2e1e77a02`.
The retained evidence digest is
`d87486c41ef79707d52408215b05d22b52d736d16380001590d031c4fb483af7`;
provider calls and scored executions were both zero. This closes readiness,
not the later live benchmark.

Ordered follow-on work is:

1. prepare and then freeze a separate Phase 3B live-pilot taskpack with actual
   instances, per-instance preregistrations, aggregate budgets, mode order,
   model profile, and epoch-bound operator authorization; the provider-free
   preparation contract is
   [`2026-08-10-phase3b-live-pilot-preparation.md`](plans/2026-08-10-phase3b-live-pilot-preparation.md);
2. choose Phase 4 ablations from pilot evidence;
3. run Phase 5 normal resume and fault-injection recovery experiments;
4. run the Phase 6 semantic-feedback long task;
5. record a continue, narrow, or archive direction decision.

Ordinary non-benchmark Codex execution now uses the implemented
`gpt-5.6-cost-aware.v1` role-risk routing policy documented in
[`2026-08-10-cost-aware-model-routing.md`](designs/2026-08-10-cost-aware-model-routing.md).
Phase 3 scored runs remain outside that adaptive policy: their model and
reasoning profile are frozen by experiment authority so routing cannot become
an uncontrolled variable.

Adaptive retry routing is scheduler-owned through
`agentteam_retry_decision.v1`. It separates same-model retry, bounded model
escalation, environment repair, integration repair, replanning, review, and
blocking; attempt count alone never authorizes an upgrade.

Do not pre-expand Phase 4 through Phase 6 into worker tasks. Their direction is
fixed by the research authority, but their execution decisions depend on
accepted evidence from the preceding phase.

### Phase 3B Live Smoke Status

The first live execution chain was exercised through epochs v12-v19. The
runtime now reaches a real Codex worker, captures provider usage, seals a patch,
launches the frozen official evaluator, and cleans resource parents. The v19
Requests worker produced a substantive 3,523-byte patch and reported 993,892
tokens, but the official evaluator timed out at 1,800 seconds and produced no
valid score.

Stage-level Phase 3 cost profiling is now implemented as a rebuildable
`phase3_cost_profile.v1` projection over invocation terminal authority. It
keeps cached input, uncached input, output, reasoning, role, stage, mode,
outcome, model time, controller/common-acceptance time, and official-evaluator
time separate. It also accounts for provider usage in unsealed failed runs as
infrastructure waste. Frozen experiment result schemas and historical run
artifacts remain unchanged.

Provider-free implementation now closes the environment mechanism in items
1-3 below for the unused `psf__requests_v2.12.2_v2.12.3` probe. It does not
retroactively repair v12-v19 and does not authorize a provider call. Do not
expand the pilot until a new execution decision freezes the replacement
selection and completes item 4:

1. freeze the selected deterministic Requests task whose focused public
   assertion does not use network latency;
2. bind the controller-owned public verification environment so
   taskpack, integration, and common acceptance use an environment equivalent
   to the official benchmark image;
3. retain the proof that the public runner exposes neither the Podman control
   socket nor evaluator-only Arrow fields, gold patches, or hidden test patches;
4. execute one repetition of each mode before expanding to the full pilot, and
   compare quality per total and uncached token rather than raw totals alone.

The detailed epoch and cost audit is in
[`2026-08-13-phase3b-live-smoke-v12-v19.md`](reports/2026-08-13-phase3b-live-smoke-v12-v19.md).

The single-instance replacement calibration and its preceding infrastructure
failures are recorded in
[`2026-08-14-phase3-single-instance-calibration-attempt.md`](reports/2026-08-14-phase3-single-instance-calibration-attempt.md).
The retained run completed one sealed repetition of `single_codex`,
`agentteam_direct`, and `agentteam_full` with complete usage and resource
evidence. All modes tied at FAIL_TO_PASS `0/4`, PASS_TO_PASS `104/109`, and
partial score `0.290826`. Direct and full orchestration consumed respectively
`3.4365x` and `2.2356x` the single-agent tokens, so neither satisfies the
preregistered `2.0x` token gate and pilot expansion is not authorized.

An excluded older candidate conflicts with the evaluator-only test patch,
while all retained candidates pass deterministic patch-compatibility checks.
The accepted policy retains the complete candidate patch, requires clean
hidden-test composition before scoring, and records `candidate_patch_invalid`
or `evaluator_patch_conflict` without a quality score. Provider cost remains
accounted as `invalid_execution`, not infrastructure waste. New protocols bind
this policy explicitly; historical artifacts remain unchanged. The replacement
runtime release and bundle described below satisfy the re-freeze requirement.

Input-cost profiling attributes the largest avoidable context growth to failed
test outputs of 243,125-331,745 characters and, in direct mode, six unnecessary
web searches. Runtime commit `d2f2207` therefore freezes a 4,000-token
per-tool-output model-context limit and disables web search for all four Phase
3 provider positions while leaving provider access and evaluation unchanged.
The mechanism passes 1,198 provider-free tests with 7 skips. Frozen bundle
`a54007b0620f8e0db8930937c2f951426cc6359ee394213588c1e297c4c54a79`
completed zero-execution initialization and resource cleanup without a model
call.

No cost-reduction claim follows from that provider-free result. Do not rerun
the same Requests instance merely as a smoke test. The next scored decision
must either select a new instance for broader evidence or preregister a bounded
Requests repetition specifically to estimate the containment policy's causal
effect, including its expected information gain and token ceiling.

The bounded Requests historical-control screen is now complete and stopped at
its aggregate token gate. Single-agent total usage fell from `318,079` to
`266,392` tokens, but direct AgentTeam usage rose from `1,093,093` to
`2,775,697` tokens and reached `10.4196x` the treatment single-agent cost.
After cumulative usage reached `3,042,089` tokens, the controller correctly
did not launch full mode. Transcript profiling found 538,643 characters of
direct-mode command output, including one 332,589-character pytest result;
these are complete operator events, not evidence that the same bytes entered
model history. The supported conclusion is that a 4,000-token per-tool limit
did not bound cumulative input across 41 tool calls and repeated sampling.

Phase 3 expansion remains unauthorized. Runtime release
`phase3-calibration-b83c980` and provider-free preparation bundle
`0431260bc6618402c72b965455e197c951d90528793c78d451c785c41d26d416`
now freeze the cumulative-context policy: active context compacts at 32,768
tokens, PreToolUse reserves at most 16 execution slots under a lock, warns at
call 12, and rejects call 17 onward while leaving final response and terminal
usage available. Parallel tool requests cannot overshoot the limit.
Provider-free replay measured 5-13 calls for retained valid positions and 41
for the failed treatment direct worker. The implementation passes all 1,209
provider-free tests with 7 skips, and installed Codex 0.147.0 accepts the exact
generated hook and compaction configuration without a provider call. The
bundle has no live authorization; another provider call still requires a
separate execution decision. Detailed evidence is recorded in
[`2026-08-14-phase3-cumulative-context-budget.md`](reports/2026-08-14-phase3-cumulative-context-budget.md).

The separately authorized bounded Requests retest is now complete. It ran all
three modes for `853,231` aggregate tokens, a `59.796%` reduction from the
retained historical total. Direct/single cost fell to `1.2893x` and
full/single to `1.9505x`, but Phase 3 expansion remains unauthorized. Direct
mode exhausted its common 16-tool boundary before post-patch verification, and
full mode's candidate test overlapped the evaluator-only test patch. Only
single received an official score, which remained unresolved at FAIL_TO_PASS
`0/4`, PASS_TO_PASS `104/109`, and partial `0.290826`.

The ordered provider-free repair is now complete. The shared `12/16` boundary
remains unchanged, but a complete scope-valid patch can explicitly defer only
its unfinished verification to the existing isolated controller. New Phase 3
protocols also retain complete candidate output while separating conventional
candidate tests from the production patch submitted to official evaluation.
Legacy protocols retain complete-patch behavior. The implementation passes
`1215` provider-free tests with `7` skips and made zero model calls.

The provider-free refreeze is also complete. Inactive release
`phase3-calibration-9f0be43` and preparation bundle
`efdece0f715d20439223edda532c57e9b394eaf9fb69fd5eeb962e5332d98abc`
bind the accepted runtime, protocol, direct taskpack, controller handoff, and
candidate policy. Independent replay validated 15 artifacts, the Codex config
probe passed, and no live authorization or provider evidence was published.

Phase 3 expansion remains unauthorized. Within the benchmark-research track, a
later scored run would require a separate execution decision selecting a new
SWE-EVO instance, expected information gain, paid token ceiling, and abort
conditions. A bounded Requests repetition remains an alternative, but its
marginal information value is lower. Do not infer cost or quality improvement
from provider-free tests. Refreeze evidence is in
[`2026-08-16-phase3-provider-free-refreeze.md`](reports/2026-08-16-phase3-provider-free-refreeze.md).

The fixed DVC `locate -> implement -> verify` worker-turn experiment is also
complete and rejected as a default: aggregate live usage was `820040` tokens,
uncached input increased by `61.08%`, and the implementation turn reread 15 of
17 locate-stage source paths before the budget gate prevented model verify.
The follow-up adaptive mechanism test is complete and retained as optional
experimental evidence, but is not the default. On the same DVC instance it used
one model invocation, matched the fixed-turn official score, reduced total tokens by
`15.754%`, reduced uncached input by `24.023%`, and launched no repair worker.
It is not merge-ready because two candidate-authored function tests failed, and
one instance does not establish general benchmark improvement. The experimental
plan and result are in
[`2026-08-16-phase3-adaptive-checkpoint-controller-verification.md`](plans/2026-08-16-phase3-adaptive-checkpoint-controller-verification.md).
It evaluated a task-bound deterministic handoff, one implementation worker,
controller-owned verification, and a repair worker only for actionable semantic
failures. Related-work support and the remaining novelty gap are recorded in
[`adaptive_checkpoint_controller_validation_related_work.md`](../../../research/adaptive_checkpoint_controller_validation_related_work.md).

### Long-Cycle Semantic Authority Correction

The operator-approved architecture boundary is now
[`2026-08-16-long-cycle-semantic-authority-boundary.md`](designs/2026-08-16-long-cycle-semantic-authority-boundary.md).
AgentTeam's core objective is to carry a broad, ambiguous goal through a long
sequence of planning, implementation, review, recovery, and replanning. The
runtime owns durable decisions, scheduling, resource control, Git state,
command execution, and authority gates. Agents retain semantic responsibility
for decomposition, implementation, verification selection, diagnosis, review,
and replanning.

This corrects the preceding route without changing its experimental facts.
Controller-owned command execution remains an optional cost-saving primitive;
it does not require the core runtime to infer a complete verification plan or
classify every repository failure. Checkpoints exist only at meaningful
decision, milestone, code-state, subsystem, or recovery boundaries.

The next ordered work is one decision-bound long-cycle system exercise, not an
extension of the checkpoint classifier:

The frozen first exercise is
[`2026-08-17-long-cycle-dogfood-v1.md`](plans/2026-08-17-long-cycle-dogfood-v1.md).
It targets AgentTeam itself, allows at most three isolated taskpack rounds, and
includes one controlled stop/resume injection without granting source merge,
push, or release authority to the running agents.

That first exercise stopped after a verified repository-map artifact was
rejected solely because its final summary did not repeat eleven semantic
labels. The result and repaired boundary are recorded in
[`2026-08-17-long-cycle-dogfood-v1-result.md`](reports/2026-08-17-long-cycle-dogfood-v1-result.md).
Recovery contract
[`2026-08-17-long-cycle-dogfood-v2-recovery.md`](plans/2026-08-17-long-cycle-dogfood-v2-recovery.md)
reuses the reviewed handoff, launches only the dependent implementation task,
and keeps the full multi-round claim open.

The recovery result is recorded in
[`2026-08-17-long-cycle-dogfood-v2-recovery-result.md`](reports/2026-08-17-long-cycle-dogfood-v2-recovery-result.md).
It recovered and verified an opt-in parent `pursue --resume` implementation and
confirmed that reviewed handoff reuse avoids a second repo-map provider call.
It also exposed two failed acceptance conditions: the old default L2 evidence
policy blocked isolated integration before deterministic verification, and the
single implementation invocation settled `6,353,058` tokens against a
`1,500,000` ceiling. Commits `95550c8` and `9e44e14` contain the operator-reviewed
feature and evidence-boundary correction. Full multi-round and live recovery
claims remain open; no further provider execution is authorized by this result.

The provider-free process replacement rehearsal is now complete and recorded
in
[`2026-08-17-process-level-pursue-recovery-rehearsal.md`](reports/2026-08-17-process-level-pursue-recovery-rehearsal.md).
It ran the real CLI sequence across separate processes: active fake worker,
external stop, stopped parent recap, frozen-run continue, and parent
`pursue --resume`. The first replay found that continue did not consume the
durable stop request, so the replacement scheduler immediately stopped again.
The repaired runtime retains the stop decision as a consumed record, resumes
stopped schedulers with or without inflight attempts, retries only interrupted
work, and does not resubmit a completed pursue round. Full discovery passes
with `1,264` tests run, `7` skips, and no failures. This closes the
provider-free process-recovery gap only; the provider-backed long-cycle and
token-ceiling claims remain open.

1. give the framework one broad goal and let a planning role create the roadmap
   and current milestone;
2. run multiple implementation and review rounds with autonomous replanning;
3. resume from compact decision handoffs and retained Git state;
4. stop only at completion, a frozen budget boundary, or an unresolved L3
   decision;
5. measure accepted milestones, operator interventions, recovery success,
   repeated repository reads, total tokens, and wall time;
6. turn only observed material gaps into subsequent runtime tasks.

The first independent-review dogfood is complete as an informative failed live
sample. It launched taskpack author, repo-map, and implementation roles, but the
reviewer did not run because the authored taskpack used directory-valued output
artifacts, a noncanonical reviewer role, and a permanent structural blocker.
The retained candidate plus operator repair now provide canonical reviewer
routing, strict lineage-bound recommendations, controller persistence,
recommendation-constrained follow-up, and a separate read-only reviewer
validation path. Full provider-free discovery passes `1,280` tests with `7`
skips. Details and the `8,752,776`-token cost record are in
[`2026-08-18-long-cycle-independent-review-dogfood-result.md`](reports/2026-08-18-long-cycle-independent-review-dogfood-result.md).

Do not replay the same paid task solely to obtain a successful label. The next
provider-backed long-cycle sample should exercise the repaired review stage on
a new substantive task and retain the reviewer recommendation. The broader
claim that compact worker context reliably lowers cost remains open because
this cross-cutting implementation worker consumed `7,117,572` tokens.
