import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from agentteam_runtime.mailbox_worker import (
    ProviderSessionCoordinator, ProviderSessionProjectBindingError, _runtime_adapter_for_dispatch,
)
from agentteam_runtime.m0_runtime import CodexRuntimeAdapter, FakeRuntimeAdapter
from agentteam_runtime.model_routing import default_model_routing_policy
from agentteam_runtime.model_invocation import InvocationLifecycle, invocation_context_from_message, _terminal_usage
from agentteam_runtime.planner_context import build_planner_context
from agentteam_runtime.task_graph import TaskGraph
from agentteam_runtime.task_proposal import normalize_task_proposal
from agentteam_runtime.taskpack import TaskpackValidationError, draft_taskpack_files, freeze_taskpack, validate_taskpack
from agentteam_runtime.two_phase_scheduler import TwoPhaseFileScheduler
from agentteam_runtime.work_units import (
    WORK_UNIT_PROMPT, accepted_continuation_context, context_signature,
    select_continuation, validate_work_units,
)
from m0_runtime_test_support import (
    FixedClock, _append_runtime_result, _backlog_task, _init_git_repo,
    _write_agent_pool_with_agent_roles, _write_backlog,
    _supported_execution_group_identity,
)


def task(identifier, source=None):
    result = _backlog_task(identifier, ["generated/"], required_role="implementation_worker",
                           depends_on=[source] if source else [])
    result.update(work_unit_id="feature", split_reason="Exercise bounded sequential acceptance.")
    if source:
        result["continuation_of"] = source
    return result


class WorkUnitTests(unittest.TestCase):
    def test_legacy_tasks_and_coherent_task_are_valid(self):
        validate_work_units([_backlog_task("OLD", [])])
        single = task("A")
        single.pop("split_reason")
        validate_work_units([single])

    def test_invalid_work_unit_declarations(self):
        cases = []
        for field, value in (("work_unit_id", ""), ("split_reason", " " * 2), ("continuation_of", 42)):
            items = [task("A"), task("B", "A")]
            items[1][field] = value
            cases.append(items)
        for field in ("work_unit_id", "split_reason", "depends_on"):
            items = [task("A"), task("B", "A")]
            items[1].pop(field)
            cases.append(items)
        for update in ({"work_unit_id": "other"}, {"required_role": "reviewer"}, {"continuation_of": "missing"}):
            items = [task("A"), task("B", "A")]
            items[1].update(update)
            cases.append(items)
        cases.append([task("A"), task("B", "A"), task("C", "A")])
        for items in cases:
            with self.subTest(items=items), self.assertRaises(ValueError):
                TaskGraph({"items": items})

    def test_proposal_graph_hash_and_planner_preserve_cohesion(self):
        proposal = normalize_task_proposal({"milestone_id": "M0", "tasks": [task("A"), task("B", "A")]})
        self.assertEqual(proposal["tasks"][1]["continuation_of"], "A")
        backlog = {"items": proposal["tasks"]}
        graph = TaskGraph(backlog)
        self.assertEqual(graph.planner_view()["nodes"][1]["work_unit_id"], "feature")
        backlog["items"][1]["split_reason"] = "New approved reason"
        self.assertNotEqual(graph.plan_sha256, TaskGraph(backlog).plan_sha256)
        context = build_planner_context({"agents": []}, {"backlog": backlog}, "M0", "implementation_worker")
        self.assertEqual(context["proposal_contract"]["work_unit_principles"], list(WORK_UNIT_PROMPT))

    def test_planner_and_worker_receive_cohesion_rules(self):
        adapter = CodexRuntimeAdapter()
        prompt = adapter._build_planner_prompt({"payload": {"task_kind": "decompose_backlog"}})
        for line in WORK_UNIT_PROMPT:
            self.assertIn(line, prompt)

    def test_signature_covers_configuration_scopes_and_model(self):
        item = task("A")
        profile = {"model": "model", "sandbox": "workspace-write"}
        route = {"model": "model", "reasoning_profile": "medium"}
        signature = context_signature(item, profile, route)
        for field, value in (("write_scope", ["elsewhere/"]), ("required_role", "reviewer"), ("work_unit_id", "different")):
            changed = {**item, field: value}
            self.assertNotEqual(signature, context_signature(changed, profile, route))
        self.assertNotEqual(signature, context_signature(item, {**profile, "sandbox": "read-only"}, route))
        self.assertNotEqual(signature, context_signature(item, profile, {**route, "model": "other"}))
        self.assertNotEqual(signature, context_signature(item, profile, {**route, "reasoning_profile": "high"}))
        self.assertIsNone(context_signature(item, {}, None))

    def test_resume_selection_is_conservative(self):
        item = task("B", "A")
        source = {"task_status": "done", "validation_status": "accepted", "continuation_context": {
            "signature": "sig", "accepted_head_sha": "head", "provider_session_id": "session", "invocation_id": "inv",
        }}
        args = {"signature": "sig", "baseline_sha": "head", "steps": [{"task_id": "A", "result": source}], "inflight": []}
        self.assertEqual(select_continuation(item, **args)["mode"], "explicit")
        for update, reason in (({"baseline_sha": "changed"}, "integration_baseline_changed"),
                               ({"signature": "changed"}, "incompatible_model_role_or_scope"),
                               ({"steps": []}, "source_not_accepted"),
                               ({"inflight": [{"context_reuse": {"provider_session_id": "session"}}]}, "provider_session_in_use")):
            self.assertEqual(select_continuation(item, **{**args, **update})["reason"], reason)
        prior = {"task_id": "B", "result": {"context_reuse": {"source_task_id": "A"}}}
        self.assertEqual(select_continuation(item, **{**args, "steps": args["steps"] + [prior]})["reason"], "continuation_already_attempted")
        source["continuation_context"].pop("provider_session_id")
        self.assertEqual(select_continuation(item, **args)["reason"], "no_authoritative_provider_session")

    def test_dispatch_requested_session_reaches_adapter_without_model_route(self):
        adapter = CodexRuntimeAdapter(model="model", reasoning_profile="medium")
        selected = _runtime_adapter_for_dispatch(adapter, {"payload": {"requested_provider_session_id": "SESSION", "provider_resume_mode": "explicit"}})
        command = selected._build_command("/tmp/current-attempt", "/tmp/result.json")
        self.assertEqual(command[command.index("resume") + 1], "SESSION")
        self.assertEqual(command[command.index("-C") + 1], "/tmp/current-attempt")
        self.assertEqual(command[command.index("-s") + 1], "workspace-write")
        self.assertIsNone(adapter.resume_session_id)
        self.assertEqual(selected.reasoning_profile, "medium")

    def test_unchanged_dispatch_preserves_specialized_adapter(self):
        adapter = CodexRuntimeAdapter()
        self.assertIs(_runtime_adapter_for_dispatch(adapter, {"payload": {}}), adapter)

    def test_native_resume_usage_replays_real_pilot_counters_without_subtraction(self):
        # Observed Codex 0.153.2 output, corroborated by per-response rollout sums.
        # See acceptance/cohesive-work-units-v1/usage_replay_evidence.json.
        stdout = '\n'.join([
            json.dumps({"type": "thread.started", "thread_id": "pilot-session"}),
            json.dumps({"type": "turn.completed", "usage": {
                "input_tokens": 146679, "cached_input_tokens": 123904,
                "output_tokens": 2072, "reasoning_output_tokens": 283,
            }}),
        ])
        context = {
            "coverage_class": "supported_model_invocation", "provider_resume_mode": "explicit",
            "requested_provider_session_id": "pilot-session", "provider_usage_scope": None,
            "provider_lineage_status": "native_exec_invocation",
            "provider_predecessor_usage_snapshot": {"input_tokens": 126267, "output_tokens": 3309, "total_tokens": 129576},
        }
        usage = _terminal_usage(stdout, context, terminal_status="completed")
        self.assertEqual(usage["usage_status"], "reported")
        self.assertEqual(usage["total_tokens"], 148751)
        self.assertEqual(usage["cached_input_tokens"], 123904)
        self.assertEqual(usage["provider_usage_scope"], "invocation")
        context["provider_usage_scope"] = "session_cumulative"
        self.assertEqual(_terminal_usage(stdout, context, terminal_status="completed")["usage_status"], "unavailable")

    def test_dispatch_resume_mismatch_and_last_ambiguity_rejected(self):
        for adapter in (CodexRuntimeAdapter(resume_session_id="OTHER"), CodexRuntimeAdapter(resume_last=True)):
            with self.assertRaises(ProviderSessionProjectBindingError):
                _runtime_adapter_for_dispatch(adapter, {"payload": {"requested_provider_session_id": "SESSION"}})

    def test_taskpack_validation_and_freeze_preserve_work_units(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo = root / "repo"
            _init_git_repo(repo)
            draft = draft_taskpack_files(repo, "Implement a bounded feature.", root / "drafts", taskpack_id="cohesion",
                                        write_scope=["generated/"], role_routing=False, risk_target="L1")
            pack = Path(draft["taskpack_dir"])
            backlog = json.loads((pack / "backlog.json").read_text())
            original = backlog["items"][0]
            backlog["items"] = [{**original, **task("A")}, {**original, **task("B", "A")}]
            (pack / "backlog.json").write_text(json.dumps(backlog))
            validate_taskpack(pack)
            frozen = freeze_taskpack(pack, root / "frozen", expected_authoring_mode="direct_draft")
            retained = json.loads((Path(frozen["frozen_taskpack_dir"]) / "backlog.json").read_text())
            self.assertEqual(retained["items"][1]["continuation_of"], "A")
            backlog["items"][1]["continuation_of"] = "unknown"
            (pack / "backlog.json").write_text(json.dumps(backlog))
            with self.assertRaisesRegex(TaskpackValidationError, "direct predecessor"):
                validate_taskpack(pack)

    def test_scheduler_collect_restart_and_resume_dispatch(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo, run_dir = root / "repo", root / "run"
            _init_git_repo(repo)
            pool_path = root / "pool.json"
            _write_agent_pool_with_agent_roles(pool_path, [("worker", "implementation_worker")])
            pool = json.loads(pool_path.read_text())
            pool["model_routing_policy"] = default_model_routing_policy(fixed_profile={"model": "test-model", "reasoning_profile": "medium"})
            pool_path.write_text(json.dumps(pool))
            backlog = _write_backlog(root, ["generated/"], tasks=[task("A"), task("B", "A")])
            kwargs = dict(agent_pool_path=pool_path, backlog_path=backlog, output_dir=run_dir,
                          project_root=repo, clock=FixedClock(), runtime_adapter=FakeRuntimeAdapter(), max_inflight=1,
                          integrate_accepted_patch=True, commit_verified_integration=True,
                          integration_verification_command=["git", "diff", "--check"])
            scheduler = TwoPhaseFileScheduler(**kwargs)
            scheduler.dispatch_ready()
            attempt = deepcopy(scheduler.state["inflight_attempts"][0])
            worktree = Path(attempt["worktree_path"])
            (worktree / "generated").mkdir()
            (worktree / "generated" / "feature.txt").write_text("first step\n")
            _append_runtime_result(attempt["outbox_path"], attempt["message_id"], "A", attempt["attempt_id"], attempt["lease_id"], "completed", ["generated/feature.txt"])
            outbox = Path(attempt["outbox_path"])
            record = json.loads(outbox.read_text())
            record["payload"]["output"]["model_invocation"] = {"invocation_id": "INV-test"}
            outbox.write_text(json.dumps(record) + "\n")
            message = json.loads(outbox.with_name("inbox.jsonl").read_text().splitlines()[-1])
            context = invocation_context_from_message(message, model="test-model", backend="codex")
            context["coverage_class"] = "supported_model_invocation"
            lifecycle = InvocationLifecycle(run_dir, context, invocation_id="INV-test")
            lifecycle.publish_start(_supported_execution_group_identity())
            terminal = lifecycle.finalize("completed", stdout='{"type":"thread.started","thread_id":"SESSION-test"}\n{"type":"turn.completed","usage":{"input_tokens":20,"cached_input_tokens":0,"output_tokens":3}}\n')
            scheduler.collect_ready_results()
            result = scheduler.state["steps"][-1]["result"]
            self.assertEqual(result["task_status"], "done", result)
            self.assertIn("continuation_context", result, {"attempt": attempt, "result": result, "start": json.loads(lifecycle.started_path.read_text()), "terminal": terminal})
            self.assertEqual(result["continuation_context"]["provider_session_id"], "SESSION-test")
            original = lifecycle.terminal_path.read_text()
            terminal["start_sha256"] = "corrupt"
            lifecycle.terminal_path.write_text(json.dumps(terminal))
            self.assertIsNone(accepted_continuation_context(attempt, result, accepted_head_sha="head"))
            lifecycle.terminal_path.write_text(original)
            scheduler = TwoPhaseFileScheduler(**kwargs)
            scheduler.dispatch_ready()
            second = scheduler.state["inflight_attempts"][0]
            inbox = Path(second["outbox_path"]).with_name("inbox.jsonl")
            message = json.loads(inbox.read_text().splitlines()[-1])
            self.assertEqual(message["payload"]["requested_provider_session_id"], "SESSION-test")
            self.assertEqual(message["payload"]["continuation_of"], "A")
            self.assertNotEqual(attempt["worktree_path"], second["worktree_path"])
            self.assertEqual((Path(second["worktree_path"]) / "generated" / "feature.txt").read_text(), "first step\n")
            adapter = _runtime_adapter_for_dispatch(CodexRuntimeAdapter(), message)
            wrong_source = deepcopy(message)
            wrong_source["payload"]["context_reuse"]["source_invocation_id"] = "INV-other"
            with self.assertRaisesRegex(ProviderSessionProjectBindingError, "declared work-unit predecessor"):
                with ProviderSessionCoordinator(root / "session-locks").prepare_message(wrong_source, adapter, authority_root=run_dir):
                    self.fail("advanced provider session must not be silently reused")
            with ProviderSessionCoordinator(root / "session-locks").prepare_message(message, adapter, authority_root=run_dir) as prepared:
                context = invocation_context_from_message(prepared, model="test-model", backend="codex")
                self.assertEqual(context["provider_lineage_status"], "native_exec_invocation")
                self.assertEqual(context["provider_predecessor_invocation_id"], "INV-test")
                for suffix, thread, input_tokens, expected_status in (
                    ("ok", "SESSION-test", 80, "reported"),
                    ("wrong-thread", "SESSION-other", 80, "unavailable"),
                    ("smaller-invocation", "SESSION-test", 10, "reported"),
                ):
                    context["coverage_class"] = "supported_model_invocation"
                    following = InvocationLifecycle(root / suffix, context)
                    following.publish_start(_supported_execution_group_identity())
                    usage = following.finalize("completed", stdout=json.dumps({"type": "thread.started", "thread_id": thread}) + "\n" + json.dumps({"type": "turn.completed", "usage": {"input_tokens": input_tokens, "cached_input_tokens": 0, "output_tokens": 11}}) + "\n")
                    self.assertEqual(usage["usage_status"], expected_status, usage)
                    if expected_status == "reported":
                        self.assertEqual(usage["total_tokens"], input_tokens + 11)
                        self.assertEqual(usage["input_tokens"], input_tokens)
                        self.assertEqual(usage["accounting_method"], "provider_reported")
                        self.assertEqual(usage["provider_usage_scope"], "invocation")
                        self.assertIsNone(usage["provider_turn_id"])


if __name__ == "__main__":
    unittest.main()
