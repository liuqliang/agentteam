import hashlib
import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from agentteam_runtime.decision_ledger import DecisionLedger
from agentteam_runtime.decision_runtime import (
    DecisionRuntimeError,
    load_run_decision_binding,
    publish_run_decision_binding,
    record_task_graph_revision,
    restore_task_graph_decisions,
)
from agentteam_runtime.planner_context import build_planner_context
from agentteam_runtime.m0_runtime import FakeRuntimeAdapter
from agentteam_runtime.task_graph import TaskGraph, TaskGraphError, load_task_graph_contract
from agentteam_runtime.task_proposal import normalize_task_proposal
from agentteam_runtime.two_phase_scheduler import TwoPhaseFileScheduler

try:
    from .m0_runtime_test_support import (
        FixedClock,
        _append_runtime_result,
        _append_runtime_result_with_output,
        _backlog_task,
        _write_agent_pool_with_agent_roles,
        _write_backlog,
    )
except ImportError:
    from m0_runtime_test_support import (
        FixedClock,
        _append_runtime_result,
        _append_runtime_result_with_output,
        _backlog_task,
        _write_agent_pool_with_agent_roles,
        _write_backlog,
    )


CONTRACT = {
    "goal": "Implement both capabilities and verify their combination.",
    "requirements": [
        {"requirement_id": "R1", "statement": "First capability works."},
        {"requirement_id": "R2", "statement": "Second capability works with the first."},
    ],
}


def task(task_id, *, deps=(), requirement="R1", status="ready"):
    item = _backlog_task(task_id, [], status=status, depends_on=deps)
    item.update({
        "milestone_id": "M-GRAPH",
        "requirement_ids": [requirement],
        "acceptance_criteria": [f"Verify {task_id}."],
        "acceptance_bindings": [{
            "criterion": f"Verify {task_id}.", "requirement_ids": [requirement],
        }],
    })
    return item


def publish_authority(root, run_dir):
    frozen = root / "frozen"
    frozen.mkdir()
    (frozen / "manifest.json").write_text(json.dumps({"digest_sha256": "a" * 64}))
    record = {
        "schema_version": "decision_record.v1", "decision_id": "DEC-goal",
        "revision": 1, "decision_kind": "direction", "subject": "project_direction",
        "authority_level": "L2", "parent_decision_id": None,
        "supersedes_decision_id": None, "statement": CONTRACT["goal"],
        "selected_option": "bounded_implementation", "alternatives": [],
        "rationale": "Exercise authorized additive planning.", "scope": ["runtime"],
        "expected_outcome": "Both requirements are implemented and verified.",
        "acceptance_refs": ["verification-command"], "status": "active",
        "created_at": "2026-09-06T00:00:00Z", "created_by": "operator",
        "previous_revision_sha256": None,
    }
    return publish_run_decision_binding(root, frozen, run_dir, {
        "taskpack_id": "graph-pilot",
        "decision_contract": {
            "schema_version": "taskpack_decision_contract.v1",
            "root_decision_id": "DEC-goal", "decisions": [record], "task_bindings": {},
        },
    }, task_ids=[])


class TaskGraphTests(unittest.TestCase):
    def test_dependency_edges_do_not_follow_requirement_contributions(self):
        backlog = {"items": [task("A"), task("B"), task("C", deps=["A", "B"], requirement="R2")]}
        graph = TaskGraph(backlog, contract=CONTRACT)
        self.assertEqual(graph.ready_task_ids, ["A", "B"])
        self.assertEqual(graph.statuses["C"], "waiting")
        backlog["items"][0]["backlog_status"] = "done"
        graph = TaskGraph(backlog, contract=CONTRACT, inflight_task_ids=["B"])
        self.assertEqual(graph.ready_task_ids, [])
        self.assertEqual(graph.unmet_dependencies["C"], ["B"])
        backlog["items"][1]["backlog_status"] = "blocked"
        self.assertEqual(TaskGraph(backlog).statuses["C"], "dependency_blocked")
        backlog["items"][1]["backlog_status"] = "done"
        self.assertEqual(TaskGraph(backlog).ready_task_ids, ["C"])
        self.assertNotIn("C", TaskGraph(backlog, inflight_task_ids=["B"]).ready_task_ids)

    def test_rejects_invalid_graphs(self):
        cases = [
            ([task("A"), task("A")], "duplicate task_id"),
            ([task("A", deps=["missing"])], "unknown dependency"),
            ([task("A", deps=["B"]), task("B", deps=["A"])], "cycle"),
            ([task("A", requirement="missing")], "unknown requirement_id"),
        ]
        for items, error in cases:
            with self.subTest(error=error), self.assertRaisesRegex(TaskGraphError, error):
                TaskGraph({"items": items}, contract=CONTRACT)

    def test_hash_tracks_plan_not_progress_control_tasks_or_decision_projection(self):
        backlog = {"items": [task("A"), task("B", deps=["A"])]}
        digest = TaskGraph(backlog, contract=CONTRACT).plan_sha256
        backlog["items"][0]["backlog_status"] = "done"
        backlog["items"].append({"task_id": "PLANNER", "task_kind": "decompose_backlog"})
        self.assertEqual(TaskGraph(backlog, contract=CONTRACT, inflight_task_ids=["B"],
                                   decision_ids={"A": "DEC-x"}).plan_sha256, digest)
        backlog["items"][1]["depends_on"] = []
        self.assertNotEqual(TaskGraph(backlog, contract=CONTRACT).plan_sha256, digest)

    def test_declared_requirements_are_not_accepted_by_child_counts(self):
        backlog = {"items": [task("A", status="done")]}
        graph = TaskGraph(backlog, contract=CONTRACT)
        self.assertEqual(graph.summary()["goal_status"], "planning_gap")
        self.assertEqual(graph.unassigned_requirement_ids, ["R2"])
        backlog["items"].append(task("B", requirement="R2", status="done"))
        graph = TaskGraph(backlog, contract=CONTRACT)
        self.assertEqual(graph.summary()["goal_status"], "awaiting_acceptance")
        self.assertEqual(graph.planner_view()["requirements"][0]["work_status"], "awaiting_acceptance")

    def test_planner_context_is_bounded_and_processed_failure_is_not_completed(self):
        contract = deepcopy(CONTRACT)
        contract["requirements"] += [
            {"requirement_id": f"R{i}", "statement": "x" * 1000} for i in range(3, 90)
        ]
        graph = TaskGraph({"items": [task(str(i)) for i in range(70)]}, contract=contract)
        view = graph.planner_view(max_nodes=4, excerpt_chars=20)
        self.assertEqual(len(view["nodes"]), 4)
        self.assertEqual(view["omitted_task_count"], 66)
        self.assertEqual(len(view["unassigned_requirement_ids"]), 4)
        self.assertGreater(view["omitted_unassigned_requirement_count"], 0)
        self.assertLessEqual(len(json.dumps(view)), 5000)
        state = {
            "backlog": {"items": [task("FAILED", status="blocked"), task("DONE", status="done")]},
            "steps": [{"task_id": "FAILED", "step_status": "processed"}],
        }
        context = build_planner_context({"agents": []}, state, "M-GRAPH", "repo_map_agent")
        self.assertEqual(context["completed_task_ids"], ["DONE"])

    def test_loads_contract_with_nested_backlog_path(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "inputs").mkdir()
            backlog = _write_backlog(root / "inputs", [], tasks=[])
            (root / "taskpack.yaml").write_text(json.dumps({
                "original_goal": CONTRACT["goal"],
                "semantic_authority": {"requirements": CONTRACT["requirements"]},
                "files": {"backlog": "inputs/backlog.json"},
            }))
            self.assertEqual(load_task_graph_contract(backlog, {"items": []}), CONTRACT)

    def test_proposal_preserves_bindings_and_rejects_silent_goal_rewrites(self):
        proposal = {"milestone_id": "M-GRAPH", "tasks": [task("A")]}
        normalized = normalize_task_proposal(proposal)
        self.assertEqual(normalized["tasks"][0]["acceptance_bindings"], task("A")["acceptance_bindings"])
        for field in ("removed_task_ids", "updated_tasks", "goal", "semantic_authority"):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "only add work"):
                normalize_task_proposal({**proposal, field: []})
        proposal["tasks"][0]["acceptance_bindings"][0]["criterion"] = "not declared"
        with self.assertRaisesRegex(ValueError, "task criterion"):
            normalize_task_proposal(proposal)


class TaskGraphSchedulerTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.run_dir = self.root / "runs" / "graph-pilot"
        self.binding = publish_authority(self.root, self.run_dir)
        self.backlog = _write_backlog(self.root, [], tasks=[])
        (self.root / "taskpack.yaml").write_text(json.dumps({
            "original_goal": CONTRACT["goal"],
            "semantic_authority": {"requirements": CONTRACT["requirements"]},
        }))
        self.pool = self.root / "agent_pool.json"
        _write_agent_pool_with_agent_roles(self.pool, [
            ("agent-planner", "task_planner"),
            ("agent-worker-a", "repo_map_agent"),
            ("agent-worker-b", "repo_map_agent"),
        ])
        self.clock = FixedClock()

    def scheduler(self):
        return TwoPhaseFileScheduler(
            self.pool, self.backlog, self.run_dir, clock=self.clock,
            auto_decompose=True, decomposition_milestone_id="M-GRAPH",
            decomposition_max_waves=3,
        )

    def respond(self, scheduler, task_id, *, proposal=None, status="completed"):
        inflight = next(item for item in scheduler.state["inflight_attempts"] if item["task_id"] == task_id)
        args = (
            inflight["outbox_path"], inflight["message_id"], task_id,
            inflight["attempt_id"], inflight["lease_id"], status, [],
        )
        if proposal is None:
            _append_runtime_result(*args)
        else:
            _append_runtime_result_with_output(*args, {"task_proposal": proposal})
        return scheduler.collect_ready_results()

    def propose(self, scheduler, tasks, **overrides):
        planner = next(item for item in scheduler.state["inflight_attempts"] if item["task_id"].startswith("DECOMPOSE-"))
        source = scheduler._task_by_id(planner["task_id"])
        context = json.loads(Path(source["planner_context_path"]).read_text())
        proposal = {
            "milestone_id": "M-GRAPH", "tasks": tasks,
            "base_plan_sha256": context["proposal_contract"]["base_plan_sha256"],
            "rationale": "Build the available capability first, then fill the remaining goal gap.",
            **overrides,
        }
        self.respond(scheduler, planner["task_id"], proposal=proposal)
        return context

    def test_parallel_dependency_execution_restart_and_second_wave(self):
        scheduler = self.scheduler()
        scheduler.dispatch_ready()
        first = self.propose(scheduler, [task("A"), task("B"), task("C", deps=["A", "B"])])
        self.assertEqual(first["task_graph"]["unassigned_requirement_ids"], ["R1", "R2"])
        self.assertEqual(len(scheduler.state["task_graph_revisions"]), 1)
        first_decision = scheduler.state["task_graph_revisions"][0]["decision_id"]
        scheduler.dispatch_ready()
        self.assertEqual({item["task_id"] for item in scheduler.state["inflight_attempts"]}, {"A", "B"})
        self.assertEqual(first["task_graph"]["full_state_path"], str(scheduler.state_path))
        dispatched = scheduler.state["inflight_attempts"][0]
        inbox = Path(dispatched["outbox_path"]).with_name("inbox.jsonl")
        message = json.loads(inbox.read_text().splitlines()[-1])
        self.assertEqual(message["payload"]["acceptance_criteria"], task(dispatched["task_id"])["acceptance_criteria"])
        self.assertEqual(message["payload"]["requirement_ids"], ["R1"])
        digest = scheduler.summary()["task_graph"]["plan_sha256"]
        scheduler = self.scheduler()
        self.assertEqual(scheduler.summary()["task_graph"]["plan_sha256"], digest)
        self.assertEqual(scheduler._decision_for_task("A"), first_decision)
        self.respond(scheduler, "A")
        self.assertEqual(scheduler._task_graph().ready_task_ids, [])
        self.respond(scheduler, "B")
        scheduler.dispatch_ready()
        self.assertEqual([item["task_id"] for item in scheduler.state["inflight_attempts"]], ["C"])
        self.respond(scheduler, "C")
        scheduler.dispatch_ready()
        second = self.propose(scheduler, [task("D", deps=["C"], requirement="R2")])
        self.assertEqual(second["task_graph"]["unassigned_requirement_ids"], ["R2"])
        self.assertTrue({"A", "B", "C"}.issubset(second["completed_task_ids"]))
        self.assertEqual(len(scheduler.state["task_graph_revisions"]), 2)
        scheduler = self.scheduler()
        scheduler.dispatch_ready()
        self.respond(scheduler, "D")
        scheduler.dispatch_ready()
        self.assertEqual(scheduler.state["inflight_attempts"], [])
        self.assertEqual(scheduler.summary()["task_graph"]["goal_status"], "awaiting_acceptance")
        self.assertEqual(scheduler.complete_verified_backlog(10)["milestone_status"], "completed")
        revisions = list((self.run_dir / "contracts" / "task_graph").glob("*.json"))
        self.assertEqual(len(revisions), 2)
        decisions = [item for item in DecisionLedger(self.root).latest_decisions() if item["subject"] == "task_split"]
        self.assertEqual(len(decisions), 2)
        self.assertTrue(all(item["created_by"] == "agent-planner" for item in decisions))
        self.assertEqual(load_run_decision_binding(self.run_dir)["task_bindings"], {})

    def test_stale_proposal_is_rejected_without_adopting_tasks_or_decisions(self):
        scheduler = self.scheduler()
        scheduler.dispatch_ready()
        scheduler.state["backlog"]["items"].append(task("OTHER", status="done"))
        self.propose(scheduler, [task("A")])
        self.assertNotIn("A", scheduler._task_graph().tasks)
        self.assertEqual(scheduler.state.get("task_graph_revisions", []), [])
        self.assertEqual(scheduler.state["steps"][-1]["result"]["failure_category"], "invalid_task_proposal")

    def test_unknown_requirement_and_missing_rationale_are_rejected(self):
        for tasks, overrides in (([task("A", requirement="unknown")], {}), ([task("A")], {"rationale": " "})):
            with self.subTest(overrides=overrides):
                scheduler = self.scheduler()
                scheduler.dispatch_ready()
                self.propose(scheduler, tasks, **overrides)
                self.assertNotIn("A", scheduler._task_graph().tasks)
                self.assertEqual(scheduler.state.get("task_graph_revisions", []), [])
                # Re-arm the same planner for the second independent rejection.
                for item in scheduler.state["backlog"]["items"]:
                    item["backlog_status"] = "ready"
                    item["blockers"] = []
                scheduler._write_state()

    def test_failure_does_not_release_dependency_or_complete_goal(self):
        scheduler = self.scheduler()
        scheduler.dispatch_ready()
        self.propose(scheduler, [task("A"), task("B", deps=["A"], requirement="R2")])
        scheduler.dispatch_ready()
        self.respond(scheduler, "A", status="failed")
        self.assertNotIn("B", scheduler._task_graph().ready_task_ids)
        completion = scheduler.complete_verified_backlog(3)
        self.assertEqual(completion["milestone_status"], "incomplete")
        self.assertEqual(completion["reason"], "task_graph_incomplete")

    def test_fake_planner_obeys_graph_revision_and_requirement_contract(self):
        scheduler = self.scheduler()
        scheduler.dispatch_ready()
        planner = scheduler.state["inflight_attempts"][0]
        inbox = Path(planner["outbox_path"]).with_name("inbox.jsonl")
        message = json.loads(inbox.read_text().splitlines()[-1])
        result = FakeRuntimeAdapter().run(message)
        self.respond(scheduler, planner["task_id"], proposal=result["output"]["task_proposal"])
        self.assertEqual(len(scheduler.state.get("task_graph_revisions", [])), 1)
        self.assertEqual(scheduler._task_graph().unassigned_requirement_ids, ["R2"])

    def test_unassigned_requirement_prevents_goal_completion(self):
        scheduler = self.scheduler()
        completion = scheduler.complete_verified_backlog(0)
        self.assertEqual(completion["reason"], "unassigned_requirements")
        self.assertEqual(completion["milestone_status"], "incomplete")

    def test_done_graph_does_not_bypass_final_verification_failure(self):
        scheduler = self.scheduler()
        scheduler.dispatch_ready()
        self.propose(scheduler, [task("A"), task("B", requirement="R2")])
        scheduler.dispatch_ready()
        self.respond(scheduler, "A")
        self.respond(scheduler, "B")
        self.assertEqual(scheduler._task_graph().summary()["goal_status"], "awaiting_acceptance")
        with patch.object(scheduler, "_complete_final_candidate_verification", return_value={
            "final_candidate_verification_status": "failed",
        }) as verify:
            completion = scheduler.complete_verified_backlog(5)
        verify.assert_called_once_with(5)
        self.assertEqual(completion["milestone_status"], "final_verification_failed")

    def test_restored_backlog_must_match_adopted_task_structure(self):
        scheduler = self.scheduler()
        scheduler.dispatch_ready()
        self.propose(scheduler, [task("A")])
        scheduler._task_by_id("A")["objective"] = "An unapproved route change."
        scheduler._write_state()
        with self.assertRaisesRegex(DecisionRuntimeError, "backlog conflicts"):
            self.scheduler()

    def test_goal_binding_requires_criteria_for_every_claimed_requirement(self):
        scheduler = self.scheduler()
        scheduler.dispatch_ready()
        candidate = task("A")
        candidate["requirement_ids"] = ["R1", "R2"]
        self.propose(scheduler, [candidate])
        self.assertNotIn("A", scheduler._task_graph().tasks)
        self.assertEqual(scheduler.state["steps"][-1]["result"]["failure_category"], "invalid_task_proposal")

    def test_revision_publication_is_idempotent_and_contract_is_ledger_bound(self):
        args = {
            "run_dir": self.run_dir, "task_id": "PLANNER", "attempt_id": "ATTEMPT-001",
            "created_at": self.clock.now(), "created_by": "agent-planner",
            "base_plan_sha256": "a" * 64, "plan_sha256": "b" * 64,
            "added_tasks": [task("A")], "rationale": "Start the first capability.",
        }
        first = record_task_graph_revision(self.binding, **args)
        second = record_task_graph_revision(self.binding, **{**args, "created_at": self.clock.now()})
        self.assertEqual(first, second)
        restored = restore_task_graph_decisions(self.binding, [first])
        self.assertEqual(restored["task_bindings"]["A"], first["decision_id"])
        path = Path(first["contract_path"])
        contract = json.loads(path.read_text())
        contract["added_tasks"][0]["objective"] = "An unauthorized replacement."
        path.write_text(json.dumps(contract))
        with self.assertRaisesRegex(DecisionRuntimeError, "digest mismatch"):
            restore_task_graph_decisions(self.binding, [first])
        altered = {**first, "contract_sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
        with self.assertRaisesRegex(DecisionRuntimeError, "matching decision artifact"):
            restore_task_graph_decisions(self.binding, [altered])


if __name__ == "__main__":
    unittest.main()
