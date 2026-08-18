# AgentTeam Command Reference

This document is the operator reference for the `agentteam` command. It explains
what each command is for, when to use it, and which outputs or side effects to
expect.

For exact parser flags, run:

```bash
agentteam help
agentteam help <command>
agentteam <command> --help
```

## Mental Model

AgentTeam is normally launched from a target project repository. The target
repository owns `.agentteam/profile.json`; runtime data lives under the
profile's `work_root`, usually outside the repository.

The usual lifecycle is:

```bash
agentteam init --interactive
agentteam doctor
agentteam start
agentteam status
agentteam report
agentteam integrate --taskpack <taskpack-id>
agentteam next --from-taskpack <taskpack-id> --goal "continue with the next optimization"
agentteam pursue --goal "long-running optimization goal" --max-rounds 3
```

Use `--json` when another program needs structured output. Text output is kept
compact for terminal use.

## Command Groups

| Group | Commands | Purpose |
| --- | --- | --- |
| Project setup | `init`, `doctor`, `grounding`, `update`, `db`, `artifacts`, `stats`, `gc` | Configure, inspect, and maintain the local AgentTeam installation for a project. |
| Run lifecycle | `start`, `next`, `queue`, `pursue`, `continue`, `stop`, `status`, `explain-status`, `watch`, `logs`, `report`, `paths` | Start work, inspect progress, stop safely, and understand completed runs. |
| Result integration | `integrate` | Merge verified integration-baseline changes back to the target repository. |
| Notification | `notify` | Test Feishu delivery or resend completion summaries. |
| Semantic feedback | `feedback` | Record implementation evidence as review-gated semantic feedback proposals. |
| Operator intervention | `resume`, `answer`, `permissions`, `chat` | Resolve manual gates, permission requests, or discuss a run with diagnostic context. |
| Taskpack management | `taskpack` | Draft, validate, freeze, list, and delete taskpacks. |
| Low-level runtime | `submit`, `run` | Lower-level commands used by scripts or advanced debugging. |

## Project Setup

### `agentteam init`

Creates or updates `.agentteam/profile.json` in the target repository.

Use it when:

- A repository has not been initialized for AgentTeam.
- You need to change the project key, `work_root`, runtime defaults, Feishu env
  variable names, or verification profile.

Common examples:

```bash
agentteam init --interactive
agentteam init --project-key verisilicon --work-root ~/.local/share/agentteam/verisilicon
agentteam init --verification-command-json '["python3", "-m", "unittest", "discover"]'
agentteam init --performance-command-json '["python3", "tools/bench.py", "--json"]' --metric latency_ms --metric accuracy
```

Important options:

- `--project-root`: target repository root. Defaults to current directory.
- `--project-key`: stable local project identifier.
- `--work-root`: where drafts, frozen taskpacks, runs, artifacts, and releases are stored.
- `--author-runtime`: taskpack author runtime, currently `fake` or `codex`.
- `--runtime`: worker runtime, currently `auto`, `fake`, or `codex`.
- `--codex-model`: pin one model for taskpack authoring and workers. Supplying
  it selects fixed routing instead of the ordinary adaptive policy.
- `--reasoning-profile`: reasoning effort for a pinned model. Supported values
  are `none`, `low`, `medium`, `high`, `xhigh`, and `max`; fixed mode defaults
  to `high` when omitted.
- `--verification-command-json`: correctness verification command recorded in the project profile.
- `--performance-command-json`: benchmark command recorded in the project profile.
- `--metric`: tracked metric name. Repeat for multiple metrics.
- `--feishu-webhook-env`: env var name that contains the Feishu webhook URL.
- `--force`: overwrite an existing profile.

Side effects:

- Writes `.agentteam/profile.json`.
- Adds `.agentteam/` to `.git/info/exclude` when possible.

#### Model routing

When no fixed `--codex-model` is configured, ordinary Codex taskpacks use the
built-in `gpt-5.6-cost-aware.v1` policy:

| Role or risk | Model | Reasoning |
|---|---|---|
| Taskpack author, planner, context builder, reviewer | `gpt-5.6-terra` | `medium` |
| Repo map and L0 implementation | `gpt-5.6-luna` | `medium` |
| L1 implementation | `gpt-5.6-terra` | `medium` |
| L2/L3 implementation and semantic authority | `gpt-5.6-sol` | `high` |

A retryable failure does not automatically escalate. The scheduler first
records a structured retry decision. Timeouts and transient provider failures
retry the same profile; environment and contract failures stop for repair or
review; only model-output failures and verification failures attributable to a
known-clean baseline may escalate once from Luna to Terra, Terra to Sol/high,
or Sol/high to Sol/xhigh. The
scheduler freezes the choice in each dispatch and records its reason in
invocation evidence. Existing frozen taskpacks without a routing policy keep
their previous behavior.

Benchmark taskpacks must pin a fixed profile or use their separately frozen
experiment model contract. Adaptive production routing must not silently alter
a controlled comparison.

#### Independent review routing

New taskpacks default to
`policy.independent_review_mode: milestone`. Under this mode:

- L0/L1 tasks implement and self-test without an independent model reviewer;
- the Controller still runs the declared verification and checks the actual
  diff, write scope, and integration result;
- a substantial L2 milestone may declare one reviewer after all of its
  implementation and repair tasks complete;
- the reviewer receives one aggregate contract bound to the final integration
  HEAD and every reviewed task/attempt;
- L3 work still requires semantic architecture authority before implementation.

The taskpack author decides whether an L2 milestone is substantial enough to
require review. Cross-module changes, public or semantic contract changes, and
operator-requested reviews are normal reasons. A reviewer is not added merely
because a small task has tests. Use
`policy.independent_review_mode: task` only for an explicit single-task review;
taskpacks without this field retain legacy task-level behavior for replay.

### `agentteam doctor`

Checks whether the current project is ready to run AgentTeam.

Use it when:

- A new project was just initialized.
- A command fails and you want a quick environment diagnosis.
- You are unsure whether the profile, git repository, verification command, or
  Feishu settings are valid.

Examples:

```bash
agentteam doctor
agentteam doctor --project-root /path/to/repo --json
agentteam doctor --invocation-supervision-probe
agentteam doctor --invocation-supervision-probe --json
```

What it checks:

- The project root is inside a git repository.
- `.agentteam/profile.json` loads successfully.
- `work_root` exists or can be created later.
- The verification profile has a correctness command.
- Feishu webhook env configuration is present when enabled.
- The `codex` CLI is available on `PATH`.

Output status:

- `passed`: no failed checks.
- `failed`: at least one required check failed.
- Individual checks may be `passed`, `warning`, `failed`, or `skipped`.

#### Invocation-supervision host probe

`--invocation-supervision-probe` is an explicit Linux host-capability test. It
is the only `doctor` mode that may create a systemd unit; ordinary
`agentteam doctor` remains read-only. The probe has a bounded timeout and does
not invoke Codex, a model adapter, or any provider.

The probe requires all of the following:

- Linux `pidfd_open` support and a valid current boot ID.
- `loginctl show-user` reporting `Linger=yes`, so the user manager persists
  after logout.
- A stable system-level `user@<uid>.service` identity, control group, manager
  PID/start time, and `KillMode=control-group` or `KillMode=mixed`.
- A newly allocated systemd user transient `Type=oneshot` service with
  `RemainAfterExit=yes` and `KillMode=control-group`; an existing unit with the
  generated name is rejected rather than reused.
- Agreement among the transient unit's `InvocationID`, `MainPID`, process
  start ticks, `/proc/<pid>/cgroup`, and exact systemd `ControlGroup`.
- A pidfd for the inert gated helper, followed by helper exit and
  `cgroup.events` reaching `populated 0` at that exact persisted control group
  while the unit identity remains queryable.

The command then explicitly stops and resets the transient unit and removes
its gate state. Success and every failure path attempt the same bounded
cleanup. A timeout, disabled linger, unsuitable enclosing `KillMode`, missing
or changed identity, unexpected unit reuse, non-empty control group, or
incomplete cleanup returns a nonzero exit status.

JSON output is intentionally compact: it contains only fixed capability
booleans, the boot ID, the bounded enclosing `KillMode`, `provider_calls: 0`,
the status/failure code, and cleanup status. It does not include command
environments, environment-variable values, subprocess output, unit paths, or
probe-state paths.

This check must be run by an operator on the actual execution host because
mocked tests cannot establish the authority or persistence of that host's user
manager:

```bash
agentteam doctor --invocation-supervision-probe --json
systemctl --user list-units \
  'agentteam-invocation-probe-*.service' \
  --all --no-legend
```

Accept the host evidence only when the first command exits zero with
`status: "passed"`, `provider_calls: 0`, `cgroup_drained: true`, and
`cleanup_complete: true`, and the second command prints no probe unit. Record
the compact JSON result with the reviewed active release ID. Source merge,
push, and release activation remain separate operator-review actions.

### `agentteam grounding`

Summarizes the target repository before taskpack authoring or follow-up
planning.

Use it when:

- You want to see which languages, project tools, and test entrypoints the
  framework can detect.
- A broad optimization goal needs a lightweight repo-level grounding before
  decomposition.
- You want candidate verification commands without executing them.

Examples:

```bash
agentteam grounding
agentteam grounding --project-root /path/to/repo
agentteam grounding --project-root /path/to/repo --json
```

Behavior:

- Reads tracked files with `git ls-files`, with an `rg --files` fallback for
  nonstandard repositories.
- Detects common source languages, project tool files such as `pyproject.toml`,
  `package.json`, `Makefile`, `CMakeLists.txt`, `Cargo.toml`, `go.mod`, `pom.xml`,
  `build.gradle`, and `meson.build`.
- Reports test entrypoint hints from common test file names and `tests/`
  directories.
- Reports candidate verification commands such as `python3 -m unittest
  discover`, `npm test`, `make test`, `cargo test`, or `go test ./...`.
- Does not run candidate commands, install dependencies, start workers, write
  taskpacks, or mutate the target repository.

### `agentteam update`

Manages side-by-side AgentTeam runtime releases for a target project.

Use it when:

- You changed AgentTeam itself and need a target project to use the new runtime.
- You want to see the active release.
- You need to activate or roll back to a release.
- You want to prune old releases.

Examples:

```bash
agentteam update --status
agentteam update --from-git /home/liuql/projects/agentteam --ref native-runtime-m0
agentteam update --from-git https://github.com/liuqliang/agentteam.git --ref v0.1.3
agentteam update --from /home/liuql/projects/agentteam/.worktrees/native-runtime-m0 --release-id native-runtime-m0-<id>
agentteam update --activate native-runtime-m0-<id>
agentteam update --rollback native-runtime-m0-<older-id>
agentteam update --prune
```

Notes:

- `--from-git` installs from a local git repository or remote git URL at an
  explicit ref, resolves it to a commit, stores the code under the global
  runtime release cache, and activates a project-local pointer.
- `--from` installs from a clean AgentTeam checkout and activates the new release.
- Legacy `--from` installs prune old completed-run project-local releases by
  default, while protecting the active release and releases pinned by
  nonterminal runs.
- Git-backed releases are stored once under
  `~/.local/share/agentteam/runtime-releases/<source-key>/<release-id>/`; each
  project stores only refs, active release metadata, events, and run pins.
- Use `--status` to see `active_release`, `latest_installed_release`, and whether
  active is latest.

### `agentteam db`

Rebuilds or checks the project-level artifact projection database at
`<work_root>/agentteam.db`.

Use it when:

- You want faster project-level inspection in future DB-backed commands.
- You suspect the projection is stale or missing.
- You deleted `agentteam.db` and want to regenerate it from authoritative files.

Examples:

```bash
agentteam db rebuild
agentteam db check
agentteam db rebuild --project-root /path/to/repo --json
agentteam db check --project-root /path/to/repo --json
```

Important behavior:

- `agentteam.db` is a rebuildable projection. Frozen taskpacks, run
  directories, `events.jsonl`, reports, patches, and state snapshots remain the
  authoritative records.
- Model-invocation authority likewise remains in immutable per-invocation
  `started.json`/`terminal.json` records and their canonical
  `model_invocation_started`/`model_invocation_usage_recorded` events. SQLite
  may join and aggregate those records, but it cannot create a missing start,
  close an open invocation, repair provider usage, or change an authoritative
  token total.
- `rebuild` scans `frozen/` and `runs/`, writes a temporary database, then
  replaces the old projection only after a successful rebuild.
- `check` compares projected counts and artifact digest with a fresh file scan
  and reports mismatches such as stale event counts or changed artifact
  content. Invocation checks also compare the authority invocation digest,
  coverage, open count, and token aggregates. It does not mutate files.
- The projection indexes runs, taskpacks, events, tasks, compact evidence
  summaries, artifact hashes/sizes, and per-run token/stat aggregates.
- M60 read-through commands use the DB only when `agentteam db check` would
  report a fresh projection. Fresh reads report `projection_source` set to
  `db`, `projection_status` set to `fresh`, and `projection_db_path`.
- If the projection is missing, stale, corrupt, or unreadable, read-through
  commands fall back to authoritative files and report `projection_source` set
  to `files`, `projection_warning` set to `projection_db_unavailable`, and
  `next_action` set to `run agentteam db rebuild`. JSON payloads that expose
  operator hints may also include `operator_hint: agentteam db rebuild`.
- Operators can run commands normally, inspect `projection_source`, and run
  `agentteam db rebuild` only when a fallback warning asks for it. Correctness
  does not depend on manually maintaining `agentteam.db`.
- M60 does not delete artifacts, does not make `agentteam.db` authoritative,
  and does not add automatic rebuilds to read-only operator commands.

### `agentteam artifacts`

Measures retained run cost or adds decision links for pre-decision history.

Examples:

```bash
agentteam artifacts cost
agentteam artifacts cost --taskpack <taskpack-id> --json
agentteam artifacts migrate-legacy --project-root /path/to/repo
```

Important behavior:

- `cost` is read-only. It reports retained file count and bytes plus duplicate
  patch, raw-log, changed-file, runtime-output, and prose-report payloads. It
  excludes disposable worker and integration worktrees from the measurement.
- `migrate-legacy` recursively discovers historical run directories, creates
  deterministic synthetic `legacy execution lineage` decisions, and links
  known contracts, Git commits, validation summaries, and reports.
- Migration is additive and idempotent. It does not edit or delete historical
  taskpacks, runs, events, patches, reports, or state files.
- Missing historical rationale is recorded as missing; the command does not
  infer a rationale from later execution output.
- New decision-bound runs retain Git code-state instead of terminal patch
  copies. The decision ledger and retained files remain authoritative, while
  `agentteam.db` remains a rebuildable projection.

### `agentteam experiment`

Validates readiness and experiment authority without implicitly authorizing a
provider call.

Examples:

```bash
agentteam experiment readiness
agentteam experiment validate-manifest --manifest manifest.json
agentteam experiment check-pilot --manifest manifest.json
agentteam experiment calibrate-deterministic \
  --request calibration-request.json \
  --output phase2-deterministic-calibration.json
agentteam experiment show --run <run-id>
agentteam experiment compare --experiment <experiment-id>
```

`calibrate-deterministic` reads a bounded request describing an existing
sealed run family. It recomputes and publishes a canonical
`phase2_deterministic_calibration.v2` report. The report separately binds the
evaluated repository through `target_source_commit` and the AgentTeam release
through `runtime_source_commit` plus `runtime_release_identity`. The command
does not create runs, start workers, or invoke a provider.

The request follows
`experiments/native_agentteam_runtime/schemas/phase2_deterministic_calibration_request.schema.json`.
It contains exactly three primary mode runs, one repeat, the controlled
terminal-outcome runs, duplicate-request evidence, fixture roots, and explicit
authority roots. Relative paths resolve from the request file. Every input and
the output must remain under an authority root, and symlinked path components
are rejected.

Each run record has exactly `run_dir`, `sandbox_authority_root`, and
`canary_path`. The request schema requires three primary records and at least
four controlled records. Use the packaged driver below to produce the request
instead of assembling this inventory manually.

For the one-time P2-08 promotion, install the candidate with
`agentteam update --from-git` using a retained local Git repository, then run
the packaged deterministic driver from that Git-backed release itself:

```bash
python3 <release-root>/experiments/native_agentteam_runtime/m0_runtime/tools/generate_phase2_deterministic_authority.py \
  --runtime-release-root <release-root> \
  --output-root <empty-authority-root>
```

The driver verifies the installed release manifest, creates a persistent
sealed fixture run family, publishes the request and report immutably, and
uses deterministic adapters only. It refuses a non-empty output root and
does not invoke a provider. P2-08 rejects checkout-only releases because they
do not retain the full Git-exported tree needed for commit-content
recomputation. Remote-URL installs remain supported for ordinary AgentTeam
use, but this one-time promotion gate requires the local source object store
to recompute every blob OID.

Controller-only promotion blueprints may defer external authority digests
until materialization without weakening the frozen taskpack. A late-bound
file or frozen direct taskpack uses this declaration:

```json
{
  "resolve_at_materialization": {
    "authority_root": "project_work_root",
    "relative_path": "phase2/calibration/<candidate>/calibration-request.json"
  }
}
```

`authority_root` is limited to `project_root` or the `work_root` in the
project profile. The relative path must be normalized, remain below that
root, contain no symlink component, and already identify a regular file or
valid frozen taskpack. Materialization reads and verifies the source once,
copies it into `controller_authority/` inside the taskpack, replaces the
declaration with that relative snapshot path and exact digest, and records
the source-resolution inventory in taskpack context and the materialization
manifest. Directly pinned external paths are rejected; external artifacts
must take this snapshot route. Freeze independently re-resolves the tracked
blueprint, recreates the snapshots, and rejects missing, changed, moved, or
digest-drifted authority. The frozen taskpack digest covers every snapshot
file. Runtime resolves only the retained relative paths below the frozen
taskpack and no longer reads the mutable external source. File authorities
are read once: their digest and subsequent JSON/calibration/evaluator use are
derived from the same retained bytes. Each direct-mode experiment additionally
copies the verified frozen direct taskpack into that run's authority directory,
verifies the copy, marks it read-only, and executes only the private copy.

The deterministic calibration request is a closure binding rather than an
isolated file binding. Materialization snapshots every declared authority root
and records a deterministic regular-file inventory digest over each relative
path, byte size, and content SHA-256. Symlinks and special files are rejected;
empty directories and permission bits are intentionally excluded because
freeze and read-only private execution do not preserve them as input semantics.
Existing sealed run attestations contain absolute authority paths, so P2-08
recomputes against those persistent source roots while using the request bytes
retained in the taskpack. It compares every source-root inventory to the frozen
closure immediately before and after recomputation; a missing, added, removed,
or changed regular file fails the gate.

This closure check has an explicit control-plane trust boundary. The Linux
account running taskpack materialization, freeze, and P2-08 is trusted for the
duration of those operations. The check detects ordinary drift, accidental
mutation, unsafe paths or symlinks, stale digests, and changes that remain
visible at either comparison. It does not defend against a malicious process
running as that same account that replaces authority content during
recomputation and restores the original byte-identical tree before the
post-check. Defending against that actor requires a separate privileged
immutable store or mount boundary and is outside this promotion contract.
The persistent source roots are used because historical sealed-run evidence
also binds absolute paths and filesystem identity; relocating those roots would
invalidate the evidence rather than strengthen it.

### `agentteam stats`

Shows compact project-level statistics from AgentTeam runtime artifacts.

Use it when:

- You want to know how many runs, taskpacks, events, tasks, and artifacts exist.
- You want an artifact footprint summary without reading long logs.
- You want a quick token usage summary across indexed runs.
- You want to see whether the command used a fresh DB projection or file scan.

Examples:

```bash
agentteam stats
agentteam stats --json
agentteam stats --project-root /path/to/repo --json
agentteam stats --implementation-run phase1-model-invocation-usage --gate-epoch 1 --json
agentteam stats --run <attempt-scoped-run-id> --stage acceptance_live_smoke --json
agentteam stats --run-kind acceptance_evidence --backend codex --model <model> --json
```

Behavior:

- Uses a fresh `<work_root>/agentteam.db` projection when available.
- Falls back to scanning authoritative files under `frozen/` and `runs/` when
  the DB is missing, stale, or unreadable.
- File-scan fallback includes `projection_warning: projection_db_unavailable`
  and `next_action: run agentteam db rebuild`.
- Does not rebuild the DB automatically and does not mutate runtime state.
- JSON output includes counts, evidence status counts, artifact type/retention
  summaries, artifact bytes, and `model_invocation_usage`.
- Invocation output includes `invocation_count`, `open_invocations`,
  `lifecycle_terminal_coverage`, `token_usage_coverage`,
  `usage_status_counts`, `reported_token_totals`,
  `partial_known_token_lower_bounds`, bounded reason counts, the authority
  invocation digest, and attribution breakdowns.
- Both coverage denominators are unique starts whose immutable
  `coverage_class` is `supported_model_invocation`; they are not task,
  terminal-event, or completed-task counts. Lifecycle coverage counts any valid
  terminal. Token coverage counts only `usage_status: reported`.
- `reported_token_totals` are exact only for reported invocations. When token
  coverage is incomplete they are a reported-subset total, not the full-run
  cost. Proven invocation-scoped fields from partial records stay separate in
  `partial_known_token_lower_bounds`; ambiguous session-cumulative snapshots
  are excluded.
- Supported filters are `--run`, `--run-kind`, `--implementation-run`,
  `--gate-epoch`, `--pursue`, `--round`, `--stage`, `--role`, `--task`,
  `--attempt`, `--backend`, and `--model`. Filters select a view of the same
  file authority; they do not change projection or lifecycle records.
- Compact text reports the exact reported total, lifecycle/token coverage,
  any partial lower bound, the largest stage, and a next action when coverage
  is incomplete. Use `--json` for all fields and breakdowns.
- Historical legacy `token_usage` task summaries remain visible for
  compatibility, are labeled legacy/non-benchmark-counted, and never silently
  satisfy invocation coverage.

### `agentteam gc`

Cleans local AgentTeam storage for a project.

Use it when:

- Old runtime releases are accumulating under `work_root/releases`.
- Git-backed runtime releases are accumulating under the shared global release
  store.
- You want a cleanup entry point separate from update.
- You want to repair stale run state with `--stale-runs`.

Examples:

```bash
agentteam gc
agentteam gc --global-releases
agentteam gc --force
agentteam gc --keep-releases 2 --force
agentteam gc --global-releases --force
agentteam gc --stale-runs --force
agentteam gc --artifacts --json
agentteam gc --artifacts --artifact-limit 50 --json
agentteam gc --artifacts --delete-artifacts --force --json
```

Behavior:

- Without `--force`, reports dry-run cleanup metadata and does not delete releases.
- With `--force`, deletes eligible old releases through the release manager.
- Keeps the configured number of latest releases plus protected active or
  nonterminal-run releases.
- If `<work_root>/agentteam.db` is fresh, dry-run output also includes an
  `artifact_projection` summary: artifact count, bytes, artifact types,
  retention policy counts, token usage rows, and explanations for
  authoritative versus rebuildable artifacts.
- With `--artifacts`, includes an `artifact_retention_plan` section. It lists
  bounded rebuildable artifact candidates such as role/repo context files and
  reports why authoritative artifacts remain protected.
- `--artifact-limit` controls how many rebuildable candidate rows are included.
  It does not change counts, and it bounds which rebuildable candidates can be
  deleted in one guarded cleanup command.
- `--delete-artifacts` requires both `--artifacts` and `--force`. It deletes
  only listed candidates whose retention policy is `rebuildable` and whose
  size/hash validation status is `passed`.
- Authoritative artifacts are protected and are never deletion candidates:
  `events.jsonl`, reports, state snapshots, patches, frozen taskpacks, and
  integration evidence stay on disk.
- Retention plans validate rebuildable candidate files against the projection
  row before deletion. JSON includes `validation_status`,
  `validated_candidate_count`, `invalid_candidate_count`, per-candidate
  size/hash validation details, and `artifact_deletion` when deletion runs.
- After deleting rebuildable artifacts, run `agentteam db rebuild`; the existing
  projection still describes files that were intentionally removed.
- If the projection DB is missing or stale, the artifact retention plan reports
  `projection_warning: projection_db_unavailable` and
  `next_action: run agentteam db rebuild`.
- With `--global-releases`, also scans
  `~/.local/share/agentteam/runtime-releases/<source-key>/<release-id>/`.
  Global releases are protected when any known work root references them through
  `active.json`, `releases/refs/*.json`, or a nonterminal run pin.
- Global release deletion is explicit: `agentteam gc --global-releases` only
  explains protected and deletable releases; `--force` is required to delete
  orphaned global release roots.

## Phase 1 Invocation Accounting And Completion Gates

The Phase 1 accounting contract counts one actual provider launch attempt as
one invocation. An invocation ID is durable before provider launch; a retry
that launches the provider again receives another ID and represents another
real cost. Replaying the same immutable start or terminal record preserves its
IDs and counts once.

The schema and controller implementations are:

- [`model_invocation_started.schema.json`](../experiments/native_agentteam_runtime/schemas/model_invocation_started.schema.json)
- [`model_invocation_usage.schema.json`](../experiments/native_agentteam_runtime/schemas/model_invocation_usage.schema.json)
- [`model_invocation_live_smoke.schema.json`](../experiments/native_agentteam_runtime/schemas/model_invocation_live_smoke.schema.json)
- [`phase1_usage_finalization.schema.json`](../experiments/native_agentteam_runtime/schemas/phase1_usage_finalization.schema.json)
- [`post_backlog_gate_approval.schema.json`](../experiments/native_agentteam_runtime/schemas/post_backlog_gate_approval.schema.json)
- [`phase1_usage_acceptance.py`](../experiments/native_agentteam_runtime/m0_runtime/agentteam_runtime/phase1_usage_acceptance.py)
- [`phase1_usage_report.py`](../experiments/native_agentteam_runtime/m0_runtime/agentteam_runtime/phase1_usage_report.py)

### Token units and lifecycle states

Token fields are provider-reported token units. They are not bytes, elapsed
seconds, request counts, money, or prompt estimates:

- `input_tokens` is stored as reported. Do not subtract
  `cached_input_tokens`.
- `cached_input_tokens` is a diagnostic subset unless the provider contract
  says otherwise. Do not add it to `total_tokens`.
- `reasoning_tokens` is displayed separately. Do not add it to
  `output_tokens` or `total_tokens` when the provider already includes it.
- `total_tokens` is the normalized provider total. Preserve a reported value.
  For Codex `turn.completed` JSONL, which intentionally omits this field,
  derive it only as `input_tokens + output_tokens`; cached input is already
  included in input, and reasoning output is already included in output.
  Do not derive totals for provider formats whose component semantics are
  unknown.

An invocation lifecycle is `open` until one immutable terminal record exists,
then `terminal`. Terminal runtime outcomes are `completed`, `failed`,
`blocked`, `cancelled`, `timed_out`, `launch_failed`, `missing_result`,
`invalid_result`, or `recovered_orphan`. This outcome is independent of token
availability:

| `usage_status` | Meaning | Coverage effect |
| --- | --- | --- |
| `reported` | Provider usage is attributable to this invocation. | Counts for lifecycle and token coverage. |
| `partial` | Only bounded invocation-scoped fields are known. | Counts for lifecycle coverage; known fields may contribute only to the separate lower bound. |
| `unavailable` | The invocation terminalized without attributable usage; a bounded reason is retained. | Counts for lifecycle coverage, not token coverage. |
| `not_applicable` | The adapter was fixed as non-provider/non-applicable at start. | Excluded from both supported-invocation denominators. |

Open invocations count in both supported denominators but neither numerator.
They are reported separately and block verified completion and 100% coverage.
Legacy task-result summaries predate this lifecycle contract: they remain
diagnostic, are never interpreted as zero usage, and cannot pass a Phase 1
benchmark gate.

### Post-backlog repair

If a live or finalization gate exposes a candidate-code defect after baseline
sealing, create a distinct reviewed repair branch that descends from the
current `validated_code_sha`. Keep the prior integration and target branches
unchanged, then publish a new epoch only after rerunning the frozen suite:

```bash
agentteam gate repair-baseline \
  --project-root <source-checkout-with-agentteam-profile> \
  --run-dir <work-root>/runs/<optional-vN>/<implementation-run-id> \
  --expected-gate-epoch <current-epoch> \
  --repair-branch <reviewed-repair-branch> \
  --expected-repair-head <repair-commit-sha> \
  --authorize-revalidation
```

The command rejects symlinked or dirty worktrees, target divergence, a repair
that does not descend from the validated code, open controller invocations,
and failed frozen verification. It preserves the old epoch and publishes a new
epoch with both post-backlog gates pending.

Gate evidence schemas are commit-bound. Validation loads the root schema and
all referenced local schema documents from the epoch's validated Git commit;
an unresolved non-local `$ref` fails closed without a network request.

### Candidate live gate

The presence of these commands, deterministic tests, or worker prose is not
evidence that Phase 1 is complete. `P1-LIVE` requires one explicitly authorized
real provider call from the exact clean candidate integration worktree:

```bash
env PYTHONPATH=<candidate-worktree>/experiments/native_agentteam_runtime/m0_runtime \
python3 -m agentteam_runtime.phase1_usage_acceptance \
  --profile-project-root <source-checkout-with-agentteam-profile> \
  --candidate-project-root <clean-integration-worktree> \
  --implementation-run-id phase1-model-invocation-usage \
  --implementation-run-dir <work-root>/runs/<optional-vN>/phase1-model-invocation-usage \
  --gate-epoch <current-epoch> \
  --acceptance-series-id <phase1-run-id>-acceptance \
  --attempt-id <fresh-attempt-id> \
  --work-root <configured-project-work-root> \
  --expected-commit <verified-integration-sha> \
  --authorize-live-call
```

`--profile-project-root` is the checkout that owns
`.agentteam/profile.json`; `--candidate-project-root` is the clean integration
worktree under test. They must share one Git common directory, but the candidate
does not need its own `.agentteam`. `--work-root` must exactly equal the
profile's configured work root. `--implementation-run-dir` must identify the
immutable direct or `vN`-namespaced run below that work root and must agree with
`--implementation-run-id`. `PYTHONPATH` must resolve the controller
and Phase 1 modules from the candidate. Runtime output stays outside the
candidate source tree. `--timeout-seconds` is optional and must be from 1
through 900 seconds.

The controller derives
`<acceptance-run-id> = <acceptance-series-id>-<attempt-id>`. Only its atomically
published
`<work-root>/runs/<acceptance-run-id>/acceptance/model-invocation-live-smoke.v1.json`
with `controller_validation_status: passed` can pass `P1-LIVE`. A failed or
interrupted attempt remains cost-visible but requires a fresh attempt ID for
another real call.

### Report completion and final operator approval

After `P1-LIVE` passes, run the deterministic report/finalizer transaction
against the same current epoch, configured work root, selected passed
acceptance run, and clean candidate worktree:

```bash
env PYTHONPATH=<candidate-worktree>/experiments/native_agentteam_runtime/m0_runtime \
python3 -m agentteam_runtime.phase1_usage_report complete \
  --profile-project-root <source-checkout-with-agentteam-profile> \
  --candidate-project-root <clean-integration-worktree> \
  --implementation-run-id phase1-model-invocation-usage \
  --implementation-run-dir <work-root>/runs/<optional-vN>/phase1-model-invocation-usage \
  --gate-epoch <current-epoch> \
  --work-root <configured-project-work-root> \
  --acceptance-series-id <phase1-run-id>-acceptance \
  --run-id <selected-passed-acceptance-run-id> \
  --validated-code-sha <P1-LIVE-validated-sha>
```

The command accepts canonical deterministic evidence and the controller-owned
P1-LIVE artifact only. It creates or safely resumes one clean single-parent
report commit whose parent is `validated_code_sha` and whose diff contains
only
`experiments/native_agentteam_runtime/implementation_artifacts/reports/phase1-model-invocation-usage.md`
(created by the renderer) and
`experiments/native_agentteam_runtime/implementation_artifacts/native_runtime_roadmap.md`.
It then atomically publishes
`<work-root>/runs/<selected-passed-acceptance-run-id>/acceptance/phase1-usage-finalization.v1.json`.
The external artifact carries `final_report_sha` because the source report
cannot contain its own commit SHA. Successful finalization moves `P1-06E` only
to `awaiting_operator_review`; it does not merge, push, activate a release, or
approve the gate.

Review the exact report-only diff, finalization artifact, evidence bindings,
and current integration head. Compute the SHA-256 of the immutable
finalization artifact:

```bash
sha256sum <work-root>/runs/<selected-passed-acceptance-run-id>/acceptance/phase1-usage-finalization.v1.json
```

Then run the explicit digest- and head-bound operator action, substituting the
printed digest and the artifact's `final_report_sha`:

```bash
agentteam gate approve \
  --project-root <source-checkout-with-agentteam-profile> \
  --run-dir <work-root>/runs/phase1-model-invocation-usage \
  --gate P1-06E \
  --gate-epoch <current-epoch> \
  --expected-evidence-sha256 <finalization-artifact-sha256> \
  --expected-integration-head <final_report_sha> \
  --approve \
  --json
```

Phase 1 remains `live_validation_pending` before P1-LIVE, remains
`finalization_pending` until the external finalization artifact validates, and
remains `awaiting_operator_review` until the matching immutable approval passes.
Only current-epoch `P1-LIVE: passed` and `P1-06E: passed` permit the normal
integration path; source merge, push, and release activation are still
separate operator actions.

## Run Lifecycle

### `agentteam start`

Authors a taskpack from a human goal, freezes it, and runs it.

Use it when:

- You want AgentTeam to turn a goal into bounded work and execute it.
- You are starting a new independent task for the current project.

Examples:

```bash
agentteam start
agentteam start --goal "read this competition repository and optimize algorithm accuracy and latency"
agentteam start --goal "profile algorithm latency by module" --taskpack-id algo-module-latency-profile
agentteam start --goal "optimize this repo" --json
```

Important options:

- `--goal`: human-readable goal. If omitted, the CLI prompts for it.
- `--taskpack-id`: stable taskpack/run id slug.
- `--author-runtime`: override profile author runtime.
- `--runtime`: override profile worker runtime.
- `--max-inflight`: maximum daemon inflight attempts.
- `--max-attempts`: maximum attempts per task.
- `--commit-verified-integration`: commit integration worktree changes after verification passes.
- `--notification-project` and Feishu env options: override notification config.

Output:

- Text mode prints a compact completion summary.
- JSON mode prints the full execution result.
- Run details are stored under `work_root/runs/<taskpack-id>`.

### `agentteam next`

Creates and runs a follow-up taskpack from a previous run.

Use it when:

- A completed run produced useful context and you want to continue from it.
- You want to assign a new goal while preserving source run context.

Examples:

```bash
agentteam next --from-taskpack algo-module-latency-profile --goal "optimize the slowest module found in the report"
agentteam next --goal "continue from the latest run and propose the next safe optimization"
agentteam next --from-run-dir ~/.local/share/agentteam/verisilicon/runs/algo-module-latency-profile --json
```

Notes:

- If `--from-taskpack` and `--from-run-dir` are omitted, it uses the latest run.
- The follow-up author sees the previous report/context and should produce a new
  taskpack rather than mutating the old one.
- Completion reports may include a `follow_up_recommendation` with an
  `agentteam next --from-taskpack ... --goal ...` command. Treat it as an
  operator-facing suggestion, not an automatic start.

### `agentteam queue`

Inspects the suggested follow-up queue for a completed run.

Use it when:

- A run or pursue loop completed and you want to see the next bounded task
  before launching another worker.
- You want a compact `agentteam next ...` command derived from the latest report
  and goal memory.

Examples:

```bash
agentteam queue show --taskpack <taskpack-id>
agentteam queue show --taskpack <taskpack-id> --json
agentteam queue next --taskpack <taskpack-id>
agentteam queue next --run-dir ~/.local/share/agentteam/verisilicon/runs/<taskpack-id>
```

Notes:

- `queue show` and `queue next` are read-only. They do not draft a taskpack,
  start workers, merge code, or mutate run artifacts.
- When `--run-dir` is supplied, the run directory determines the work root.
  This lets you inspect historical runs from outside the original project
  directory. If the current project has a profile, AgentTeam keeps profile
  metadata such as the project key but does not use that profile's work root.
- Queue items are built from structured report `next_steps`,
  `follow_up_recommendation`, and long-goal `goal_memory.follow_up_queue` when
  available.
- `agentteam pursue` consumes the same queue summary between rounds. The queue
  command is the read-only way to inspect what the pursue loop would use next.
- `queue next` prints the next suggested goal and command plus the selected
  item's provenance and readiness: source kind, source taskpack, source report,
  `selected_readiness`, evidence blockers when present, and the structured
  verification line that should guide the next task. Run the printed
  `agentteam next --from-taskpack ... --goal ...` command when you want to
  launch the next taskpack.
- If the queue contains only operator-review or process-maintenance items,
  `queue_status` is `no_auto_dispatchable_items`, `next_goal` and
  `next_command` are omitted, and the output includes an `operator_hint`
  instead of fabricating a worker task.
- JSON output includes the same selected item as `selected_item`; it is derived
  from existing report or goal-memory fields and does not mutate the run.

### `agentteam pursue`

Runs a bounded long-goal loop across ordinary taskpacks.

Use it when:

- You want AgentTeam to keep working through `start` and follow-up rounds within
  an explicit budget.
- You want the runtime to stop automatically at operator gates instead of asking
  you to launch each safe round manually.

Examples:

```bash
agentteam pursue --goal "持续优化这个比赛仓库的准确率和延迟" --max-rounds 3
agentteam pursue --goal "持续优化这个比赛仓库的准确率和延迟" --max-rounds 3 --json
agentteam pursue --goal "continue optimization" --max-rounds 2 --allow-review-gate-follow-up
agentteam pursue --resume --taskpack-id <pursue-id>
```

Notes:

- Each round is still a normal taskpack/run with normal reports and artifacts.
- The default stop policy halts at manual gates, permission requests, blockers,
  failed runs, and integration/source review gates.
- `--allow-review-gate-follow-up` lets the loop author another follow-up from
  the previous report, but it still does not merge source changes or bypass
  operator review.
- Between successful rounds, `pursue` builds the same `follow_up_queue.v1`
  summary used by `agentteam queue`, records the compact queue selection in the
  pursue recap, and uses the selected `next_goal` for the next round.
- `--max-rounds` is a hard budget. The command never runs indefinitely.
  When the loop stops because the budget is reached, the next action points to
  `agentteam queue next --taskpack <latest>` so you can inspect the next
  bounded continuation before launching more work.
- A graceful `agentteam stop` ends the current frozen run and lets the parent
  `pursue` process write a durable recap. Resume in two steps: run the printed
  `agentteam continue --run-dir <latest-run>` command to settle that run, then
  run the printed `agentteam pursue --resume --taskpack-id <pursue-id>` command.
  The second command validates the recap, goal memory, completed round cursor,
  and run paths, then starts only the next round. It does not repeat completed
  rounds. `--max-rounds` remains the original total-round budget; an explicit
  mismatched value is rejected instead of silently changing the frozen limit.

#### Review Gate Sequence

When `agentteam pursue` stops with `review_gate_required`, treat the source
branch as unchanged until you explicitly accept the result. Use this sequence:

```bash
agentteam report --taskpack <taskpack-id>
agentteam paths --taskpack <taskpack-id>
git -C <integration-baseline-worktree> diff --stat <base-head>..<baseline-head>
agentteam integrate --taskpack <taskpack-id>
agentteam next --from-taskpack <taskpack-id> --goal "<accepted follow-up goal>"
```

The first three commands are read-only inspection steps: review the final report,
locate the integration baseline, and inspect the diff without merging into the
target branch. Run `agentteam integrate` only after accepting the report and
diff. After integration, use `agentteam next` or `agentteam pursue` only if more
work is still desired. Older run artifacts that do not include `base_sha` may
show a fallback diff command using `<baseline-head>..HEAD`.

For AgentTeam-as-target work, the review gate is mandatory: workers may prepare
patches, reports, evidence, and integration baselines, but source merge, push,
and release activation remain operator decisions.

### AgentTeam-As-Target Work

AgentTeam can be the target repository for ordinary implementation work. Use the
same `start` and `next` commands with a functional or semantic goal; there is no
dedicated `self-improve` command.

When the target repository is AgentTeam itself, generated taskpacks and reports
must keep source merge, push, and release activation under operator review. The
worker may produce patches, evidence, and verification results, but the operator
reviews before integrating those changes into the source branch.

### `agentteam feedback`

Creates or lists semantic feedback proposal artifacts.

Use it when:

- Implementation evidence shows that a semantic architecture, design, or SOP
  document may need clarification.
- You want to record the evidence without letting an implementation worker edit
  authority documents directly.

Examples:

```bash
agentteam feedback propose --taskpack <taskpack-id> \
  --proposal-id design-gap-1 \
  --target-artifact design/system.md \
  --summary "实现证据显示系统边界需要补充" \
  --rationale "worker 在实现阶段发现 review gate 归属不清"
agentteam feedback list
agentteam feedback list --json
```

Notes:

- Proposals are written under `<work_root>/semantic_feedback/`.
- Proposal status starts as `pending_review`.
- Proposal artifacts include source taskpack/report paths, target artifacts,
  summary, rationale, and an explicit authority boundary.
- The command does not modify design authority documents, roadmap files,
  source code, taskpacks, or run reports.

### `agentteam continue`

Continues an existing frozen taskpack run.

Use it when:

- A previous `start` or `run` stopped before fully finishing.
- You want to resume an existing taskpack instead of authoring a new one.

Examples:

```bash
agentteam continue --taskpack <taskpack-id>
agentteam continue --run-dir <run-dir>
agentteam continue --taskpack <taskpack-id> --json
```

Notes:

- `continue` does not create a new taskpack.
- It uses the selected run directory and existing frozen taskpack state.
- For a gracefully stopped run, wait until the occupied terminal reports the
  stopped result, then run `continue`. The command consumes the active stop
  request before starting replacement workers; it retains the original stop
  record and adds the continue timestamp instead of deleting the evidence.
- A stopped scheduler can continue both during an interrupted attempt and
  between tasks when no inflight attempt exists.

### `agentteam stop`

Stops or repairs an existing run safely.

Use it when:

- A run is occupying a terminal and you want it to stop gracefully.
- A taskpack authoring process is still active.
- Status shows stale running state but the registered process is gone.

Examples:

```bash
agentteam stop
agentteam stop --taskpack <taskpack-id>
agentteam stop --authoring
agentteam stop --stale
agentteam stop --force
```

Behavior:

- Runtime stop signals registered worker PIDs and owned descendants.
- `--authoring` stops the latest live Codex taskpack author recorded under
  `work_root/drafts/.<taskpack-id>-author/author_state.json`.
- `--stale` repairs stale state without terminating live processes.
- `--force` sends SIGKILL if registered PIDs do not exit after the grace period.

### `agentteam status`

Shows the latest run state.

Use it when:

- You need to know whether AgentTeam is running, idle, blocked, or waiting.
- You need the latest run id, run directory, worker counts, liveness, integration
  state, token usage, manual gates, or permission requests.

Examples:

```bash
agentteam status
agentteam status --run-dir <run-dir>
agentteam status --json
```

When `--run-dir` is supplied, `status` can summarize that run even if the
current directory has no `.agentteam/profile.json`. If a project profile is
available, its project key is retained, but the run directory still determines
the work root used for projection DB checks and related artifacts.

Text output includes:

- `overall_status`
- `run_status`
- `liveness`
- task counts
- integration blocked count
- integration baseline branch/head
- token usage when available
- inflight/manual gate/permission request counts
- waiting permission request details, including request id, capability, reason,
  and `agentteam permissions approve/deny` commands when applicable
- worker summary
- run directory

When `<work_root>/agentteam.db` exists and is fresh, status output may replay
events from the projection database and reports `projection_source: db`. Live
process/liveness, worker registry, and scheduler state are still read from
files so current execution state stays accurate. If the projection is missing,
stale, corrupt, or unreadable, status falls back to `events.jsonl` and reports
`projection_source` set to `files`, `projection_warning` set to
`projection_db_unavailable`, and `next_action` set to
`run agentteam db rebuild`.

For completed pursue loops, `status` recomputes the latest follow-up queue
before prioritizing a saved `agentteam queue next` action. If the refreshed
queue has no auto-dispatchable item, status falls back to integration-baseline
review or report guidance. The raw pursue action is still shown as
`pursue_next_action`, marked `(superseded by next_action)` when it is no longer
the recommended operator action.

### `agentteam explain-status`

Turns status into a short natural-language explanation and next action.

Use it when:

- `status` is technically correct but you want to know what it means.
- You want a compact operator-facing answer such as "paused for permission" or
  "idle; review the report or start a follow-up."

Examples:

```bash
agentteam explain-status
agentteam explain-status --taskpack <taskpack-id>
agentteam explain-status --json
```

### `agentteam watch`

Prints compact progress lines while a run is active.

Use it when:

- You want a lightweight terminal view of state changes.
- You do not want full worker logs.

Examples:

```bash
agentteam watch
agentteam watch --max-lines 20
agentteam watch --interval 5
agentteam watch --json-lines
```

Notes:

- `watch` is read-only.
- It stops when the run reaches a terminal or idle state.

### `agentteam logs`

Tails compact event records from `events.jsonl`.

Use it when:

- You want recent runtime events without reading full files.
- You need to inspect why the state changed.

Examples:

```bash
agentteam logs
agentteam logs --taskpack <taskpack-id> --lines 10
agentteam logs --run-dir <run-dir> --json
```

When `--run-dir` is supplied, `logs` follows the same profileless run-directory
resolution as `status`.

Text output shows the run id, returned event count, run directory, and compact
event lines.

When `<work_root>/agentteam.db` exists and is fresh, logs may read events from
the projection database and reports `projection_source: db`. If the projection
is missing, stale, corrupt, or unreadable, the command falls back to
`events.jsonl` and reports `projection_source` set to `files`,
`projection_warning` set to `projection_db_unavailable`, and `next_action` set
to `run agentteam db rebuild`.

### `agentteam report`

Renders a human-readable run completion report.

Use it when:

- A run completed or became blocked and you need to know what changed.
- You need the natural-language work summary, verification status, integration
  status, merge recommendation, token usage, and next steps.
- You want a Chinese operator-facing digest that says what changed, which files
  changed, what was verified, measured results if reported, merge guidance, and
  suggested follow-up.

Examples:

```bash
agentteam report
agentteam report --taskpack <taskpack-id>
agentteam report --run-dir <run-dir>
agentteam report --json
```

When `--run-dir` is supplied, `report` follows the same profileless
run-directory resolution as `status`.

Side effects:

- Writes report artifacts under the run's report/artifact area.
- Does not change the target repository.

When `<work_root>/agentteam.db` exists and is fresh, JSON output includes
projected run/report metadata such as the indexed `report_path` and marks the
projection source as `db`. Report content is still generated from authoritative
run files. If the projection is missing, stale, corrupt, or unreadable, JSON
output marks the projection source as `files`, includes the projection warning,
and suggests `agentteam db rebuild`.

Completion summaries include:

- `chinese_operator_brief`: compact Chinese scan summary.
- `operator_digest`: deterministic Chinese work report built only from
  structured fields. Multi-task runs aggregate unique task-level changes,
  changed files, verification evidence, measured results, merge guidance, and
  next steps into bounded Chinese lines instead of showing only the first task.
- `changed_files_note`: when every task explicitly reports `changed_files: []`
  and declares itself as a no-code investigation, audit, review, or planning
  task, the summary records that no source files changed instead of treating
  the empty change list as an evidence gap. Missing `changed_files` fields are
  still reported as evidence gaps.
- `Token usage`: `reported` means AgentTeam parsed real usage from the runtime
  result. Report JSON includes `usage_source`/`usage_sources` such as
  `codex_jsonl`, `runtime_result`, or `mixed`. `unavailable` means a runtime
  attempt existed but the worker/runtime adapter did not report token usage;
  report JSON includes `unavailable_reason`, currently
  `missing_runtime_token_usage`. `not applicable` means the message is
  diagnostic or manual and is not tied to an AgentTeam run.
- `follow_up_recommendation`: suggested `integrate`, `next`, or blocker-review
  action with command text when the structured report supports it.
- `review_gate`: concise review-gate guidance when accepted changes are waiting
  in an integration baseline. It includes the integration branch, baseline head,
  integration worktree, read-only report/paths/diff commands, and the explicit
  `agentteam integrate` acceptance command.

### `agentteam paths`

Shows the important local paths for a project or run.

Use it when:

- You need to locate `work_root`, drafts, frozen taskpacks, runs, artifacts, or
  the integration baseline worktree.
- You want the read-only report, paths, and diff commands for a run waiting at
  the review gate before deciding whether to integrate.

Examples:

```bash
agentteam paths
agentteam paths --taskpack <taskpack-id>
agentteam paths --json
```

Text output includes `review_report`, `review_paths`, and `review_diff` when an
integration baseline exists. These are inspection commands only. It also prints
`review_integrate` as the explicit acceptance command; do not run it until the
report and diff have been reviewed. JSON output keeps the same split in
`read_only_review_commands` and `accept_command`, while `review_commands`
contains the complete command set for compact clients.

## Result Integration

### `agentteam integrate`

Fast-forwards a verified integration baseline into the current target repository
branch.

Use it when:

- A run has completed and produced accepted changes in its integration baseline.
- You reviewed the report and want to bring the result into the project branch.

Examples:

```bash
agentteam integrate --taskpack <taskpack-id>
agentteam integrate --taskpack <taskpack-id> --rebase
agentteam integrate --taskpack <taskpack-id> --record-only
agentteam integrate --run-dir <run-dir> --json
```

Requirements:

- The target repository must be clean for merge/rebase integration.
- The selected run must be idle or completed.
- The integration baseline branch must exist.

Behavior:

- Without `--rebase`, only a fast-forward merge is allowed.
- With `--rebase`, AgentTeam rebases the integration baseline onto current
  target `HEAD`, then fast-forwards if the rebase succeeds.
- With `--record-only`, AgentTeam does not merge or rebase. It records the
  baseline as `acknowledged` in the run state so `status` stops recommending
  the same integration review after the operator has handled it manually.
- On conflict, it aborts the rebase, reports conflicted files, and leaves the
  target repository unchanged.

## Notification

### `agentteam notify test`

Sends or dry-runs one diagnostic Feishu notification.

Use it when:

- You just configured Feishu.
- You want to confirm the webhook env var is readable and delivery works.

Examples:

```bash
agentteam notify test
agentteam notify test --dry-run --json
agentteam notify test --message "AgentTeam notification check"
```

### `agentteam notify diagnose`

Checks Feishu notification delivery variants without exposing webhook secrets.

Use it when:

- `notify test` or a run-completed notification fails.
- You want to compare the normal rich text payload with the concise text
  fallback payload.
- You want a dry-run summary of payload construction before sending anything.

Examples:

```bash
agentteam notify diagnose --dry-run --json
agentteam notify diagnose --message "AgentTeam delivery diagnosis"
```

The command prints the webhook env var name, whether the env value is present,
signing status, and one row each for `rich_text` and `concise_text`. It does
not print the webhook URL, hook token, or signing secret.

### `agentteam notify run-completed`

Sends or resends a completion summary for an existing run.

Use it when:

- A run completed but Feishu did not receive the message.
- You want to send the report summary without rerunning the task.
- You want the same bounded Chinese multi-task operator digest that
  `agentteam report` renders, without reading the full terminal log.
- You want completion notifications to include worker diagnostics, including
  pool diagnostic status, diagnostic-state counts, and notable stale or failed
  workers when the run recorded them.

Examples:

```bash
agentteam notify run-completed --taskpack <taskpack-id>
agentteam notify run-completed --run-dir <run-dir> --dry-run --json
```

## Operator Intervention

### `agentteam resume`

Interactively answers waiting manual gates.

Use it when:

- `status` says `manual_gate_required`.
- A worker or scheduler needs operator input before continuing.

Examples:

```bash
agentteam resume --run-dir <run-dir> --interactive
agentteam resume --run-dir <run-dir> --list
```

Interactive commands include `/gates`, `/task`, `/why`, `/events`,
`/context`, `/answer <text>`, and `/help`.

### `agentteam answer`

Answers one manual gate directly by question id.

Use it when:

- You already know the exact `question_id` and answer.

Example:

```bash
agentteam answer --run-dir <run-dir> --question-id <id> --answer "Use option A."
```

### `agentteam permissions`

Lists, approves, or denies runtime permission requests.

Use it when:

- A worker hit a sandbox or permission boundary and the runtime paused.
- You need to approve a bounded retry or explicitly deny the request.

Examples:

```bash
agentteam permissions list --run-dir <run-dir>
agentteam permissions approve --run-dir <run-dir> --request-id <id> --reason "Allow benchmark command."
agentteam permissions deny --run-dir <run-dir> --request-id <id> --reason "Outside task scope."
```

Subcommands:

- `list`: show waiting permission requests.
- `approve`: record approval and allow the runtime to continue.
- `deny`: record denial and keep the task blocked.

### `agentteam chat`

Builds a read-only diagnostic context for discussing a run, optionally launching
Codex interactively.

Use it when:

- You want to discuss why a run failed or what a patch did.
- You need context for integration failures, permission issues, or patch review.

Examples:

```bash
agentteam chat --taskpack <taskpack-id>
agentteam chat --run-dir <run-dir> --topic integration-failure
agentteam chat --run-dir <run-dir> --interactive
```

Notes:

- By default, it prints the diagnostic context and does not launch a model.
- `--interactive` starts Codex with the same read-only context.

## Taskpack Management

### `agentteam taskpack new`

Creates an explicit operator-authored taskpack from profile defaults.

Use it when:

- You already know the task and do not need Codex authoring.
- You want tighter control over read/write scope and verification.

Examples:

```bash
agentteam taskpack new --goal "profile algorithm latency by module" --write-scope output/current/
agentteam taskpack new --goal "profile algorithm latency by module" --read-scope . --write-scope output/current/ --freeze
agentteam taskpack new --goal "run benchmark sweep" --verification-command-json '["python3", "tools/check.py"]' --freeze
```

Important options:

- `--read-scope`: repository-relative scope the worker may inspect. Repeatable.
- `--write-scope`: repository-relative scope the worker may modify. Repeatable.
- `--verification-command-json`: verification command for the taskpack.
- `--allow-merge`: set `policy.allow_merge`.
- `--freeze`: freeze immediately after validation.

### `agentteam taskpack draft`

Drafts a taskpack from a goal without running it.

Use it when:

- You want to inspect or validate a Codex-authored taskpack before freezing.
- You want Codex authoring to turn a roadmap-derived follow-up goal into a
  bounded taskpack with evidence paths, non-goals, success metrics or an
  explicit no-metric-delta rationale, verification guidance, and review-gate
  constraints.
- Codex authoring uses a direct artifact-production prompt: it asks the model
  to write the five required files before optional exploration and avoid
  external planning workflows. Timeout results include required-file counts,
  missing files, largest output stream, and a compact next action.
- Non-timeout Codex author failures also report compact required-file
  diagnostics and the `author_result.json` / `author_state.json` paths instead
  of printing raw model output.
- Codex authoring writes `required_file_templates.json` under the author
  context directory and points the prompt at it. The bundle is a scaffold for
  the five required files; it is not placed in the taskpack directory and does
  not make an empty draft valid.
- Author stdout/stderr are spooled to `author_stdout.log` and
  `author_stderr.log` in the author context directory. `author_result.json` and
  `author_state.json` keep paths, byte counts, and bounded excerpts instead of
  embedding full raw streams.
- If Codex times out after writing all five required files, AgentTeam attempts
  a safe salvage: it canonicalizes the draft, applies the verification profile,
  and accepts the draft only when `validate_taskpack` passes. Accepted salvages
  are recorded as `accepted_after_timeout` in `author_result.json` and
  `author_state.json`.

Example:

```bash
agentteam taskpack draft --project-root . --goal "optimize parser latency" --draft-root /tmp/parser-taskpack --author-runtime codex
```

### `agentteam taskpack validate`

Validates a draft or frozen taskpack directory.

Example:

```bash
agentteam taskpack validate /path/to/taskpack
```

### `agentteam taskpack freeze`

Freezes an accepted draft taskpack into a frozen taskpack directory. The
operator must state the trusted authoring route; freeze rejects a draft whose
reported provenance differs.

Example:

```bash
agentteam taskpack freeze /path/to/draft \
  --frozen-root ~/.local/share/agentteam/project/frozen \
  --expected-authoring-mode direct_draft
```

Valid modes are `direct_draft`, `deterministic_skeleton`,
`semantic_materialized`, `blueprint_materialized`, and `legacy_direct`.
Blueprint materialization with `--freeze` supplies its mode automatically.

### `agentteam taskpack materialize`

Converts either a deterministic semantic skeleton or a tracked
`agentteam_taskpack_blueprint.v1` document into an executable taskpack.

Use it when:

- A mechanical skeleton preserved deterministic context, but marked
  `semantic_authoring_required`.
- A semantic author has filled in the concrete objective, goal alignment,
  read/write scopes, deliverables, verification command, and evidence paths.
- An approved tracked blueprint already declares every executable task,
  dependency, scope, role, verification command, and policy field.
- You want the resulting taskpack to enter the normal freeze/run path.

Example semantic file:

```json
{
  "objective": "Implement the bounded parser cache fix described by the source report.",
  "goal_alignment": "Uses source_report_path evidence to select one bounded implementation change.",
  "read_scope": ["src/", "tests/"],
  "write_scope": ["src/parser.py", "tests/test_parser.py"],
  "work_type": "code_implementation",
  "required_deliverables": [
    "implemented_changes_or_no_safe_change_rationale",
    "verification_summary",
    "recommended_next_implementation_tasks"
  ],
  "verification_command": ["python3", "-m", "unittest", "discover"],
  "evidence_paths": ["/path/to/source/report.md"]
}
```

Example:

```bash
agentteam taskpack materialize /path/to/skeleton \
  --semantic-json-file semantic.json \
  --output-root ~/.local/share/agentteam/project/drafts \
  --taskpack-id parser-cache-fix \
  --freeze \
  --frozen-root ~/.local/share/agentteam/project/frozen
```

Blueprint dry-run example:

```bash
agentteam taskpack materialize \
  --blueprint-file experiments/native_agentteam_runtime/implementation_artifacts/plans/example.blueprint.json \
  --project-root . \
  --output-root ~/.local/share/agentteam/project/drafts \
  --dry-run \
  --json
```

Blueprint retained-and-frozen example:

```bash
agentteam taskpack materialize \
  --blueprint-file plans/example.blueprint.json \
  --output-root ~/.local/share/agentteam/project/drafts \
  --freeze \
  --frozen-root ~/.local/share/agentteam/project/frozen
```

Notes:

- Exactly one of `--semantic-json`, `--semantic-json-file`, or
  `--blueprint-file` is required.
- The positional `skeleton_taskpack_dir` is required for semantic JSON sources
  and must be omitted with `--blueprint-file`.
- `--project-root` applies to blueprint materialization and defaults to the
  current directory. The blueprint must be tracked inside that Git repository.
- In blueprint mode, `--taskpack-id` may be omitted. If supplied, it must
  equal the approved blueprint's declared taskpack ID; materialization cannot
  rename it.
- `--dry-run` and `--freeze` are mutually exclusive. Blueprint dry-run
  validates and generates in memory, reports `freeze_eligible: false`, and
  leaves no draft, materialization manifest, or frozen package.
- Retained blueprint drafts and frozen packages require a valid approval
  record. When the blueprint requires runtime release binding, the current
  active release ID and release `source_commit` must match that record using
  the repository's declared Git object format.
- Compact text reports the taskpack ID, task and dependency-edge counts,
  validation status, blueprint SHA-256, manifest path, draft path, and frozen
  path when present. `--json` returns those values as fields, the exact
  materialization `manifest`, and a structured `paths` object.
- `validate` and `freeze` can accept a semantic skeleton as an authoring
  artifact, but `run`, `continue`, `start`, and `next` will reject it before
  launch while `semantic_authoring_required` is present.
- Materialization clears the semantic blocker only after the required semantic
  fields are supplied and the resulting taskpack validates.

### `agentteam taskpack list`

Lists frozen taskpacks for a project, including liveness-aware run status.

Examples:

```bash
agentteam taskpack list
agentteam taskpack list --json
```

When `<work_root>/agentteam.db` exists and `agentteam db check` would pass,
JSON and text output may read frozen taskpack rows from the projection database
and reports `projection_source: db`. Run liveness is still checked from live
run files so stale/running state remains accurate. If the projection is
missing, stale, corrupt, or unreadable, the command falls back to file scanning
and reports `projection_source` set to `files`, `projection_warning` set to
`projection_db_unavailable`, and `next_action` set to
`run agentteam db rebuild`.

### `agentteam taskpack delete`

Deletes draft/frozen taskpack files, and optionally the run directory.

Examples:

```bash
agentteam taskpack delete --taskpack <id> --dry-run
agentteam taskpack delete --taskpack <id> --force
agentteam taskpack delete --taskpack <id> --delete-run --force
```

Safety rules:

- `--force` is required for actual deletion.
- If a run directory exists, deletion requires both `--delete-run` and `--force`.
- Use `--dry-run` first when unsure.

## Low-Level Runtime Commands

### `agentteam submit`

Lower-level command that drafts, freezes, and runs in one flow.

Use it for:

- Scripted flows.
- Debugging the combined draft/freeze/run pipeline.

Example:

```bash
agentteam submit --interactive
```

Most users should prefer `agentteam start`.

### `agentteam run`

Runs an already frozen taskpack directory.

Use it for:

- Runtime debugging.
- Running a frozen taskpack produced by another command.

Example:

```bash
agentteam run <frozen-taskpack-dir> --run-root <runs-dir>
agentteam run <frozen-taskpack-dir> --run-root <runs-dir> --json
```

Most users should prefer `agentteam start` or `agentteam continue`.

## Practical Recipes

### Initialize A New Project

```bash
cd /path/to/project
agentteam init --interactive
agentteam doctor
```

### Start An Optimization Task

```bash
agentteam start --goal "read this repository and optimize algorithm accuracy and latency"
agentteam status
agentteam report
```

### See Whether A Run Is Still Working

```bash
agentteam status
agentteam explain-status
agentteam logs --lines 10
```

### Stop A Run Without Killing Random Processes

```bash
agentteam stop --taskpack <taskpack-id>
agentteam status
```

### Recover From A Missed Completion Notification

```bash
agentteam report --taskpack <taskpack-id>
agentteam notify run-completed --taskpack <taskpack-id>
```

### Merge Verified Work Back To The Target Repository

```bash
git status --short
agentteam report --taskpack <taskpack-id>
agentteam integrate --taskpack <taskpack-id>
```

If the target branch moved after the run:

```bash
agentteam integrate --taskpack <taskpack-id> --rebase
```

### Continue From A Completed Run

```bash
agentteam next --from-taskpack <taskpack-id> --goal "continue with the next safe optimization from the report"
```

### Clean Old Runtime Releases

```bash
agentteam update --status
agentteam gc
agentteam gc --global-releases
agentteam gc --force
agentteam gc --global-releases --force
```
