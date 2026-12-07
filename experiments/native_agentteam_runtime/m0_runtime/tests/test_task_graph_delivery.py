"""Explicit delivery coverage through production graph and scheduler paths."""

import json
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import test_task_graph as fixtures
from agentteam_runtime.m0_runtime import CodexRuntimeAdapter, FakeRuntimeAdapter
from agentteam_runtime.task_graph import (
    TASK_GRAPH_V2, TaskGraph, TaskGraphError, apply_requirement_delivery, task_graph_contract,
)
from agentteam_runtime.task_proposal import normalize_task_proposal
from agentteam_runtime import two_phase_scheduler as scheduler_module
from m0_runtime_test_support import (
    FixedClock, _append_runtime_result, _git_rev_parse, _git_status_short,
    _init_git_repo, _write_agent_pool_with_agent_roles,
)


CONTRACT = {**deepcopy(fixtures.CONTRACT), "schema_version": TASK_GRAPH_V2, "semantic_gaps": []}


def delivery(requirement, *members):
    return {"requirement_id": requirement, "task_ids": list(members),
            "rationale": "These tasks jointly deliver this requirement and its verification."}


def task(identifier, *, requirement="R1", deps=(), status="ready", role="implementation_worker"):
    value = fixtures.task(identifier, requirement=requirement, deps=deps, status=status)
    value["required_role"] = role
    return value


def plan(items=(), deliveries=()):
    return {"task_graph_schema_version": TASK_GRAPH_V2,
            "requirement_delivery": deepcopy(list(deliveries)), "items": deepcopy(list(items))}


class DeliveryGraphTests(unittest.TestCase):
    def test_map_relevance_does_not_close_missing_delivery(self):
        mapping = task("MAP", status="done", role="repo_map_agent")
        mapping["requirement_ids"] += ["R2"]
        mapping["acceptance_bindings"][0]["requirement_ids"] += ["R2"]
        backlog = plan([mapping, task("A", status="done", deps=["MAP"])], [delivery("R1", "A")])
        graph = TaskGraph(backlog, contract=CONTRACT)
        self.assertEqual(graph.unassigned_requirement_ids, ["R2"])
        self.assertEqual(graph.summary()["goal_status"], "planning_gap")
        view = graph.planner_view()["requirements"][1]
        self.assertEqual(view["contributing_task_ids"], ["MAP"])
        self.assertEqual(view["delivery_task_ids"], [])

    def test_joint_delivery_support_work_and_global_acceptance_stay_separate(self):
        backlog = plan([task("A", status="done"), task("B"), task("C", requirement="R2", status="done")],
                       [delivery("R1", "A", "B"), delivery("R2", "C")])
        self.assertEqual(TaskGraph(backlog, contract=CONTRACT).planner_view()["requirements"][0]["work_status"], "incomplete")
        backlog["items"][1]["backlog_status"] = "done"
        graph = TaskGraph(backlog, contract=CONTRACT)
        self.assertEqual(graph.summary()["goal_status"], "awaiting_acceptance")
        backlog["items"].append(task("REVIEW", role="integration_reviewer"))
        self.assertEqual(TaskGraph(backlog, contract=CONTRACT).summary()["goal_status"], "in_progress")

    def test_partial_plan_can_execute_and_read_only_work_can_be_delivery(self):
        backlog = plan([task("AUDIT", role="repo_map_agent")], [delivery("R1", "AUDIT")])
        graph = TaskGraph(backlog, contract=CONTRACT)
        self.assertEqual(graph.ready_task_ids, ["AUDIT"])
        self.assertEqual(graph.unassigned_requirement_ids, ["R2"])
        # The graph validates explicit responsibility, not semantic sufficiency.
        self.assertEqual(graph.planner_view()["requirements"][0]["delivery_task_ids"], ["AUDIT"])

    def test_rejects_invalid_delivery_contracts(self):
        invalid = [None, {}, [delivery("R1")], [delivery("R1", "MISSING")],
                   [delivery("MISSING", "A")], [delivery("R2", "A")],
                   [delivery("R1", "A"), delivery("R1", "A")],
                   [delivery("R1", "A", "A")],
                   [{**delivery("R1", "A"), "rationale": " "}]]
        for rows in invalid:
            with self.subTest(rows=rows), self.assertRaises(TaskGraphError):
                TaskGraph({**plan([task("A")]), "requirement_delivery": rows}, contract=CONTRACT)
        unbound = task("A")
        unbound["acceptance_bindings"] = []
        with self.assertRaisesRegex(TaskGraphError, "acceptance binding"):
            TaskGraph(plan([unbound], [delivery("R1", "A")]), contract=CONTRACT)

    def test_additive_delivery_and_hash_do_not_mutate_prior_plan(self):
        backlog = plan([task("A"), task("B")], [delivery("R1", "A")])
        before = deepcopy(backlog)
        graph = TaskGraph(backlog, contract=CONTRACT)
        candidate = apply_requirement_delivery(backlog, [delivery("R1", "B", "A")])
        self.assertEqual(backlog, before)
        self.assertNotEqual(TaskGraph(candidate, contract=CONTRACT).plan_sha256, graph.plan_sha256)
        candidate["requirement_delivery"][0]["task_ids"].reverse()
        digest = TaskGraph(candidate, contract=CONTRACT).plan_sha256
        candidate["items"][0]["backlog_status"] = "done"
        candidate["requirement_delivery"][0]["task_ids"].reverse()
        self.assertEqual(TaskGraph(candidate, contract=CONTRACT).plan_sha256, digest)
        with self.assertRaisesRegex(TaskGraphError, "remove existing"):
            apply_requirement_delivery(candidate, [delivery("R1", "B")])

    def test_gap_is_retained_and_clarification_completion_is_not_authorization(self):
        authority = {"semantic_authority": {"requirements": CONTRACT["requirements"], "semantic_gaps": [{
            "gap_id": "G1", "statement": "Public behavior is unresolved", "status": "open",
        }]}}
        backlog = plan([task("SEMANTIC", status="done", role="semantic_architecture_agent"),
                        task("A", deps=["SEMANTIC"])], [delivery("R1", "A")])
        contract = task_graph_contract(backlog, authority)
        self.assertEqual(contract["semantic_gaps"], authority["semantic_authority"]["semantic_gaps"])
        graph = TaskGraph(backlog, contract=contract)
        self.assertEqual(graph.ready_task_ids, [])
        self.assertEqual(graph.open_semantic_gap_ids, ["G1"])
        self.assertEqual(graph.summary()["goal_status"], "blocked")
        self.assertEqual(graph.planner_view()["semantic_gaps"][0]["status"], "open")
        contract["semantic_gaps"][0]["status"] = "resolved"
        with self.assertRaisesRegex(TaskGraphError, "resolution evidence"):
            TaskGraph(backlog, contract=contract)

    def test_version_boundary_is_explicit_and_legacy_plan_is_not_rewritten(self):
        legacy = {"items": [task("A", status="done"), task("B", requirement="R2", status="done")]}
        original = deepcopy(legacy)
        graph = TaskGraph(legacy, contract=fixtures.CONTRACT)
        self.assertEqual(graph.summary()["coverage_mode"], "legacy_contributions")
        self.assertEqual(legacy, original)
        for value in ({**legacy, "requirement_delivery": []},
                      {**legacy, "task_graph_schema_version": "task_graph.v999"}):
            with self.assertRaises(TaskGraphError):
                TaskGraph(value, contract=fixtures.CONTRACT)
        with self.assertRaises(TaskGraphError):
            TaskGraph(plan(), contract=fixtures.CONTRACT)

    def test_delivery_only_proposal_and_unknown_version_are_checked(self):
        proposal = {"milestone_id": "M-GRAPH", "tasks": [], "task_graph_schema_version": TASK_GRAPH_V2,
                    "requirement_delivery": [delivery("R1", "A")]}
        self.assertEqual(normalize_task_proposal(proposal)["tasks"], [])
        for altered in ({**proposal, "requirement_delivery": []},
                        {**proposal, "task_graph_schema_version": "task_graph.v1"},
                        {**proposal, "task_graph_schema_version": "task_graph.v999"}):
            with self.assertRaises(ValueError):
                normalize_task_proposal(altered)

    def test_inflight_planning_and_changed_verification_cannot_reuse_old_readiness(self):
        backlog = plan([task("A", status="done"), task("B", requirement="R2", status="done")],
                       [delivery("R1", "A"), delivery("R2", "B")])
        digest = TaskGraph(backlog, contract=CONTRACT).plan_sha256
        backlog["items"][0]["task_delta_verification_command"] = ["python3", "-m", "unittest"]
        self.assertNotEqual(TaskGraph(backlog, contract=CONTRACT).plan_sha256, digest)
        backlog["items"].append({"task_id": "PLANNER", "task_kind": "decompose_backlog"})
        graph = TaskGraph(backlog, contract=CONTRACT, inflight_task_ids=["PLANNER"])
        self.assertEqual(graph.summary()["goal_status"], "in_progress")

    def test_planner_excerpt_bounds_delivery_and_gap_evidence(self):
        backlog = plan([task(str(i)) for i in range(20)], [delivery("R1", *(str(i) for i in range(20)))])
        contract = deepcopy(CONTRACT)
        contract["semantic_gaps"] = [{"gap_id": f"G{i}", "status": "resolved", "statement": "x" * 1000,
            "resolved_by_role": "operator", "resolution_evidence": ["e" * 1000] * 20} for i in range(20)]
        view = TaskGraph(backlog, contract=contract).planner_view(max_nodes=2, excerpt_chars=20)
        self.assertEqual(view["requirements"][0]["omitted_delivery_task_count"], 18)
        self.assertEqual(view["omitted_semantic_gap_count"], 18)
        self.assertEqual(view["semantic_gaps"][0]["omitted_evidence_count"], 18)
        self.assertLess(len(json.dumps(view)), 5000)


class DeliverySchedulerTests(unittest.TestCase):
    scheduler = fixtures.TaskGraphSchedulerTests.scheduler
    respond = fixtures.TaskGraphSchedulerTests.respond

    def setUp(self):
        fixtures.TaskGraphSchedulerTests.setUp(self)
        self.backlog.write_text(json.dumps(plan()))
        _write_agent_pool_with_agent_roles(self.pool, [
            ("agent-planner", "task_planner"), ("agent-map", "repo_map_agent"),
            ("agent-worker-a", "implementation_worker"), ("agent-worker-b", "implementation_worker"),
        ])

    def propose(self, scheduler, tasks, deliveries=(), **overrides):
        return fixtures.TaskGraphSchedulerTests.propose(self, scheduler, tasks,
            **{"task_graph_schema_version": TASK_GRAPH_V2, "requirement_delivery": list(deliveries), **overrides})

    def test_exploration_to_remaining_delivery_real_scheduler_loop_and_restart(self):
        scheduler = self.scheduler()
        scheduler.dispatch_ready()
        mapping = task("MAP", role="repo_map_agent")
        mapping["requirement_ids"] += ["R2"]
        mapping["acceptance_bindings"][0]["requirement_ids"] += ["R2"]
        self.propose(scheduler, [mapping, task("A", deps=["MAP"])], [delivery("R1", "A")])
        scheduler.dispatch_ready()
        self.respond(scheduler, "MAP")
        scheduler.dispatch_ready()
        self.respond(scheduler, "A")
        retained = deepcopy([item for item in scheduler.state["backlog"]["items"] if item["task_id"] in {"MAP", "A"}])
        scheduler = self.scheduler()
        self.assertEqual(scheduler._task_graph().unassigned_requirement_ids, ["R2"])
        scheduler.dispatch_ready()
        context = self.propose(scheduler, [task("B", requirement="R2", deps=["MAP"])], [delivery("R2", "B")])
        self.assertEqual(context["task_graph"]["requirements"][1]["contributing_task_ids"], ["MAP"])
        self.assertTrue(context["proposal_contract"]["requirement_delivery_required"])
        scheduler = self.scheduler()
        scheduler.dispatch_ready()
        self.respond(scheduler, "B")
        scheduler.dispatch_ready()
        self.assertEqual(scheduler.state["inflight_attempts"], [])
        self.assertEqual(scheduler._task_graph().summary()["goal_status"], "awaiting_acceptance")
        self.assertEqual([item for item in scheduler.state["backlog"]["items"] if item["task_id"] in {"MAP", "A"}], retained)
        with patch.object(scheduler, "_complete_final_candidate_verification", return_value={
            "final_candidate_verification_status": "failed",
        }):
            self.assertEqual(scheduler.complete_verified_backlog(10)["milestone_status"], "final_verification_failed")

    def test_invalid_delivery_rejects_entire_proposal_with_consistent_report(self):
        scheduler = self.scheduler()
        scheduler.dispatch_ready()
        self.propose(scheduler, [task("A")], [delivery("R2", "A")])
        self.assertNotIn("A", scheduler._task_graph().tasks)
        self.assertEqual(scheduler.state["backlog"]["requirement_delivery"], [])
        result = scheduler.state["steps"][-1]["result"]
        self.assertEqual(result["decomposition_status"], "rejected")
        self.assertEqual(result["validation_status"], "rejected")
        self.assertEqual(result["task_status"], "blocked")

    def test_binding_existing_done_tasks_does_not_fabricate_new_tasks(self):
        scheduler = self.scheduler()
        scheduler.dispatch_ready()
        self.propose(scheduler, [task("A"), task("B", requirement="R2")])
        scheduler.dispatch_ready()
        self.respond(scheduler, "A")
        self.respond(scheduler, "B")
        scheduler.dispatch_ready()
        self.propose(scheduler, [], [delivery("R1", "A"), delivery("R2", "B")])
        self.assertEqual(scheduler.state["steps"][-1]["result"]["generated_task_count"], 0)
        self.assertEqual(self.scheduler()._task_graph().summary()["goal_status"], "awaiting_acceptance")

    def test_supplemental_delivery_reopens_readiness_without_rewriting_done_task(self):
        scheduler = self.scheduler()
        scheduler.dispatch_ready()
        self.propose(scheduler, [task("A")], [delivery("R1", "A")])
        scheduler.dispatch_ready()
        self.respond(scheduler, "A")
        scheduler.dispatch_ready()
        self.propose(scheduler, [task("B", deps=["A"]), task("C", requirement="R2")],
                     [delivery("R1", "A", "B"), delivery("R2", "C")])
        self.assertEqual(scheduler._task_by_id("A")["backlog_status"], "done")
        self.assertEqual(self.scheduler()._task_graph().planner_view()["requirements"][0]["work_status"], "incomplete")

    def test_published_but_unadopted_revision_is_replayed_once_after_crash(self):
        scheduler = self.scheduler()
        scheduler.dispatch_ready()
        original = scheduler_module.record_task_graph_revision

        def fail_after_publication(*args, **kwargs):
            original(*args, **kwargs)
            raise OSError("simulated process interruption after publication")

        with patch.object(scheduler_module, "record_task_graph_revision", side_effect=fail_after_publication):
            with self.assertRaisesRegex(OSError, "interruption"):
                self.propose(scheduler, [task("A")], [delivery("R1", "A")])
        restored = self.scheduler()
        self.assertNotIn("A", restored._task_graph().tasks)
        restored.collect_ready_results()
        self.assertEqual([item["task_id"] for item in restored.state["backlog"]["items"]].count("A"), 1)
        self.assertEqual(len(restored.state["task_graph_revisions"]), 1)
        restored.collect_ready_results()
        self.assertEqual(len(self.scheduler().state["task_graph_revisions"]), 1)

    def test_attempt_contract_change_is_rejected_but_unrelated_append_is_not(self):
        scheduler = self.scheduler()
        scheduler.dispatch_ready()
        self.propose(scheduler, [task("A"), task("B")], [delivery("R1", "A", "B")])
        scheduler.dispatch_ready()
        # In-memory mutation is an invalid route edit; never accepts old output.
        scheduler._task_by_id("A")["objective"] = "Different work"
        self.respond(scheduler, "A")
        self.assertEqual(scheduler.state["steps"][-1]["result"]["failure_category"], "task_graph_authority_changed")
        scheduler.state["backlog"]["items"].append(task("UNRELATED", requirement="R2"))
        self.respond(scheduler, "B")
        self.assertEqual(scheduler._task_by_id("B")["backlog_status"], "done")

    def test_crash_before_adoption_state_write_restores_old_plan_and_recollects(self):
        scheduler = self.scheduler()
        scheduler.dispatch_ready()
        with patch.object(scheduler, "_write_state", side_effect=OSError("adoption write interrupted")):
            with self.assertRaisesRegex(OSError, "interrupted"):
                self.propose(scheduler, [task("A")], [delivery("R1", "A")])
        restored = self.scheduler()
        self.assertNotIn("A", restored._task_graph().tasks)
        restored.collect_ready_results()
        self.assertEqual(self.scheduler()._task_graph().delivery["R1"]["task_ids"], ["A"])

    def test_unbound_v2_recovery_is_explicitly_not_a_ledger_decision(self):
        # The initial contract can run without fabricating a decision ledger binding.
        unbound_run = self.root / "unbound-run"
        def create():
            return scheduler_module.TwoPhaseFileScheduler(
                self.pool, self.backlog, unbound_run, clock=self.clock,
                auto_decompose=True, decomposition_milestone_id="M-GRAPH",
                decomposition_max_waves=3,
            )
        scheduler = create()
        scheduler.dispatch_ready()
        self.propose(scheduler, [task("A")], [delivery("R1", "A")])
        restored = create()
        self.assertIsNone(restored.decision_binding)
        self.assertIsNone(restored.state["task_graph_revisions"][0]["decision_id"])
        self.assertIn("contract", restored.state["task_graph_revisions"][0])
        self.assertEqual(restored._task_graph().delivery["R1"]["task_ids"], ["A"])

    def test_v2_fake_adapter_and_real_prompt_use_versioned_delivery_shape(self):
        scheduler = self.scheduler()
        scheduler.dispatch_ready()
        inflight = scheduler.state["inflight_attempts"][0]
        message = json.loads(Path(inflight["outbox_path"]).with_name("inbox.jsonl").read_text().splitlines()[-1])
        proposal = FakeRuntimeAdapter().run(message)["output"]["task_proposal"]
        self.respond(scheduler, inflight["task_id"], proposal=proposal)
        self.assertEqual(scheduler.state["steps"][-1]["result"]["decomposition_status"], "applied")
        prompt = CodexRuntimeAdapter()._build_planner_prompt(message)
        example = json.loads(prompt.split("The JSON object must match this planner result shape:\n", 1)[1].splitlines()[0])
        self.assertEqual(example["output"]["task_proposal"]["task_graph_schema_version"], TASK_GRAPH_V2)
        self.assertIn("requirement_delivery", example["output"]["task_proposal"])


class DeliveryIntegrationTests(unittest.TestCase):
    def test_real_git_integration_controls_dependent_baseline(self):
        for mode in ("verified", "verification_failed", "not_integrated"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                repo = root / "repo"
                _init_git_repo(repo)
                source_head = _git_rev_parse(repo, "HEAD")
                tasks = [task("A"), task("B", requirement="R2", deps=["A"])]
                for item in tasks:
                    item["write_scope"] = ["generated/"]
                backlog = root / "backlog.json"
                backlog.write_text(json.dumps(plan(tasks, [delivery("R1", "A"), delivery("R2", "B")])))
                (root / "taskpack.yaml").write_text(json.dumps({
                    "original_goal": CONTRACT["goal"],
                    "semantic_authority": {"requirements": CONTRACT["requirements"]},
                }))
                pool = root / "agent_pool.json"
                _write_agent_pool_with_agent_roles(pool, [("worker", "implementation_worker")])
                verify = [sys.executable, "-c", "from pathlib import Path; assert Path('generated/a.txt').read_text() == 'accepted A'"]
                if mode == "verification_failed":
                    verify = [sys.executable, "-c", "raise SystemExit(1)"]
                args = dict(clock=FixedClock(), project_root=repo, max_attempts=1,
                            integrate_accepted_patch=mode != "not_integrated", integration_verification_command=verify)
                scheduler = scheduler_module.TwoPhaseFileScheduler(pool, backlog, root / "run", **args)
                scheduler.dispatch_ready()
                first = scheduler.state["inflight_attempts"][0]
                target = Path(first["worktree_path"]) / "generated/a.txt"
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text("accepted A")
                _append_runtime_result(first["outbox_path"], first["message_id"], "A",
                    first["attempt_id"], first["lease_id"], "completed", ["generated/a.txt"])
                result = scheduler.collect_ready_results()["results"][0]
                scheduler = scheduler_module.TwoPhaseFileScheduler(pool, backlog, root / "run", **args)
                dispatch = scheduler.dispatch_ready()
                if mode == "verified":
                    self.assertEqual(result["task_status"], "done")
                    self.assertEqual(dispatch["dispatched_task_ids"], ["B"])
                    second = scheduler.state["inflight_attempts"][0]
                    self.assertEqual(second["integration_base_sha"], result["integration_baseline_commit_sha"])
                    self.assertEqual((Path(second["worktree_path"]) / "generated/a.txt").read_text(), "accepted A")
                    _append_runtime_result(second["outbox_path"], second["message_id"], "B",
                        second["attempt_id"], second["lease_id"], "completed", [])
                    self.assertEqual(scheduler.collect_ready_results()["results"][0]["task_status"], "done")
                else:
                    self.assertEqual(result["task_status"], "blocked")
                    self.assertEqual(dispatch["dispatched_task_ids"], [])
                    self.assertEqual(scheduler._task_graph().statuses["B"], "dependency_blocked")
                self.assertEqual(_git_rev_parse(repo, "HEAD"), source_head)
                self.assertEqual(_git_status_short(repo), "")


if __name__ == "__main__":
    unittest.main()
