# Native AgentTeam Runtime Experiment

Status: isolated experiment, not current SOP authority.

This directory explores a native AgentTeam runtime where role agents are
long-lived actors managed by AgentTeam, not temporary Codex subagents.

The experiment keeps the current `design/` SOP stable. If this runtime model
works, its results can later be promoted into the design documents through the
normal artifact update path.

Research claims, prior-work boundaries, capability evidence, missing
experimental infrastructure, and continue/narrow/stop criteria are maintained
in the operator-approved research-positioning authority:

- [`research/agentteam_research_positioning.md`](research/agentteam_research_positioning.md)

That document does not replace the runtime semantic contract or authorize
implementation, merge, release, or semantic-authority changes.

The first implementation milestone under that authority and its execution
inputs are specified in:

- [`implementation_artifacts/plans/2026-07-23-phase1-model-invocation-usage.md`](implementation_artifacts/plans/2026-07-23-phase1-model-invocation-usage.md)
- [`implementation_artifacts/plans/2026-07-23-phase1-model-invocation-usage.blueprint.json`](implementation_artifacts/plans/2026-07-23-phase1-model-invocation-usage.blueprint.json)
- [`implementation_artifacts/plans/2026-07-24-phase1-execution-preflight.md`](implementation_artifacts/plans/2026-07-24-phase1-execution-preflight.md)

The first post-D5 unfinished-work contract is:

- [`implementation_artifacts/plans/2026-08-06-phase3-decision-bound-benchmark-readiness.md`](implementation_artifacts/plans/2026-08-06-phase3-decision-bound-benchmark-readiness.md)
- [`implementation_artifacts/plans/2026-08-06-phase3-decision-bound-benchmark-readiness.blueprint.json`](implementation_artifacts/plans/2026-08-06-phase3-decision-bound-benchmark-readiness.blueprint.json)
- [`implementation_artifacts/plans/2026-08-10-phase3b-live-pilot-preparation.md`](implementation_artifacts/plans/2026-08-10-phase3b-live-pilot-preparation.md)

The Phase 1 invocation-accounting and post-backlog controller surfaces are
implemented in the candidate runtime. Their presence is not Phase 1 completion
evidence: the current gate epoch still requires a controller-validated
`P1-LIVE` artifact, the external `P1-06E` finalization artifact, and a matching
immutable operator approval before integration may be recommended.
Phase 1 crash recovery is deliberately scoped to the current local Linux host
and requires pidfd plus a lingering systemd user transient-service authority.

## Goal

Validate this model:

```text
long-lived role agent
  = stable identity
  + durable state
  + mailbox
  + event subscriptions
  + runtime adapter
```

Codex remains useful as a runtime backend for model calls, tools, MCP, sandbox,
and command execution. It should not define AgentTeam's long-term agent
lifecycle.

## Non-Goals

- Do not replace the current autonomous implementation SOP.
- Do not depend on Codex `spawn_agent` as the primary long-lived agent model.
- Do not implement distributed execution in M0.
- Do not let role agents write central authority artifacts directly.
- Do not treat natural-language agent output as validated result state.

## Directory Layout

```text
experiments/native_agentteam_runtime/
  README.md
  runtime_model.md
  m0_experiment_plan.md
  m0_runtime/
    agentteam_runtime/
      agentteam.py
      profile.py
      taskpack.py
      taskpack_author.py
  schemas/
    agent_pool.schema.json
    agent_state.schema.json
    mailbox_message.schema.json
    event.schema.json
  fixtures/
    sample_agent_pool.json
    sample_backlog.json
    sample_mailbox_message.json
    sample_events.jsonl
```

## M0 Scope

M0 validates the scheduling model with files only:

- a scheduler loop can read agent state, backlog, and events;
- role agents can be represented by durable `agent_state` records;
- mailbox messages can wake role agents without relying on chat context;
- events can reconstruct what happened;
- a Codex runtime adapter can be selected by runtime profile;
- a taskpack can be drafted, validated, frozen, and launched through the
  existing Python runtime CLI.

The current implementation is still an experiment, but it now has a thin
repository launcher at the repo root:

```bash
./agentteam --help
```

For repeated local use, install a user-level command:

```bash
./scripts/install-local.sh
export PATH="$HOME/.local/bin:$PATH"
```

The installer copies a stable launcher to `~/.local/bin/agentteam` and records
the development checkout path in `~/.local/share/agentteam/launcher.json`. For
projects with an active versioned release, the launcher reads the project
profile and loads that release runtime before falling back to the development
checkout. It does not write project profiles or secrets.

## Taskpack Authoring Flow

The taskpack path turns a target repository plus a human goal into runtime
artifacts that the scheduler can consume.

For the normal operator path, run AgentTeam from the target project. The first
run creates a project-local `.agentteam/profile.json`; later runs reuse it:

```bash
cd /path/to/repo
agentteam init --interactive
agentteam update --from-git /home/liuql/projects/agentteam --ref native-runtime-m0
agentteam update --status
agentteam notify test
agentteam start
```

`init` and `update` default to concise human-readable text. Pass `--json` only
when another tool needs the full structured payload.

The profile belongs to the target project, not this AgentTeam framework
repository. It stores non-secret defaults such as `work_root`,
`author_runtime`, `default_runtime`, and Feishu environment variable names.
Runtime artifacts are written under the configured `work_root`, typically
`~/.local/share/agentteam/<project-key>/`.
If Feishu is configured, `agentteam notify test` sends one diagnostic
`run_completed` message through the same project webhook. Use
`agentteam notify test --dry-run --json` to validate the selected environment
variable names without sending. If a completed run missed its message, resend
the real completion summary from existing run artifacts:

```bash
agentteam notify run-completed --taskpack <taskpack-id>
```

If the operator already knows the task shape and scopes, use `taskpack new` to
create a taskpack without invoking Codex authoring:

```bash
agentteam taskpack new \
  --goal "profile algorithm latency by module" \
  --write-scope output/current/ \
  --verification-command-json '["python3", "-m", "unittest", "discover"]' \
  --freeze
```

This command uses the current project profile, writes under `work_root/drafts`,
validates the taskpack, and optionally freezes it under `work_root/frozen`.

Taskpack authoring classifies broad goals before execution. Optimization goals
such as "optimize this repository" or "优化比赛代码" become
`goal_kind: optimization` taskpacks and must include at least one code-facing
`code_implementation` or `code_investigation` backlog item. The required
deliverables force a baseline/current-behavior note, candidate matrix, evidence
paths, implementation-or-no-safe-change rationale, metric delta or
no-safe-change evidence, verification summary, and recommended next
implementation tasks. A docs-only taskpack is rejected unless the original goal
is explicitly an audit.

For a scripted local smoke run without installing the command, use the launcher
directly:

```bash
./agentteam init \
  --project-root /path/to/repo \
  --project-key example \
  --work-root /tmp/agentteam-taskpacks \
  --author-runtime fake \
  --runtime auto \
  --one-shot

./agentteam start \
  --project-root /path/to/repo \
  --goal "optimize the target behavior under an explicit metric" \
  --taskpack-id example-taskpack \
  --one-shot
```

Interactive prompts are written to stderr, so stdout remains the final JSON
summary. `start` loads `.agentteam/profile.json`, prompts for `--goal` when it
is omitted, and then reuses the existing `submit` implementation.

`default_runtime: auto` is the default. It runs fake-authored taskpacks with the
`fake` runtime for smoke tests, and Codex-authored taskpacks with the `codex`
runtime for live work. Use `--runtime fake` or `--runtime codex` to make that
choice explicit.

New taskpacks use milestone-level independent review. L0/L1 workers perform
their own focused checks and the Controller independently executes declared
verification; they do not receive a separate model review by default. A
substantial L2 milestone may add one reviewer that waits for every pre-review
implementation/repair task and evaluates the final integrated code state. L3
work remains gated by semantic architecture authority before implementation.
Set `policy.independent_review_mode` to `task` only when the operator explicitly
requests review of one small task. Historical taskpacks without the field keep
their original task-level semantics.

The lower-level module CLI remains available for development and debugging:

```bash
PYTHONPATH=experiments/native_agentteam_runtime/m0_runtime \
python3 -m agentteam_runtime.agentteam submit --interactive
```

To see the command map and choose the right operator command, run:

```bash
agentteam help
agentteam help stop
agentteam help taskpack
```

For explicit review before execution, run the lower-level commands separately:

1. Draft a taskpack:

```bash
PYTHONPATH=experiments/native_agentteam_runtime/m0_runtime \
python3 -m agentteam_runtime.agentteam taskpack draft \
  --project-root /path/to/repo \
  --goal "optimize the target behavior under an explicit metric" \
  --draft-root /tmp/agentteam-taskpacks/drafts \
  --taskpack-id example-taskpack \
  --author-runtime fake
```

2. Validate the draft:

```bash
PYTHONPATH=experiments/native_agentteam_runtime/m0_runtime \
python3 -m agentteam_runtime.agentteam taskpack validate \
  /tmp/agentteam-taskpacks/drafts/example-taskpack
```

3. Freeze the accepted draft:

```bash
PYTHONPATH=experiments/native_agentteam_runtime/m0_runtime \
python3 -m agentteam_runtime.agentteam taskpack freeze \
  /tmp/agentteam-taskpacks/drafts/example-taskpack \
  --frozen-root /tmp/agentteam-taskpacks/frozen
```

4. Run the frozen taskpack:

```bash
PYTHONPATH=experiments/native_agentteam_runtime/m0_runtime \
python3 -m agentteam_runtime.agentteam run \
  /tmp/agentteam-taskpacks/frozen/example-taskpack \
  --run-root /tmp/agentteam-runs \
  --one-shot
```

`--run-root` may point either to the shared runs directory or to a concrete run
directory named after the taskpack. In both cases the final run directory is
`<runs-root>/<taskpack-id>`; the wrapper no longer creates nested
`<taskpack-id>/<taskpack-id>` paths.

Successful `submit`, `start`, `continue`, and low-level `run` default to concise
human-readable stdout. Pass `--json` when another tool needs the full structured
payload. Draft, validation, freeze, and pre-launch failures print JSON to stderr
and exit `1`. Runtime child argument errors still forward the child process
stdout, stderr, and exit code so the failing flag is visible.

## Operator Control

Use these commands from the target project or pass `--project-root` explicitly:

```bash
agentteam status --project-root /path/to/repo
agentteam watch --project-root /path/to/repo --max-lines 20
agentteam stop --project-root /path/to/repo
agentteam stop --project-root /path/to/repo --authoring
agentteam stop --project-root /path/to/repo --stale
agentteam continue --project-root /path/to/repo --taskpack example-taskpack
```

`status` and `taskpack list` are liveness-aware. A raw scheduler state of
`running` is reported as `running-alive` only when a registered worker PID is
still alive; otherwise it is `running-stale`. `start` and `continue` keep stdout
reserved for the final JSON result and print compact runtime progress to stderr
only when the run summary changes or new run events appear. The line includes
task counts, inflight count, manual gates, permission requests, worker counts,
and the latest event type. During Codex taskpack authoring, the author writes
`author_state.json` under `work_root/drafts/.<taskpack-id>-author/`; `status`
reports this state even before a run directory exists. `watch` is still useful
from a second terminal because it is read-only and can follow an already running
taskpack. `stop` is scoped to the selected run: it writes registered stop files
and signals only registered worker PIDs and owned descendants. `stop --authoring`
is the separate path for a stalled taskpack author and signals only the PID
recorded in that author state file. It never searches for process names such as
`codex`.

To clean old taskpacks, start with a dry run:

```bash
agentteam taskpack delete --project-root /path/to/repo --taskpack old-id --dry-run
agentteam taskpack delete --project-root /path/to/repo --taskpack old-id --delete-run --force
```

Deletion is scoped to the profile `work_root`. A run directory is never deleted
unless both `--delete-run` and `--force` are present.

Versioned framework updates are side-by-side releases. Legacy `update --from`
copies the framework under the project `work_root`; git-backed `update
--from-git` installs the resolved git ref once under the shared global runtime
release store and records only project-local refs:

```bash
agentteam update --project-root /path/to/repo --status
agentteam update --project-root /path/to/repo --from /path/to/agentteam/checkout --release-id m37-local
agentteam update --project-root /path/to/repo --from-git /home/liuql/projects/agentteam --ref native-runtime-m0
agentteam update --project-root /path/to/repo --rollback previous-release-id
agentteam gc --project-root /path/to/repo --global-releases
agentteam gc --project-root /path/to/repo --global-releases --force
```

Plain `update --status` output is intentionally concise: it lists the active
release id and the known release ids. Use `--json` when you need release roots,
run bindings, unmanaged runs, or source metadata.

`update --from` requires a clean source checkout, copies the launcher and runtime
package into `<work_root>/releases/<release-id>`, and switches `active.json` for
future commands. Existing run state is not rewritten. The current runtime
records `runtime_release_id` and `runtime_release_root` after run state exists,
but the launcher does not yet select that binding before `continue`; PRE-04 in
the Phase 1 execution preflight closes this gap with an immutable prelaunch
binding. Until PRE-04 is active, changing the active release while a run may be
continued is not evidence that the continuation used its original runtime.
Use `agentteam gc --global-releases` to dry-run shared release cleanup. Add
`--force` only when you want to delete orphaned global release roots that are
not active, not referenced by project refs, and not pinned by nonterminal runs.

If a runtime worker cannot safely continue without operator guidance, it returns
`result_status: "blocked"` with `output.manual_gate.question`. The two-phase
scheduler records `manual_gate_required`, blocks the task with the generated
question id, and `submit` reports `status: "manual_gate_required"` when a
waiting gate is present. To answer from another terminal without copying the
question id, use interactive resume:

```bash
PYTHONPATH=experiments/native_agentteam_runtime/m0_runtime \
python3 -m agentteam_runtime.agentteam resume \
  --run-dir /tmp/agentteam-taskpacks/runs/example-taskpack \
  --interactive \
  --operator liuql
```

`resume --interactive` prints the waiting question to stderr and accepts either
plain answer text or a small command loop before the final answer:

- `/gates` prints all waiting manual gates in the run.
- `/task` prints the blocked backlog item, objective, risk, role, scopes, and
  blockers.
- `/why` prints the worker question, options, and reason.
- `/events` prints recent related scheduler events.
- `/context` prints task, reason, and event context together.
- `/answer <text>` submits the final answer. Plain text without a slash also
  submits the answer.

When multiple gates are waiting, use `--question-id Q-TASK-001-ATTEMPT-001` to
answer only that gate. If the id is not currently waiting, the command exits
with JSON on stderr that includes the available `waiting_question_ids`.
To inspect waiting gates without answering, run the same command with `--list`
and omit `--interactive`; it prints a JSON summary to stdout with question ids,
task ids, task objectives, risk targets, and worker questions when available.

After the answer is submitted, the runtime writes `operator_answer_received`,
clears the task blocker in the two-phase scheduler state, and appends a
`backlog_updated` event with `task_status: "ready"`. The next dispatch payload
includes `operator_guidance` with the recorded question id, answer, and
operator.

If a Codex worker fails because it needs an operator-approved runtime
capability, for example a sandbox escalation, the adapter normalizes the failure
to `result_status: "blocked"` with `output.permission_request`. The scheduler
records `permission_request_required`, blocks the task with a generated
`PERM-...` request id, and notifications use the same Feishu path as manual
gates.

Inspect and resolve permission requests from another terminal:

```bash
agentteam permissions list \
  --run-dir /tmp/agentteam-taskpacks/runs/example-taskpack

agentteam permissions approve \
  --run-dir /tmp/agentteam-taskpacks/runs/example-taskpack \
  --request-id PERM-TASK-001-ATTEMPT-001 \
  --operator liuql \
  --reason "Allow one bounded retry."

agentteam permissions deny \
  --run-dir /tmp/agentteam-taskpacks/runs/example-taskpack \
  --request-id PERM-TASK-001-ATTEMPT-001 \
  --operator liuql \
  --reason "Keep the task blocked until the plan changes."
```

Approval clears the blocker and stores `permission_grants` on the task. The
next dispatch includes those grants in the mailbox payload. Denial keeps the
task blocked and records the decision without retrying.

To send a Feishu custom-bot notification when a manual gate is recorded, keep
the webhook and optional signing secret in environment variables and pass the
environment variable names into the run:

```bash
export AGENTTEAM_FEISHU_AGENTTEAM_WEBHOOK="https://open.feishu.cn/open-apis/bot/v2/hook/..."
export AGENTTEAM_FEISHU_AGENTTEAM_SECRET="..."

PYTHONPATH=experiments/native_agentteam_runtime/m0_runtime \
python3 -m agentteam_runtime.agentteam run \
  /tmp/agentteam-taskpacks/frozen/example-taskpack \
  --run-root /tmp/agentteam-runs \
  --notification-project agentteam \
  --feishu-webhook-env AGENTTEAM_FEISHU_AGENTTEAM_WEBHOOK \
  --feishu-signing-secret-env AGENTTEAM_FEISHU_AGENTTEAM_SECRET
```

The runtime records `notification_sent` or `notification_failed` telemetry
after durable operator events such as `manual_gate_required` and
`permission_request_required`. Missing Feishu environment variables disable
notification sending without failing the run. Event payloads never include the
webhook URL or signing secret.
For project profiles created with `agentteam init`, run
`agentteam notify test --project-root /path/to/repo` to verify the webhook
outside a full scheduler run. Use
`agentteam notify run-completed --project-root /path/to/repo --taskpack <id>` to
manually resend the completion summary for an existing run; this does not rerun
workers or modify the target repository.

When a run reaches `run_completed`, the scheduler attaches an operator report
derived from worker output, changed files, verification, and integration state.
Feishu renders this as natural language: what changed, what was verified,
whether integration passed or blocked, and the recommended next step. Workers
should return `output.operator_summary` for the clearest report; older
`output.summary` entries are still summarized.

For scripts, answer a known question id directly:

```bash
PYTHONPATH=experiments/native_agentteam_runtime/m0_runtime \
python3 -m agentteam_runtime.agentteam answer \
  --run-dir /tmp/agentteam-taskpacks/runs/example-taskpack \
  --question-id Q-TASK-001-ATTEMPT-001 \
  --answer "Choose the minimal CLI operator-answer route first." \
  --operator liuql
```

`--author-runtime fake` creates deterministic fixture taskpacks for tests and
smoke runs. `--author-runtime codex` asks the Codex CLI to author the draft. The
Codex author path requires a clean target Git repository, writes scratch context
and `author_state.json` outside the taskpack directory, and fails validation if
the author edits the target repository or leaves unexpected files in the
taskpack. The state file records PID, elapsed time, prompt path, result path,
and final author status.

Frozen taskpacks are immutable launch inputs. The freezer rejects extra draft
files and symlinks before copying artifacts and writing `manifest.json`.

An approved blueprint may include `taskpack_decision_contract.v1`. For that
path, the approval must bind `decision_contract_sha256`, every backlog task
must bind an active execution decision, and materialization copies the exact
contract into the taskpack. Freeze and run publication retain the root and task
bindings; replay is idempotent. Blueprints without this field remain on the
legacy-compatible path, so completed historical taskpacks are not rewritten.

The taskpack launcher currently translates `fake` and `codex` runtime backends.
It intentionally rejects `shell` taskpack launches until shell command mapping
has an explicit design.

## Phase 1 Invocation Usage Operator Flow

The detailed counting contract, lifecycle/usage states, stats filters, and
authority boundary are in the
[command reference](../../docs/agentteam-command-reference.md#phase-1-invocation-accounting-and-completion-gates).
In brief:

- Token values are provider-reported tokens, not bytes, time, money, or prompt
  estimates. `cached_input_tokens` is not subtracted from `input_tokens` or
  added to `total_tokens`; `reasoning_tokens` stays separate. Codex
  `turn.completed` omits `total_tokens`, so the Codex adapter normalizes it as
  `input_tokens + output_tokens` without adding either subset again.
- Unique supported durable starts are the denominator for both lifecycle and
  token coverage. `reported`, `partial`, `unavailable`, `not_applicable`, and
  `open` remain distinct; any open supported invocation blocks completion.
- Exact `reported_token_totals` cover only reported invocations. Proven
  invocation-scoped partial fields are separate lower bounds, while ambiguous
  session-cumulative snapshots are excluded.
- Per-invocation lifecycle files and canonical events are authority.
  `<work_root>/agentteam.db` is a disposable, rebuildable projection and cannot
  alter starts, terminals, coverage, or token totals.
- `agentteam stats` can filter by run, run kind, implementation run, gate
  epoch, pursue loop, round, stage, role, task, attempt, backend, and model.
  Legacy summaries remain visible but are not benchmark-counted.

Run the bounded candidate-runtime live controller only after operator
authorization:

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

Supply the profile checkout and candidate integration worktree as distinct
roots in the same Git common directory. The candidate must be clean, may omit
`.agentteam`, and is the source of all Phase 1 modules through `PYTHONPATH`.
The implementation run directory must be an immutable direct or
`vN`-namespaced run below the configured work root and must match the supplied
implementation run ID.
Only the controller's atomically published, schema-valid
`<work-root>/runs/<acceptance-series-id>-<attempt-id>/acceptance/model-invocation-live-smoke.v1.json`
can pass `P1-LIVE`; failure records and worker prose cannot.

After P1-LIVE passes, render and externally finalize the report-only commit:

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

This transaction may commit only the fixed milestone report and roadmap paths.
It publishes
`<work-root>/runs/<selected-passed-acceptance-run-id>/acceptance/phase1-usage-finalization.v1.json`
and advances `P1-06E` only to `awaiting_operator_review`. Review that artifact
and the exact report-only diff, run `sha256sum` on the artifact, then bind the
approval to both that digest and its `final_report_sha`:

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

Do not report Phase 1 complete or merge-ready before current-epoch P1-LIVE,
external finalization, and immutable operator approval all pass. Merge, push,
and runtime release activation remain separate operator actions.

## Relationship To Codex

Codex compatibility should be implemented through adapters:

```text
AgentRuntime adapter:
  spawn / send / wait / close / resume

ToolRuntime adapter:
  list tools / call tool / load MCP

WorkspaceRuntime adapter:
  exec / sandbox / apply patch / git
```

The native runtime should be able to run without Codex subagents in M0. Codex
integration can be added after the actor, mailbox, and event model is stable.
