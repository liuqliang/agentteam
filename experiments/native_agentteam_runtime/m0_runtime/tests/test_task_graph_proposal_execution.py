"""Provider-free proposal execution contracts and command-policy handoff."""

import json
import unittest
from copy import deepcopy
from pathlib import Path

import test_task_graph_delivery as delivery_fixtures

from agentteam_runtime.independent_review import build_review_dispatch_contract
from agentteam_runtime.task_graph import TaskGraph, apply_requirement_delivery, task_plan_node
from agentteam_runtime.task_proposal import normalize_task_proposal
from agentteam_runtime.taskpack import _validate_verification_phase_command
from agentteam_runtime.taskpack_author import _canonicalize_independent_review_routing


CONTRACT = {
    "schema_version": "task_graph.v2", "goal": "Deliver and review R1.",
    "requirements": [{"requirement_id": "R1", "statement": "The behavior works."}],
    "semantic_gaps": [],
}


def task(task_id="VERIFY", **overrides):
    return {
        "task_id": task_id, "milestone_id": "M1",
        "objective": f"Implement and verify {task_id}.",
        "risk_target": "L1", "required_role": "implementation_worker",
        "work_type": "code_implementation", "backlog_status": "ready",
        "depends_on": [], "blockers": [], "read_scope": ["src/"], "write_scope": ["src/"],
        "requirement_ids": ["R1"], "acceptance_criteria": ["R1 works."],
        "acceptance_bindings": [{"criterion": "R1 works.", "requirement_ids": ["R1"]}],
        **overrides,
    }


def reviewer(**overrides):
    return task("REVIEW", required_role="reviewer", work_type="semantic_review",
                review_scope="milestone", depends_on=["A", "B"], write_scope=[],
                required_deliverables=["independent_semantic_review"], **overrides)


def proposal(item):
    return {
        "milestone_id": "M1", "tasks": [deepcopy(item)],
        "task_graph_schema_version": "task_graph.v2", "requirement_delivery": [],
        "rationale": "Add the required checks and independent review.",
    }


def normalize(value):
    return normalize_task_proposal(value, existing_task_ids={"A", "B"},
                                   allowed_roles={"implementation_worker", "reviewer", "code_reviewer"},
                                   allowed_write_scopes=["src/"])


class TaskGraphProposalExecutionTests(unittest.TestCase):
    def test_command_and_work_type_survive_repeated_normalization_and_graph(self):
        original = proposal(task(task_delta_verification_command=["python3", "-m", "unittest", "discover"]))
        before = deepcopy(original)
        normalized = normalize(original)
        self.assertEqual(normalize(normalized), normalized)
        self.assertEqual(original, before)
        item = normalized["tasks"][0]
        for field in ("task_delta_verification_command", "work_type"):
            self.assertEqual(item[field], original["tasks"][0][field])
        backlog = apply_requirement_delivery({
            "task_graph_schema_version": "task_graph.v2", "requirement_delivery": [], "items": [item],
        }, [{"requirement_id": "R1", "task_ids": ["VERIFY"], "rationale": "VERIFY delivers R1."}])
        graph = TaskGraph(backlog, contract=CONTRACT)
        self.assertEqual(graph.tasks["VERIFY"]["task_delta_verification_command"], item["task_delta_verification_command"])
        structural = task_plan_node(item, include_execution_contract=True)
        self.assertEqual(structural["task_delta_verification_command"], item["task_delta_verification_command"])
        self.assertEqual(structural["work_type"], "code_implementation")
        changed = deepcopy(backlog)
        changed["items"][0]["task_delta_verification_command"][-1] = "test_specific_requirement"
        self.assertNotEqual(TaskGraph(changed, contract=CONTRACT).plan_sha256, graph.plan_sha256)
        normalized["tasks"][0]["task_delta_verification_command"].clear()
        self.assertEqual(original, before)

    def test_milestone_review_stays_joint_through_author_routing_and_dispatch_contract(self):
        original = proposal(reviewer())
        normalized = normalize(normalize(original))
        item = normalized["tasks"][0]
        backlog = {"task_graph_schema_version": "task_graph.v2", "requirement_delivery": [],
                   "items": [task("A"), task("B"), item]}
        before = deepcopy(backlog)
        _canonicalize_independent_review_routing({"agents": []}, backlog, review_mode="task")
        self.assertEqual(backlog, before)
        self.assertEqual(TaskGraph(backlog, contract=CONTRACT).tasks["REVIEW"]["review_scope"], "milestone")
        results = [{
            "task_id": identifier, "attempt_id": f"{identifier}-ATTEMPT-001", "milestone_id": "M1",
            "integration_code_state_commit_sha": character * 40,
            "integration_verification_status": "passed", "integration_verification_exit_code": 0,
        } for identifier, character in (("A", "a"), ("B", "b"))]
        dispatch = build_review_dispatch_contract(item, results)
        self.assertEqual(dispatch["schema_version"], "independent_semantic_review.v2")
        self.assertEqual(dispatch["reviewed_task_ids"], ["A", "B"])
        self.assertEqual(dispatch["reviewed_attempt_ids"], ["A-ATTEMPT-001", "B-ATTEMPT-001"])
        self.assertEqual(item["work_type"], "semantic_review")

    def test_task_review_uses_explicit_canonical_fields(self):
        item = reviewer()
        item.update(review_scope="task", work_type="code_review", depends_on=["A"])
        actual = normalize(proposal(item))["tasks"][0]
        dispatch = build_review_dispatch_contract(actual, {
            "task_id": "A", "attempt_id": "A-ATTEMPT-001", "verified_integration_head_sha": "a" * 40,
        })
        self.assertEqual(dispatch["schema_version"], "independent_semantic_review.v1")
        self.assertEqual(dispatch["reviewed_task_id"], "A")
        self.assertEqual(actual["review_scope"], "task")
        self.assertEqual(actual["work_type"], "code_review")

    def test_rejects_malformed_commands_instead_of_silently_removing_them(self):
        invalid = (None, [], "python3 -m unittest", {}, [None], [True], [1],
                   [""], [" "], ["python3", ""], ["python3", "\x00"], ["py\x00thon3"])
        for command in invalid:
            with self.subTest(command=command), self.assertRaisesRegex(ValueError, "task_delta_verification_command"):
                normalize(proposal(task(task_delta_verification_command=command)))

    def test_rejects_task_timeout_and_points_to_existing_run_level_option(self):
        values = (30, 12.5, None, True, False, 0, -1, "30", [], {}, float("inf"), float("nan"))
        for timeout in values:
            with self.subTest(timeout=timeout), self.assertRaisesRegex(ValueError, "run-level integration_verification_timeout_seconds"):
                normalize(proposal(task(task_delta_verification_command=["python3", "-m", "unittest"],
                                        task_delta_verification_timeout_seconds=timeout)))

    def test_command_policy_handoff_rejects_disallowed_executables_and_controller_commands(self):
        cases = [
            (["rm", "-rf", "src/"], False, True),
            (["unknown-verifier"], False, True),
            (["bash", "-c", "true"], False, False),
            (["python3", "-m", "unittest"], False, False),
            (["bash", "-c", "true"], True, True),
            (["python3", "-c", "pass"], True, True),
            (["python3", "-m", "unittest", "discover"], True, False),
            (["make", "test"], False, False),
        ]
        for command, controller_only, rejected in cases:
            with self.subTest(command=command, controller_only=controller_only):
                item = normalize(proposal(task(task_delta_verification_command=command)))["tasks"][0]
                errors = []
                _validate_verification_phase_command(item["task_delta_verification_command"],
                    "task_delta_verification_command", None, errors, controller_only=controller_only)
                self.assertEqual(bool(errors), rejected, errors)

    def test_rejects_controller_lineage_fields_in_v2_proposals(self):
        lineage = {
            "reviewed_task_id": "A", "reviewed_task_ids": ["A", "B"],
            "reviewed_attempt_id": "A-ATTEMPT-001", "reviewed_attempt_ids": ["A-ATTEMPT-001"],
            "reviewed_milestone_id": "M1", "reviewed_code_state": {"commit_sha": "a" * 40},
            "task_or_milestone": "M1",
        }
        for field, value in lineage.items():
            for declared in (value, None):
                with self.subTest(field=field, value=declared), self.assertRaisesRegex(ValueError, "controller-owned"):
                    normalize(proposal({**reviewer(), field: declared}))

    def test_reviewer_scope_cannot_be_missing_invalid_or_silently_downgraded(self):
        for scope in (None, "", "milestone_typo", [], {}):
            with self.subTest(scope=scope), self.assertRaisesRegex(ValueError, "review_scope"):
                normalize(proposal({**reviewer(), "review_scope": scope}))
        item = reviewer()
        del item["review_scope"]
        with self.assertRaisesRegex(ValueError, "explicit review_scope"):
            normalize(proposal(item))
        with self.assertRaisesRegex(ValueError, "exactly one dependency"):
            normalize(proposal({**reviewer(), "review_scope": "task"}))
        with self.assertRaisesRegex(ValueError, "depends_on review targets"):
            normalize(proposal({**reviewer(), "depends_on": []}))

    def test_reviewer_role_and_work_type_must_be_canonical(self):
        for overrides in ({"required_role": "implementation_worker"}, {"required_role": "code_reviewer"},
                          {"work_type": "audit"}, {"work_type": None}, {"work_type": " "}, {"work_type": []}):
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                normalize(proposal({**reviewer(), **overrides}))
        with self.assertRaisesRegex(ValueError, "canonical required_role"):
            normalize(proposal(task(work_type="semantic_review")))

    def test_legacy_normalization_keeps_its_existing_field_policy(self):
        item = reviewer()
        item.update(task_delta_verification_command=[], task_delta_verification_timeout_seconds=-1,
                    reviewed_task_ids=["A", "B"])
        value = {"milestone_id": "M1", "tasks": [item]}
        implicit = normalize(value)
        self.assertEqual(normalize({**value, "task_graph_schema_version": "task_graph.v1"}), implicit)
        for field in ("task_delta_verification_command", "task_delta_verification_timeout_seconds",
                      "review_scope", "work_type", "reviewed_task_ids"):
            self.assertNotIn(field, implicit["tasks"][0])


class TaskGraphProposalAdoptionTests(unittest.TestCase):
    setUp = delivery_fixtures.DeliverySchedulerTests.setUp
    respond = delivery_fixtures.DeliverySchedulerTests.respond
    propose = delivery_fixtures.DeliverySchedulerTests.propose
    scheduler = delivery_fixtures.DeliverySchedulerTests.scheduler

    def test_allowed_command_is_preserved_adopted_and_recovered(self):
        scheduler = self.scheduler()
        scheduler.dispatch_ready()
        before = scheduler._task_graph().plan_sha256
        command = ["python3", "-m", "unittest"]
        proposed = task(milestone_id="M-GRAPH", write_scope=["generated/"],
                        task_delta_verification_command=command)
        self.propose(scheduler, [proposed], [delivery_fixtures.delivery("R1", "VERIFY")])
        self.assertEqual(scheduler.state["steps"][-1]["result"]["decomposition_status"], "applied")
        self.assertNotEqual(scheduler._task_graph().plan_sha256, before)
        adopted = scheduler._task_by_id("VERIFY")
        self.assertEqual(adopted["task_delta_verification_command"], command)
        self.assertNotIn("task_delta_verification_timeout_seconds", adopted)
        revisions = scheduler.state["task_graph_revisions"]
        self.assertEqual(len(revisions), 1)
        contract = json.loads(Path(revisions[0]["contract_path"]).read_text())
        self.assertEqual(contract["added_tasks"][0]["task_delta_verification_command"], command)
        restored = self.scheduler()
        self.assertEqual(restored._task_graph().plan_sha256, scheduler._task_graph().plan_sha256)
        self.assertEqual(restored._task_by_id("VERIFY"), adopted)

    def test_forbidden_command_rejects_without_changing_plan_or_revisions(self):
        scheduler = self.scheduler()
        scheduler.dispatch_ready()
        before = scheduler._task_graph().plan_sha256
        revisions = deepcopy(scheduler.state.get("task_graph_revisions", []))
        deliveries = deepcopy(scheduler.state["backlog"]["requirement_delivery"])
        contracts = list((self.run_dir / "contracts/task_graph").glob("*.json"))
        proposed = task(milestone_id="M-GRAPH", write_scope=["generated/"],
                        task_delta_verification_command=["unknown-verifier"])
        self.propose(scheduler, [proposed], [delivery_fixtures.delivery("R1", "VERIFY")])
        result = scheduler.state["steps"][-1]["result"]
        self.assertEqual(result["decomposition_status"], "rejected")
        self.assertEqual(result["validation_status"], "rejected")
        self.assertEqual(result["failure_category"], "invalid_task_proposal")
        self.assertIn("verification command", result["decomposition_error"])
        self.assertNotIn("VERIFY", scheduler._task_graph().tasks)
        self.assertEqual(scheduler._task_graph().plan_sha256, before)
        self.assertEqual(scheduler.state.get("task_graph_revisions", []), revisions)
        self.assertEqual(scheduler.state["backlog"]["requirement_delivery"], deliveries)
        self.assertEqual(list((self.run_dir / "contracts/task_graph").glob("*.json")), contracts)


if __name__ == "__main__":
    unittest.main()
