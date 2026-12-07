import argparse
import json
import os
import time
from pathlib import Path

from .daemon import run_file_daemon
from .mailbox_worker import (
    FileMailboxExternalRuntimeAdapter,
    FileMailboxRuntimeAdapter,
    FileMailboxSubprocessRuntimeAdapter,
    FileMailboxWorkerProcessSupervisor,
)
from .worker_pool import FileMailboxWorkerPoolSupervisor
from .m0_runtime import (
    FakeRuntimeAdapter,
    read_scheduler_state_index,
    replay_events,
    run_scheduler_loop,
    run_simulation,
)
from .notifications import (
    build_feishu_notification_sink_from_env,
    diagnose_feishu_webhook_delivery,
)
from .observability import build_runtime_observability
from .two_phase_scheduler import TwoPhaseFileScheduler


MAX_RETAINED_SUPERVISION_SNAPSHOTS = 4


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run the AgentTeam native runtime M0 simulation.")
    parser.add_argument("--agent-pool", help="Path to agent pool JSON.")
    parser.add_argument("--backlog", help="Path to backlog JSON.")
    parser.add_argument("--output-dir", required=True, help="Directory for mailbox and event output.")
    parser.add_argument("--project-root", help="Optional git repository root for real worktree creation.")
    parser.add_argument(
        "--show-state-index",
        action="store_true",
        help="Print a read-only summary from the scheduler SQLite state index.",
    )
    parser.add_argument(
        "--show-runtime-observability",
        action="store_true",
        help="Print a read-only runtime observability summary.",
    )
    parser.add_argument(
        "--observability-view",
        choices=[
            "summary",
            "backlog",
            "leases",
            "events",
            "sessions",
            "workers",
            "integration-queue",
            "repo-contexts",
        ],
        default="summary",
        help="Read-only runtime observability view to print.",
    )
    parser.add_argument(
        "--run-until-idle",
        action="store_true",
        help="Run the file scheduler loop until no ready tasks remain.",
    )
    parser.add_argument(
        "--daemon-run-until-idle",
        action="store_true",
        help="Run the file daemon facade until no ready tasks remain.",
    )
    parser.add_argument(
        "--daemon-mailbox-worker",
        action="store_true",
        help="Run daemon tasks through the file mailbox worker bridge with a fake delegate.",
    )
    parser.add_argument(
        "--daemon-mailbox-subprocess-worker",
        action="store_true",
        help="Run daemon tasks through a one-shot file mailbox worker subprocess.",
    )
    parser.add_argument(
        "--daemon-long-running-mailbox-worker",
        action="store_true",
        help="Run daemon tasks through one long-running fake mailbox worker process.",
    )
    parser.add_argument(
        "--daemon-long-running-worker-agent-id",
        default="agent-repo-map",
        help="Agent id served by --daemon-long-running-mailbox-worker.",
    )
    parser.add_argument(
        "--daemon-long-running-worker-pool",
        action="store_true",
        help="Run daemon tasks through one long-running mailbox worker process per agent.",
    )
    parser.add_argument(
        "--daemon-two-phase-worker-pool",
        action="store_true",
        help="Run daemon tasks through the two-phase scheduler and static worker pool.",
    )
    parser.add_argument(
        "--max-steps",
        type=int,
        default=100,
        help="Maximum scheduler loop steps when --run-until-idle is set.",
    )
    parser.add_argument(
        "--max-inflight",
        type=int,
        default=2,
        help="Maximum inflight attempts for --daemon-two-phase-worker-pool.",
    )
    parser.add_argument(
        "--max-attempts",
        type=int,
        default=1,
        help="Maximum attempts per task for --daemon-two-phase-worker-pool.",
    )
    parser.add_argument(
        "--lease-timeout-seconds",
        type=int,
        default=900,
        help="Lease timeout for inflight two-phase attempts.",
    )
    parser.add_argument(
        "--worker-max-restart-count",
        type=int,
        help="Maximum automatic restarts per worker before quarantine.",
    )
    parser.add_argument(
        "--integrate-accepted-patch",
        action="store_true",
        help="Apply accepted patch artifacts to an integration worktree without committing.",
    )
    parser.add_argument(
        "--integration-verification-command-json",
        help="JSON array command to run in the integration worktree after patch application.",
    )
    parser.add_argument(
        "--final-candidate-verification-command-json",
        help="JSON array command to run once after the complete candidate backlog is integrated.",
    )
    parser.add_argument(
        "--integration-verification-timeout-seconds",
        type=int,
        default=1800,
        help="Maximum wall time for the primary integration verification command.",
    )
    parser.add_argument(
        "--initial-integration-base-ref",
        help="Optional git ref used when first creating the integration baseline worktree.",
    )
    parser.add_argument(
        "--commit-verified-integration",
        action="store_true",
        help="Commit the integration worktree only after the verification command passes.",
    )
    parser.add_argument(
        "--notification-project",
        default="agentteam",
        help="Project key recorded in outbound notification telemetry.",
    )
    parser.add_argument(
        "--feishu-webhook-env",
        help="Environment variable containing the Feishu custom bot webhook URL.",
    )
    parser.add_argument(
        "--feishu-signing-secret-env",
        help="Optional environment variable containing the Feishu custom bot signing secret.",
    )
    parser.add_argument(
        "--diagnose-feishu-webhook",
        action="store_true",
        help="Read-only Feishu webhook diagnosis; prints rich and concise variant results as JSON.",
    )
    parser.add_argument(
        "--diagnose-feishu-dry-run",
        action="store_true",
        help="With --diagnose-feishu-webhook, build variant payload metadata without sending.",
    )
    parser.add_argument(
        "--auto-decompose-backlog",
        action="store_true",
        help="Let the two-phase worker-pool path dispatch a planner task when no work is ready.",
    )
    parser.add_argument(
        "--decomposition-milestone-id",
        default="M21",
        help="Milestone id used by --auto-decompose-backlog planner tasks.",
    )
    parser.add_argument(
        "--decomposition-planner-role",
        default="task_planner",
        help="Agent role that should receive decomposition planner tasks.",
    )
    parser.add_argument(
        "--decomposition-default-worker-role",
        default="repo_map_agent",
        help="Default worker role included in decomposition planner task payloads.",
    )
    parser.add_argument(
        "--planner-context-artifact",
        action="append",
        default=[],
        help="Repeatable selected artifact path to summarize in planner context.",
    )
    parser.add_argument(
        "--planner-context-excerpt-chars",
        type=int,
        default=1200,
        help="Maximum excerpt characters per selected planner context artifact.",
    )
    parser.add_argument(
        "--runtime",
        choices=["fake", "shell", "codex"],
        help=(
            "Runtime adapter to use. Defaults to fake unless --shell-command "
            "or a Codex-specific runtime option is supplied."
        ),
    )
    parser.add_argument("--codex-model", help="Optional model passed to CodexRuntimeAdapter.")
    parser.add_argument(
        "--codex-sandbox",
        help="Optional sandbox mode passed to CodexRuntimeAdapter. Defaults to workspace-write.",
    )
    parser.add_argument(
        "--codex-timeout-seconds",
        type=int,
        help="Optional CodexRuntimeAdapter timeout in seconds. Defaults to 300.",
    )
    parser.add_argument(
        "--codex-resume-session-id",
        help="Explicit Codex session id to resume. Experimental and off by default.",
    )
    parser.add_argument(
        "--codex-resume-last",
        action="store_true",
        help="Resume the latest Codex session. Experimental and off by default.",
    )
    parser.add_argument(
        "--shell-command",
        nargs=argparse.REMAINDER,
        help="Optional command to execute through ShellRuntimeAdapter. Must appear last.",
    )
    parser.add_argument(
        "--codex-command",
        nargs=argparse.REMAINDER,
        help="Optional command prefix to execute through CodexRuntimeAdapter. Must appear last.",
    )
    args = parser.parse_args(argv)
    if args.shell_command and args.codex_command:
        parser.error("--shell-command and --codex-command are mutually exclusive")
    if args.run_until_idle and args.daemon_run_until_idle:
        parser.error("--run-until-idle and --daemon-run-until-idle are mutually exclusive")
    if args.daemon_mailbox_worker and not args.daemon_run_until_idle:
        parser.error("--daemon-mailbox-worker requires --daemon-run-until-idle")
    if args.daemon_mailbox_subprocess_worker and not args.daemon_run_until_idle:
        parser.error("--daemon-mailbox-subprocess-worker requires --daemon-run-until-idle")
    if args.daemon_long_running_mailbox_worker and not args.daemon_run_until_idle:
        parser.error("--daemon-long-running-mailbox-worker requires --daemon-run-until-idle")
    if args.daemon_long_running_worker_pool and not args.daemon_run_until_idle:
        parser.error("--daemon-long-running-worker-pool requires --daemon-run-until-idle")
    if args.daemon_two_phase_worker_pool and not args.daemon_run_until_idle:
        parser.error("--daemon-two-phase-worker-pool requires --daemon-run-until-idle")
    if args.worker_max_restart_count is not None and args.worker_max_restart_count < 0:
        parser.error("--worker-max-restart-count must be non-negative")
    if args.max_inflight < 1:
        parser.error("--max-inflight must be at least 1")
    if args.max_attempts < 1:
        parser.error("--max-attempts must be at least 1")
    if args.lease_timeout_seconds < 0:
        parser.error("--lease-timeout-seconds must be at least 0")
    if args.planner_context_excerpt_chars < 1:
        parser.error("--planner-context-excerpt-chars must be at least 1")
    if args.daemon_mailbox_worker and args.daemon_mailbox_subprocess_worker:
        parser.error("--daemon-mailbox-worker and --daemon-mailbox-subprocess-worker are mutually exclusive")
    if args.daemon_long_running_mailbox_worker and (
        args.daemon_mailbox_worker or args.daemon_mailbox_subprocess_worker
    ):
        parser.error(
            "--daemon-long-running-mailbox-worker cannot be combined with other daemon mailbox worker flags"
        )
    if args.daemon_long_running_worker_pool and (
        args.daemon_mailbox_worker
        or args.daemon_mailbox_subprocess_worker
        or args.daemon_long_running_mailbox_worker
    ):
        parser.error(
            "--daemon-long-running-worker-pool cannot be combined with other daemon mailbox worker flags"
        )
    if args.daemon_two_phase_worker_pool and (
        args.daemon_mailbox_worker
        or args.daemon_mailbox_subprocess_worker
        or args.daemon_long_running_mailbox_worker
        or args.daemon_long_running_worker_pool
    ):
        parser.error(
            "--daemon-two-phase-worker-pool cannot be combined with other daemon mailbox worker flags"
        )
    if args.show_state_index and args.show_runtime_observability:
        parser.error("--show-state-index and --show-runtime-observability are mutually exclusive")
    if not args.show_runtime_observability and args.observability_view != "summary":
        parser.error("--observability-view requires --show-runtime-observability")
    if args.diagnose_feishu_dry_run and not args.diagnose_feishu_webhook:
        parser.error("--diagnose-feishu-dry-run requires --diagnose-feishu-webhook")
    if args.diagnose_feishu_webhook:
        result = _diagnose_feishu_webhook(parser, args)
        print(json.dumps(result, sort_keys=True))
        return
    if args.show_state_index:
        result = read_scheduler_state_index(args.output_dir)
        print(json.dumps(result, sort_keys=True))
        return
    if args.show_runtime_observability:
        result = build_runtime_observability(
            args.output_dir,
            view=args.observability_view,
        )
        print(json.dumps(result, sort_keys=True))
        return
    _require_execution_arg(parser, args.agent_pool, "--agent-pool")
    _require_execution_arg(parser, args.backlog, "--backlog")
    if (
        _backlog_has_post_backlog_gates(args.backlog)
        and not (args.daemon_run_until_idle and args.daemon_two_phase_worker_pool)
    ):
        parser.error(
            "taskpacks with post-backlog gates require "
            "--daemon-run-until-idle --daemon-two-phase-worker-pool; "
            "one-shot and lower-level simulation launch paths cannot wait for gates"
        )
    runtime_profile_defaults = _build_runtime_profile_defaults(parser, args)
    integration_verification_command = _parse_command_json(
        parser,
        args.integration_verification_command_json,
    )
    final_candidate_verification_command = _parse_command_json(
        parser,
        args.final_candidate_verification_command_json,
    )
    notification_sink = _build_notification_sink(args)

    if args.run_until_idle:
        result = run_scheduler_loop(
            args.agent_pool,
            args.backlog,
            args.output_dir,
            project_root=args.project_root,
            runtime_profile_defaults=runtime_profile_defaults,
            integrate_accepted_patch=args.integrate_accepted_patch,
            integration_verification_command=integration_verification_command,
            final_candidate_verification_command=(
                final_candidate_verification_command
            ),
            commit_verified_integration=args.commit_verified_integration,
            max_steps=args.max_steps,
        )
        snapshot = replay_events(result["events_path"])
        print(json.dumps({**result, "snapshot": snapshot}, sort_keys=True))
        return

    if args.daemon_run_until_idle:
        if args.daemon_two_phase_worker_pool:
            worker_pool = FileMailboxWorkerPoolSupervisor(
                args.agent_pool,
                args.output_dir,
                runtime_profile_defaults=runtime_profile_defaults,
                max_restart_count=args.worker_max_restart_count,
            )
            worker_pool_start = worker_pool.start()
            try:
                result = _run_supervised_two_phase_scheduler(
                    args,
                    integration_verification_command,
                    worker_pool,
                    notification_sink,
                    final_candidate_verification_command=(
                        final_candidate_verification_command
                    ),
                )
            finally:
                worker_pool_stop = worker_pool.stop()
            result = {
                **result,
                "daemon_status": result["scheduler_status"],
                "worker_pool": {
                    **worker_pool_start,
                    **worker_pool_stop,
                },
            }
            snapshot = replay_events(result["events_path"])
            print(json.dumps({**result, "snapshot": snapshot}, sort_keys=True))
            return

        runtime_adapter = None
        worker_process = None
        worker_pool = None
        worker_start = None
        worker_pool_start = None
        if args.daemon_mailbox_worker:
            if runtime_profile_defaults:
                parser.error("--daemon-mailbox-worker currently supports only the fake delegate runtime")
            runtime_adapter = FileMailboxRuntimeAdapter(
                args.agent_pool,
                runtime_adapter=FakeRuntimeAdapter(),
            )
        if args.daemon_mailbox_subprocess_worker:
            if runtime_profile_defaults:
                parser.error(
                    "--daemon-mailbox-subprocess-worker currently supports only the fake delegate runtime"
                )
            runtime_adapter = FileMailboxSubprocessRuntimeAdapter(args.agent_pool)
        if args.daemon_long_running_mailbox_worker:
            worker_runtime_profile = runtime_profile_defaults or {"adapter": "fake"}
            worker_runtime = worker_runtime_profile.get("adapter", "fake")
            if worker_runtime not in {"fake", "codex"}:
                parser.error(
                    "--daemon-long-running-mailbox-worker currently supports only fake or codex delegate runtimes"
                )
            worker_timeout_seconds = worker_runtime_profile.get("timeout_seconds", 300)
            worker_process = FileMailboxWorkerProcessSupervisor(
                args.agent_pool,
                args.output_dir,
                args.daemon_long_running_worker_agent_id,
                runtime=worker_runtime,
                codex_command=worker_runtime_profile.get("command"),
                codex_model=worker_runtime_profile.get("model"),
                codex_sandbox=worker_runtime_profile.get("sandbox", "workspace-write"),
                codex_timeout_seconds=worker_timeout_seconds,
            )
            worker_start = worker_process.start()
            external_timeout_seconds = 60
            if worker_runtime == "codex":
                external_timeout_seconds = max(60, worker_timeout_seconds + 5)
            runtime_adapter = FileMailboxExternalRuntimeAdapter(
                args.agent_pool,
                timeout_seconds=external_timeout_seconds,
            )
        if args.daemon_long_running_worker_pool:
            worker_pool = FileMailboxWorkerPoolSupervisor(
                args.agent_pool,
                args.output_dir,
                runtime_profile_defaults=runtime_profile_defaults,
                max_restart_count=args.worker_max_restart_count,
            )
            worker_pool_start = worker_pool.start()
            runtime_adapter = FileMailboxExternalRuntimeAdapter(args.agent_pool)
        try:
            result = run_file_daemon(
                args.agent_pool,
                args.backlog,
                args.output_dir,
                project_root=args.project_root,
                runtime_adapter=runtime_adapter,
                runtime_profile_defaults=None if runtime_adapter else runtime_profile_defaults,
                integrate_accepted_patch=args.integrate_accepted_patch,
                integration_verification_command=integration_verification_command,
                final_candidate_verification_command=(
                    final_candidate_verification_command
                ),
                commit_verified_integration=args.commit_verified_integration,
                max_ticks=args.max_steps,
            )
        finally:
            worker_stop = worker_process.stop() if worker_process else None
            worker_pool_stop = worker_pool.stop() if worker_pool else None
        if worker_process:
            result = {
                **result,
                "worker_process": {
                    **worker_start,
                    **worker_stop,
                },
            }
        if worker_pool:
            result = {
                **result,
                "worker_pool": {
                    **worker_pool_start,
                    **worker_pool_stop,
                },
            }
        snapshot = replay_events(result["events_path"])
        print(json.dumps({**result, "snapshot": snapshot}, sort_keys=True))
        return

    result = run_simulation(
        args.agent_pool,
        args.backlog,
        args.output_dir,
        project_root=args.project_root,
        runtime_profile_defaults=runtime_profile_defaults,
        integrate_accepted_patch=args.integrate_accepted_patch,
        integration_verification_command=integration_verification_command,
        final_candidate_verification_command=(
            final_candidate_verification_command
        ),
        commit_verified_integration=args.commit_verified_integration,
    )
    snapshot = replay_events(result["events_path"])
    print(json.dumps({**result, "snapshot": snapshot}, sort_keys=True))


def _run_supervised_two_phase_scheduler(
    args,
    integration_verification_command,
    worker_pool,
    notification_sink,
    final_candidate_verification_command=None,
):
    if args.max_steps < 1:
        raise ValueError("max_ticks must be at least 1")
    scheduler = TwoPhaseFileScheduler(
        args.agent_pool,
        args.backlog,
        args.output_dir,
        project_root=args.project_root,
        max_inflight=args.max_inflight,
        max_attempts=args.max_attempts,
        lease_timeout_seconds=args.lease_timeout_seconds,
        integrate_accepted_patch=args.integrate_accepted_patch,
        integration_verification_command=integration_verification_command,
        final_candidate_verification_command=(
            final_candidate_verification_command
        ),
        integration_verification_timeout_seconds=(
            getattr(args, "integration_verification_timeout_seconds", 1800)
        ),
        initial_integration_base_ref=getattr(args, "initial_integration_base_ref", None),
        commit_verified_integration=args.commit_verified_integration,
        auto_decompose=args.auto_decompose_backlog,
        decomposition_milestone_id=args.decomposition_milestone_id,
        decomposition_planner_role=args.decomposition_planner_role,
        decomposition_default_worker_role=args.decomposition_default_worker_role,
        decomposition_context_artifact_paths=args.planner_context_artifact,
        decomposition_context_excerpt_chars=args.planner_context_excerpt_chars,
        notification_sink=notification_sink,
    )
    stopped = scheduler.stop_if_requested()
    if stopped:
        invocation_stop = scheduler.stop_inflight_invocations()
        scheduler._emit_run_event_once(
            "run_stopped",
            scheduler._run_event_payload("stopped", {"tick_count": 0}),
        )
        return {
            **scheduler.summary(),
            "scheduler_status": scheduler.state["scheduler_status"],
            "tick_count": 0,
            "last_tick": stopped,
            "invocation_stop": invocation_stop,
            "worker_pool_supervision": [],
            "worker_pool_supervision_observation_count": 0,
            "worker_pool_health": {
                "pool_status": "stopped",
                "workers": [],
                "health_source": "run_stop_request",
            },
        }
    scheduler._emit_run_event_once(
        "run_started",
        scheduler._run_event_payload("running", {"max_ticks": args.max_steps}),
    )
    supervision = []
    supervision_observation_count = 0
    tick_count = 0
    stalled_wait_ticks = 0
    last_tick = None
    while True:
        stopped = scheduler.stop_if_requested()
        if stopped:
            invocation_stop = scheduler.stop_inflight_invocations()
            scheduler._emit_run_event_once(
                "run_stopped",
                scheduler._run_event_payload("stopped", {"tick_count": tick_count}),
            )
            result = {
                **scheduler.summary(),
                "scheduler_status": scheduler.state["scheduler_status"],
                "tick_count": tick_count,
                "last_tick": stopped,
                "invocation_stop": invocation_stop,
            }
            break
        tick_count += 1
        supervision_result = worker_pool.supervise_once()
        supervision_observation_count += 1
        _record_supervision_snapshot(supervision, supervision_result)
        scheduler.set_unavailable_agent_ids(
            _quarantined_agent_ids(supervision_result["after"])
        )
        last_tick = scheduler.tick()
        if last_tick["tick_status"] in {"stopped", "stop_requested"}:
            invocation_stop = scheduler.stop_inflight_invocations()
            scheduler._emit_run_event_once(
                "run_stopped",
                scheduler._run_event_payload("stopped", {"tick_count": tick_count}),
            )
            result = {
                **scheduler.summary(),
                "scheduler_status": scheduler.state["scheduler_status"],
                "tick_count": tick_count,
                "last_tick": last_tick,
                "invocation_stop": invocation_stop,
            }
            break
        if last_tick["tick_status"] in {
            "budget_stopped",
            "final_verification_failed",
            "interrupted",
        }:
            invocation_stop = scheduler.stop_inflight_invocations()
            scheduler._emit_run_event_once(
                "run_stopped",
                scheduler._run_event_payload(
                    last_tick["tick_status"],
                    {"tick_count": tick_count},
                ),
            )
            result = {
                **scheduler.summary(),
                "scheduler_status": scheduler.state[
                    "scheduler_status"
                ],
                "tick_count": tick_count,
                "last_tick": last_tick,
                "invocation_stop": invocation_stop,
            }
            break
        supervision_observation_count += 1
        _record_supervision_snapshot(supervision, worker_pool.supervise_once())
        if last_tick["tick_status"] == "idle":
            completion = scheduler.complete_verified_backlog(tick_count)
            result = {
                **scheduler.summary(),
                "scheduler_status": completion["scheduler_status"],
                "tick_count": tick_count,
                "last_tick": last_tick,
                "milestone_status": completion["milestone_status"],
                "next_action": completion.get("next_action"),
            }
            break
        if _should_wait_for_running_inflight(last_tick, supervision_result["after"]):
            stalled_wait_ticks = 0
            time.sleep(0.02)
            continue
        if last_tick["tick_status"] == "waiting":
            stalled_wait_ticks += 1
            if stalled_wait_ticks >= args.max_steps:
                invocation_stop = scheduler.stop_inflight_invocations()
                scheduler.state["scheduler_status"] = "max_ticks_reached"
                scheduler._write_state()
                scheduler._emit_run_event_once(
                    "run_timed_out",
                    scheduler._run_event_payload("max_ticks_reached", {"tick_count": tick_count}),
                )
                result = {
                    **scheduler.summary(),
                    "scheduler_status": "max_ticks_reached",
                    "tick_count": tick_count,
                    "last_tick": last_tick,
                    "invocation_stop": invocation_stop,
                }
                break
            time.sleep(0.02)
        else:
            stalled_wait_ticks = 0
    worker_pool_health = (
        {
            "pool_status": "stopped",
            "workers": [],
            "health_source": "run_stop_request",
        }
        if result.get("scheduler_status") in {"stopped", "stop_requested"}
        else worker_pool.health_check()
    )
    return {
        **result,
        "worker_pool_supervision": supervision,
        "worker_pool_supervision_observation_count": supervision_observation_count,
        "worker_pool_health": worker_pool_health,
    }


def _record_supervision_snapshot(snapshots, observation):
    snapshots.append(observation)
    if len(snapshots) > MAX_RETAINED_SUPERVISION_SNAPSHOTS:
        del snapshots[0]


def _should_wait_for_running_inflight(last_tick, pool_health):
    if not isinstance(last_tick, dict) or last_tick.get("inflight_count", 0) <= 0:
        return False
    workers = pool_health.get("workers") if isinstance(pool_health, dict) else None
    if not isinstance(workers, list):
        return False
    return any(worker.get("worker_status") == "running" for worker in workers)


def _quarantined_agent_ids(pool_health):
    return [
        worker["worker_agent_id"]
        for worker in pool_health.get("workers", [])
        if worker.get("worker_status") == "quarantined"
    ]


def _build_notification_sink(args):
    if not args.feishu_webhook_env:
        return None
    return build_feishu_notification_sink_from_env(
        webhook_env=args.feishu_webhook_env,
        signing_secret_env=args.feishu_signing_secret_env,
        project=args.notification_project,
    )


def _diagnose_feishu_webhook(parser, args):
    if not args.feishu_webhook_env:
        parser.error("--feishu-webhook-env is required with --diagnose-feishu-webhook")
    webhook_url = os.environ.get(args.feishu_webhook_env)
    signing_secret = (
        os.environ.get(args.feishu_signing_secret_env)
        if args.feishu_signing_secret_env
        else None
    )
    summary = {
        "diagnosis_status": "configuration_failed",
        "provider": "feishu",
        "project": args.notification_project,
        "webhook_env": args.feishu_webhook_env,
        "webhook_env_set": bool(webhook_url),
        "signing_secret_env": args.feishu_signing_secret_env,
        "signing_enabled": bool(signing_secret),
        "delivery_variants": [],
    }
    if not webhook_url:
        summary["error_summary"] = "Feishu webhook env value is not set"
        return summary
    result = diagnose_feishu_webhook_delivery(
        webhook_url=webhook_url,
        signing_secret=signing_secret,
        project=args.notification_project,
        dry_run=args.diagnose_feishu_dry_run,
    )
    result.pop("webhook_url_set", None)
    result.pop("signing_enabled", None)
    summary.update(result)
    summary["webhook_env_set"] = True
    summary["signing_enabled"] = bool(signing_secret)
    return summary


def _require_execution_arg(parser, value, flag):
    if not value:
        parser.error(
            f"{flag} is required unless a read-only show flag is set"
        )


def _backlog_has_post_backlog_gates(backlog_path):
    taskpack_path = Path(backlog_path).resolve().parent / "taskpack.yaml"
    if not taskpack_path.is_file():
        return False
    try:
        taskpack = json.loads(taskpack_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    gates = taskpack.get("post_backlog_gates") if isinstance(taskpack, dict) else None
    return isinstance(gates, list) and bool(gates)


def _build_runtime_profile_defaults(parser, args):
    runtime = args.runtime
    has_codex_options = _has_codex_runtime_options(args)
    if runtime is None:
        if args.shell_command:
            runtime = "shell"
        elif args.codex_command or has_codex_options:
            runtime = "codex"
        else:
            runtime = "fake"

    if runtime == "fake":
        if args.shell_command or args.codex_command or has_codex_options:
            parser.error("--runtime fake cannot be combined with runtime command overrides or Codex options")
        return None
    if runtime == "shell":
        if args.codex_command:
            parser.error("--codex-command cannot be combined with --runtime shell")
        if has_codex_options:
            parser.error("Codex runtime options require --runtime codex")
        if not args.shell_command:
            parser.error("--shell-command is required when --runtime shell is set")
        return {
            "adapter": "shell",
            "command": args.shell_command,
        }
    if runtime == "codex":
        if args.shell_command:
            parser.error("--shell-command cannot be combined with --runtime codex")
        if not args.project_root:
            parser.error("--project-root is required when --runtime codex is set")
        if args.codex_timeout_seconds is not None and args.codex_timeout_seconds < 1:
            parser.error("--codex-timeout-seconds must be at least 1")
        if args.codex_resume_session_id and args.codex_resume_last:
            parser.error("--codex-resume-session-id and --codex-resume-last are mutually exclusive")
        profile = {
            "adapter": "codex",
            "sandbox": args.codex_sandbox or "workspace-write",
            "timeout_seconds": args.codex_timeout_seconds or 300,
            "fallback_worktree_path": args.project_root,
        }
        if args.codex_command:
            profile["command"] = args.codex_command
        if args.codex_model:
            profile["model"] = args.codex_model
        if args.codex_resume_session_id:
            profile["resume_session_id"] = args.codex_resume_session_id
        if args.codex_resume_last:
            profile["resume_last"] = True
        return profile
    raise AssertionError(f"unhandled runtime: {runtime}")


def _has_codex_runtime_options(args):
    return bool(
        args.codex_model
        or args.codex_sandbox
        or args.codex_timeout_seconds is not None
        or args.codex_resume_session_id
        or args.codex_resume_last
    )


def _parse_command_json(parser, raw_command):
    if not raw_command:
        return None
    try:
        command = json.loads(raw_command)
    except json.JSONDecodeError as exc:
        parser.error(f"--integration-verification-command-json must be valid JSON: {exc}")
    if (
        not isinstance(command, list)
        or not command
        or not all(isinstance(part, str) for part in command)
    ):
        parser.error("--integration-verification-command-json must be a non-empty JSON string array")
    return command


if __name__ == "__main__":
    main()
