import hashlib
import json
import tempfile
import unittest
from pathlib import Path
import sys


RUNTIME_ROOT = Path(__file__).resolve().parents[1]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))

from agentteam_runtime.decision_ledger import DecisionLedger
from agentteam_runtime.completion_summary import build_completion_summary
from agentteam_runtime.follow_up_queue import build_follow_up_queue_summary
from agentteam_runtime.independent_review import (
    IndependentReviewError,
    build_review_dispatch_contract,
    publish_independent_review,
    validate_independent_review,
)
from agentteam_runtime.taskpack import _validate_independent_review_tasks
from agentteam_runtime.two_phase_scheduler import TwoPhaseFileScheduler


class FixedClock:
    def now(self):
        return "2026-08-18T03:00:00Z"


def _decision(decision_id="DEC-implementation"):
    return {
        "schema_version": "decision_record.v1",
        "decision_id": decision_id,
        "revision": 1,
        "decision_kind": "execution",
        "subject": "implementation_route",
        "authority_level": "L2",
        "parent_decision_id": None,
        "supersedes_decision_id": None,
        "statement": "Implement the bounded runtime change.",
        "selected_option": "bounded_implementation",
        "alternatives": [],
        "rationale": "The implementation is within approved authority.",
        "scope": ["runtime"],
        "expected_outcome": "The implementation is independently reviewed.",
        "acceptance_refs": ["taskpack"],
        "status": "active",
        "created_at": "2026-08-18T02:00:00Z",
        "created_by": "taskpack-authority",
        "previous_revision_sha256": None,
    }


def _implementation_result():
    return {
        "task_id": "TASK-IMPLEMENT",
        "milestone_id": "M0",
        "attempt_id": "TASK-IMPLEMENT-ATTEMPT-001",
        "agent_id": "agent-implementation",
        "acceptance_decision_id": "DEC-implementation",
        "integration_code_state_commit_sha": "a" * 40,
        "integration_code_state_artifact_id": "ART-code-implementation",
        "git_object_format": "sha1",
        "integration_verification_status": "passed",
        "integration_verification_exit_code": 0,
        "integration_verification_additions_status": "passed",
        "evidence_status": "complete",
    }


def _review_task():
    return {
        "task_id": "TASK-REVIEW",
        "milestone_id": "M0",
        "required_role": "reviewer",
        "depends_on": ["TASK-IMPLEMENT"],
    }


def _review(contract, recommendation="accept"):
    return {
        "schema_version": "independent_semantic_review.v1",
        "recommendation": recommendation,
        "reviewed_task_id": contract["reviewed_task_id"],
        "reviewed_attempt_id": contract["reviewed_attempt_id"],
        "task_or_milestone": contract["task_or_milestone"],
        "reviewed_code_state": contract["reviewed_code_state"],
        "controller_verification": contract["controller_verification"],
        "evidence_references": ["controller:verification", "git:diff"],
        "rationale": "实现符合任务意图，证据与代码状态一致。",
        "unresolved_items": (
            ["需要 L3 语义架构授权。"] if recommendation == "escalate_l3" else []
        ),
        "reviewer": {"agent_id": "agent-reviewer", "role": "reviewer"},
    }


class IndependentReviewTests(unittest.TestCase):
    def test_contract_rejects_self_review_and_controller_lineage_changes(self):
        contract = build_review_dispatch_contract(_review_task(), _implementation_result())
        review = _review(contract)
        validated = validate_independent_review(
            review,
            dispatch_contract=contract,
            reviewer_agent_id="agent-reviewer",
            reviewer_role="reviewer",
            implementation_agent_id="agent-implementation",
        )
        self.assertEqual(validated["recommendation"], "accept")

        changed = _review(contract)
        changed["reviewed_code_state"] = {
            **changed["reviewed_code_state"],
            "commit_sha": "b" * 40,
        }
        with self.assertRaisesRegex(IndependentReviewError, "controller code state"):
            validate_independent_review(
                changed,
                dispatch_contract=contract,
                reviewer_agent_id="agent-reviewer",
                reviewer_role="reviewer",
                implementation_agent_id="agent-implementation",
            )

        with self.assertRaisesRegex(IndependentReviewError, "cannot review its own"):
            validate_independent_review(
                {**review, "reviewer": {"agent_id": "agent-implementation", "role": "reviewer"}},
                dispatch_contract=contract,
                reviewer_agent_id="agent-implementation",
                reviewer_role="reviewer",
                implementation_agent_id="agent-implementation",
            )

    def test_accept_requires_resolution_and_l3_requires_unresolved_item(self):
        contract = build_review_dispatch_contract(_review_task(), _implementation_result())
        accept = _review(contract)
        accept["unresolved_items"] = ["still unresolved"]
        with self.assertRaisesRegex(IndependentReviewError, "accept recommendation"):
            validate_independent_review(
                accept,
                dispatch_contract=contract,
                reviewer_agent_id="agent-reviewer",
                reviewer_role="reviewer",
                implementation_agent_id="agent-implementation",
            )
        l3 = _review(contract, "escalate_l3")
        l3["unresolved_items"] = []
        with self.assertRaisesRegex(IndependentReviewError, "requires unresolved_items"):
            validate_independent_review(
                l3,
                dispatch_contract=contract,
                reviewer_agent_id="agent-reviewer",
                reviewer_role="reviewer",
                implementation_agent_id="agent-implementation",
            )

    def test_publish_binds_review_to_parent_decision_and_immutable_report(self):
        with tempfile.TemporaryDirectory() as temporary:
            work_root = Path(temporary) / "work"
            run_dir = work_root / "runs" / "RUN-001"
            run_dir.mkdir(parents=True)
            ledger = DecisionLedger.create(work_root)
            ledger.append_decision(_decision())
            binding = {
                "work_root": str(work_root),
                "root_decision_id": "DEC-implementation",
                "task_bindings": {"TASK-IMPLEMENT": "DEC-implementation"},
            }
            contract = build_review_dispatch_contract(_review_task(), _implementation_result())
            review = _review(contract, "repair")
            first = publish_independent_review(
                binding,
                run_dir,
                review,
                review_task_id="TASK-REVIEW",
                review_attempt_id="TASK-REVIEW-ATTEMPT-001",
                reviewed_parent_decision_id="DEC-implementation",
                created_at="2026-08-18T03:00:00Z",
            )
            second = publish_independent_review(
                binding,
                run_dir,
                review,
                review_task_id="TASK-REVIEW",
                review_attempt_id="TASK-REVIEW-ATTEMPT-001",
                reviewed_parent_decision_id="DEC-implementation",
                created_at="2026-08-18T03:00:00Z",
            )
            self.assertEqual(first, second)
            record = {
                item["decision_id"]: item for item in ledger.latest_decisions()
            }[first["independent_review_decision_id"]]
            self.assertEqual(record["parent_decision_id"], "DEC-implementation")
            self.assertEqual(record["selected_option"], "repair")
            self.assertEqual(
                ledger.artifact_links(record["decision_id"])[0]["artifact_kind"],
                "report",
            )
            artifact = json.loads(
                Path(first["independent_review_artifact_path"]).read_text(encoding="utf-8")
            )
            self.assertEqual(
                hashlib.sha256(
                    Path(first["independent_review_artifact_path"]).read_bytes()
                ).hexdigest(),
                first["independent_review_artifact_sha256"],
            )
            self.assertEqual(artifact["review"]["reviewed_code_state"]["commit_sha"], "a" * 40)

    def test_scheduler_persists_review_and_enforces_repair_only_route(self):
        with tempfile.TemporaryDirectory() as temporary:
            scheduler = TwoPhaseFileScheduler.__new__(TwoPhaseFileScheduler)
            scheduler.output_dir = Path(temporary) / "run"
            scheduler.output_dir.mkdir()
            scheduler.decision_binding = None
            scheduler.clock = FixedClock()
            scheduler.state = {
                "backlog": {
                    "items": [
                        {**_review_task(), "backlog_status": "ready", "blockers": []},
                        {
                            "task_id": "TASK-IMPLEMENT",
                            "required_role": "implementation_worker",
                            "depends_on": [],
                            "backlog_status": "done",
                            "blockers": [],
                        },
                        {
                            "task_id": "TASK-REPAIR",
                            "required_role": "repair_worker",
                            "depends_on": ["TASK-REVIEW"],
                            "backlog_status": "ready",
                            "blockers": [],
                        },
                        {
                            "task_id": "TASK-NEXT",
                            "required_role": "implementation_worker",
                            "depends_on": ["TASK-REVIEW"],
                            "backlog_status": "ready",
                            "blockers": [],
                        },
                    ]
                },
                "steps": [{"result": _implementation_result()}],
            }
            contract = scheduler._review_dispatch_contract(_review_task())
            result = scheduler._process_independent_review(
                _review_task(),
                {
                    "agent_id": "agent-reviewer",
                    "attempt_id": "TASK-REVIEW-ATTEMPT-001",
                },
                {"output": {"independent_review": _review(contract, "repair")}},
            )
            self.assertEqual(result["independent_review_persistence"], "run_artifact")
            tasks = {item["task_id"]: item for item in scheduler.state["backlog"]["items"]}
            self.assertEqual(tasks["TASK-REPAIR"]["backlog_status"], "ready")
            self.assertEqual(tasks["TASK-NEXT"]["backlog_status"], "blocked")
            self.assertIn("independent_review:TASK-REVIEW:repair", tasks["TASK-NEXT"]["blockers"])
            event = scheduler._integrate_accepted_result(
                {
                    "agent_id": "agent-reviewer",
                    "attempt_id": "TASK-REVIEW-ATTEMPT-001",
                    "task_id": "TASK-REVIEW",
                    "lease_id": "LEASE-REVIEW",
                    "correlation_id": "CORR-REVIEW",
                },
                result,
                None,
                {"validation_status": "accepted"},
            )[0]
            self.assertEqual(event["event_type"], "checkpoint")
            self.assertEqual(
                event["payload"]["checkpoint_kind"],
                "independent_review_decision",
            )

    def test_all_recommendations_project_bounded_controller_authority(self):
        role_expectations = {
            "accept": {"repair_worker", "implementation_worker", "task_planner"},
            "repair": {"repair_worker"},
            "replan": {"task_planner"},
            "escalate_l3": set(),
        }
        for recommendation, expected_ready_roles in role_expectations.items():
            with self.subTest(recommendation=recommendation):
                scheduler = TwoPhaseFileScheduler.__new__(TwoPhaseFileScheduler)
                scheduler.state = {
                    "backlog": {
                        "items": [
                            {
                                "task_id": f"TASK-{role}",
                                "required_role": role,
                                "depends_on": ["TASK-REVIEW"],
                                "backlog_status": "ready",
                                "blockers": [],
                            }
                            for role in (
                                "repair_worker",
                                "implementation_worker",
                                "task_planner",
                            )
                        ]
                    }
                }
                scheduler._apply_independent_review_authorization(
                    "TASK-REVIEW", recommendation
                )
                ready_roles = {
                    item["required_role"]
                    for item in scheduler.state["backlog"]["items"]
                    if item["backlog_status"] == "ready"
                }
                self.assertEqual(ready_roles, expected_ready_roles)

    def test_completion_summary_projects_non_accept_review_in_chinese(self):
        summary = build_completion_summary(
            "RUN-001",
            "completed",
            2,
            0,
            [
                {
                    "task_id": "TASK-REVIEW",
                    "status": "done",
                    "independent_review": {
                        "recommendation": "replan",
                        "reviewed_attempt_id": "TASK-IMPLEMENT-ATTEMPT-001",
                        "unresolved_items": ["任务边界需要重切。"],
                    },
                }
            ],
        )
        self.assertEqual(summary["follow_up_recommendation"]["action"], "replan")
        self.assertIn("重新规划", summary["integration_recommendation"])

        queue = build_follow_up_queue_summary(
            source_report={
                "run_id": "RUN-001",
                "completion_summary": {
                    **summary,
                    "next_steps": ["Implement an unrelated feature."],
                },
            },
            goal_memory={
                "follow_up_queue": [
                    {"objective": "Fix an unrelated historical task."}
                ]
            },
            source_taskpack_id="TASKPACK-001",
        )
        self.assertEqual(queue["independent_review_recommendation"], "replan")
        self.assertEqual(queue["selected_item"]["required_role"], "task_planner")
        self.assertNotIn("unrelated", queue["next_goal"])

        l3_summary = {
            **summary,
            "independent_review_outcome": {
                **summary["independent_review_outcome"],
                "recommendation": "escalate_l3",
            },
        }
        l3_queue = build_follow_up_queue_summary(
            source_report={"completion_summary": l3_summary},
            source_taskpack_id="TASKPACK-001",
        )
        self.assertEqual(l3_queue["queue_status"], "no_auto_dispatchable_items")
        self.assertIsNone(l3_queue["next_command"])

    def test_taskpack_review_shape_is_optional_but_strict_when_declared(self):
        errors = []
        _validate_independent_review_tasks(
            [{"task_id": "TASK-LEGACY", "required_role": "implementation_worker"}],
            errors,
        )
        self.assertEqual(errors, [])
        errors = []
        _validate_independent_review_tasks(
            [
                {"task_id": "TASK-IMPLEMENT", "required_role": "implementation_worker"},
                {
                    "task_id": "TASK-REVIEW",
                    "required_role": "reviewer",
                    "work_type": "semantic_review",
                    "depends_on": ["TASK-IMPLEMENT"],
                },
            ],
            errors,
        )
        self.assertEqual(errors, [])
        errors = []
        _validate_independent_review_tasks(
            [
                {
                    "task_id": "TASK-REVIEW",
                    "required_role": "reviewer",
                    "depends_on": [],
                }
            ],
            errors,
        )
        self.assertIn("exactly one", errors[0])


if __name__ == "__main__":
    unittest.main()
