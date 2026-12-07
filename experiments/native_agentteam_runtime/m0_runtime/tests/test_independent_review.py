import copy
import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
import sys

from jsonschema import Draft202012Validator


RUNTIME_ROOT = Path(__file__).resolve().parents[1]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))

from agentteam_runtime.decision_ledger import DecisionLedger
from agentteam_runtime.completion_summary import build_completion_summary
from agentteam_runtime.follow_up_queue import build_follow_up_queue_summary
from agentteam_runtime.independent_review import (
    IndependentReviewError,
    build_independent_review_output_schema,
    build_review_dispatch_contract,
    classify_independent_review_attempt,
    publish_independent_review,
    validate_review_dispatch_context,
    validate_independent_review,
)
from agentteam_runtime.mailbox_worker import FileMailboxWorker
from agentteam_runtime.taskpack import (
    TASKPACK_TASK_GRAPH_TASK_FIELDS,
    TaskpackValidationError,
    _validate_independent_review_tasks,
    draft_taskpack_files,
    load_taskpack,
    validate_taskpack,
)
from agentteam_runtime.taskpack_author import _canonicalize_codex_taskpack_files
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


def _implementation_result(
    task_id="TASK-IMPLEMENT",
    *,
    agent_id="agent-implementation",
    commit_character="a",
):
    return {
        "task_id": task_id,
        "milestone_id": "M0",
        "attempt_id": f"{task_id}-ATTEMPT-001",
        "agent_id": agent_id,
        "acceptance_decision_id": (
            "DEC-implementation"
            if task_id == "TASK-IMPLEMENT"
            else f"DEC-{task_id.lower()}"
        ),
        "integration_code_state_commit_sha": commit_character * 40,
        "integration_code_state_artifact_id": (
            "ART-code-implementation"
            if task_id == "TASK-IMPLEMENT"
            else f"ART-code-{task_id.lower()}"
        ),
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
    review = {
        "schema_version": contract["schema_version"],
        "recommendation": recommendation,
        "task_or_milestone": contract["task_or_milestone"],
        "reviewed_code_state": contract["reviewed_code_state"],
        "evidence_references": ["controller:verification", "git:diff"],
        "rationale": "实现符合任务意图，证据与代码状态一致。",
        "unresolved_items": (
            ["需要 L3 语义架构授权。"] if recommendation == "escalate_l3" else []
        ),
        "reviewer": {"agent_id": "agent-reviewer", "role": "reviewer"},
    }
    if contract["schema_version"] == "independent_semantic_review.v2":
        review.update(
            {
                "review_scope": "milestone",
                "reviewed_task_ids": contract["reviewed_task_ids"],
                "reviewed_attempt_ids": contract["reviewed_attempt_ids"],
                "controller_verifications": contract["controller_verifications"],
            }
        )
    else:
        review.update(
            {
                "reviewed_task_id": contract["reviewed_task_id"],
                "reviewed_attempt_id": contract["reviewed_attempt_id"],
                "controller_verification": contract["controller_verification"],
            }
        )
    return review


def _init_repo(path):
    path.mkdir(parents=True)
    subprocess.run(
        ["git", "init"],
        cwd=path,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=path, check=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=path, check=True)
    (path / "README.md").write_text("# fixture\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=path, check=True)
    subprocess.run(
        ["git", "commit", "-m", "init"],
        cwd=path,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )


def _legacy_author_fixture(loaded):
    """Declare the old normalization contract explicitly, without production migration."""
    loaded["backlog"]["task_graph_schema_version"] = "task_graph.v1"
    loaded["backlog"].pop("requirement_delivery")
    loaded["taskpack"].pop("semantic_authority")
    for task in loaded["backlog"]["items"]:
        for field in TASKPACK_TASK_GRAPH_TASK_FIELDS:
            task.pop(field, None)


class IndependentReviewTests(unittest.TestCase):
    def test_reviewer_output_schema_requires_compact_string_evidence(self):
        task = {
            **_review_task(),
            "review_scope": "milestone",
        }
        contract = build_review_dispatch_contract(
            task,
            [_implementation_result()],
        )
        schema = build_independent_review_output_schema(
            contract,
            reviewer_agent_id="agent-reviewer",
            reviewer_role="reviewer",
        )
        Draft202012Validator.check_schema(schema)
        validator = Draft202012Validator(schema)
        result = {
            "result_status": "completed",
            "changed_files": [],
            "output": {"independent_review": _review(contract)},
        }

        self.assertEqual(list(validator.iter_errors(result)), [])
        result["output"]["independent_review"]["evidence_references"] = [
            {"path": "review-context.json"}
        ]
        self.assertTrue(list(validator.iter_errors(result)))

    def test_scheduler_dispatches_and_accepts_read_only_reviewer_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            agent_pool_path = root / "agent_pool.json"
            backlog_path = root / "backlog.json"
            output_dir = root / "run"
            agent_pool_path.write_text(
                json.dumps(
                    {
                        "scheduler_agent_id": "agent-scheduler",
                        "agents": [
                            {
                                "agent_id": "agent-reviewer",
                                "role": "reviewer",
                                "status": "idle",
                                "inbox_path": "mailboxes/agent-reviewer/inbox.jsonl",
                                "outbox_path": "mailboxes/agent-reviewer/outbox.jsonl",
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            implementation_task = {
                "task_id": "TASK-IMPLEMENT",
                "milestone_id": "M0",
                "required_role": "implementation_worker",
                "backlog_status": "done",
                "depends_on": [],
                "blockers": [],
                "read_scope": ["."],
                "write_scope": ["src/"],
            }
            review_task = {
                **_review_task(),
                "objective": "Review the exact integrated implementation.",
                "work_type": "semantic_review",
                "required_deliverables": ["independent_semantic_review"],
                "backlog_status": "ready",
                "blockers": [],
                "read_scope": ["."],
                "write_scope": [".agentteam/generated/"],
                "expected_output_artifacts": [],
            }
            backlog_path.write_text(
                json.dumps({"items": [implementation_task, review_task]}),
                encoding="utf-8",
            )
            scheduler = TwoPhaseFileScheduler(
                agent_pool_path,
                backlog_path,
                output_dir,
                clock=FixedClock(),
                max_inflight=1,
                max_attempts=1,
            )
            scheduler.state["steps"].append(
                {
                    "step_id": "STEP-0001-TASK-IMPLEMENT",
                    "task_id": "TASK-IMPLEMENT",
                    "step_status": "completed",
                    "result": _implementation_result(),
                }
            )

            dispatch = scheduler.dispatch_ready()

            self.assertEqual(dispatch["dispatched_task_ids"], ["TASK-REVIEW"])
            inflight = scheduler.state["inflight_attempts"][0]
            contract = scheduler._review_dispatch_contract(review_task)
            runtime_result = {
                "message_id": f"RESULT-{inflight['message_id']}",
                "from_agent": "agent-reviewer",
                "to_agent": "agent-scheduler",
                "message_type": "runtime_result",
                "correlation_id": inflight["correlation_id"],
                "created_at": "2026-08-18T03:00:00Z",
                "payload": {
                    "source_message_id": inflight["message_id"],
                    "task_id": inflight["task_id"],
                    "attempt_id": inflight["attempt_id"],
                    "lease_id": inflight["lease_id"],
                    "result_status": "completed",
                    "changed_files": [],
                    "output": {"independent_review": _review(contract)},
                },
            }
            outbox_path = Path(inflight["outbox_path"])
            outbox_path.parent.mkdir(parents=True, exist_ok=True)
            outbox_path.write_text(
                json.dumps(runtime_result, sort_keys=True) + "\n",
                encoding="utf-8",
            )

            collected = scheduler.collect_ready_results()

            self.assertEqual(collected["collected_task_ids"], ["TASK-REVIEW"])
            result = collected["results"][0]
            self.assertEqual(result["validation_status"], "accepted")
            self.assertEqual(result["task_status"], "done")
            self.assertEqual(result["completion_policy"], "independent_review_accept")
            self.assertTrue(Path(result["independent_review_artifact_path"]).is_file())
            tasks = {
                item["task_id"]: item for item in scheduler.state["backlog"]["items"]
            }
            self.assertEqual(tasks["TASK-REVIEW"]["backlog_status"], "done")

    def test_scheduler_reviews_all_milestone_dependencies_at_final_integration_head(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            agent_pool_path = root / "agent_pool.json"
            backlog_path = root / "backlog.json"
            output_dir = root / "run"
            repo = root / "repo"
            _init_repo(repo)
            base_commit = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                cwd=repo,
                check=True,
                stdout=subprocess.PIPE,
                text=True,
            ).stdout.strip()
            (repo / "a.py").write_text("A = 1\n", encoding="utf-8")
            subprocess.run(["git", "add", "a.py"], cwd=repo, check=True)
            subprocess.run(
                ["git", "commit", "-m", "task a"],
                cwd=repo,
                check=True,
                stdout=subprocess.PIPE,
            )
            first_commit = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                cwd=repo,
                check=True,
                stdout=subprocess.PIPE,
                text=True,
            ).stdout.strip()
            (repo / "b.py").write_text("B = 2\n", encoding="utf-8")
            subprocess.run(["git", "add", "b.py"], cwd=repo, check=True)
            subprocess.run(
                ["git", "commit", "-m", "task b"],
                cwd=repo,
                check=True,
                stdout=subprocess.PIPE,
            )
            final_commit = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                cwd=repo,
                check=True,
                stdout=subprocess.PIPE,
                text=True,
            ).stdout.strip()
            agent_pool_path.write_text(
                json.dumps(
                    {
                        "scheduler_agent_id": "agent-scheduler",
                        "agents": [
                            {
                                "agent_id": "agent-reviewer",
                                "role": "reviewer",
                                "status": "idle",
                                "inbox_path": "mailboxes/agent-reviewer/inbox.jsonl",
                                "outbox_path": "mailboxes/agent-reviewer/outbox.jsonl",
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            implementation_tasks = [
                {
                    "task_id": task_id,
                    "milestone_id": "M0",
                    "required_role": "implementation_worker",
                    "backlog_status": "done",
                    "depends_on": [],
                    "blockers": [],
                    "read_scope": ["."],
                    "write_scope": ["src/"],
                }
                for task_id in ("TASK-IMPLEMENT-A", "TASK-IMPLEMENT-B")
            ]
            review_task = {
                "task_id": "TASK-REVIEW-M0",
                "milestone_id": "M0",
                "objective": "Review the integrated milestone once.",
                "work_type": "semantic_review",
                "review_scope": "milestone",
                "required_deliverables": ["independent_semantic_review"],
                "required_role": "reviewer",
                "risk_target": "L2",
                "depends_on": ["TASK-IMPLEMENT-A", "TASK-IMPLEMENT-B"],
                "backlog_status": "ready",
                "blockers": [],
                "read_scope": ["."],
                "write_scope": [".agentteam/generated/"],
                "expected_output_artifacts": [],
            }
            backlog_path.write_text(
                json.dumps({"items": [*implementation_tasks, review_task]}),
                encoding="utf-8",
            )
            scheduler = TwoPhaseFileScheduler(
                agent_pool_path,
                backlog_path,
                output_dir,
                clock=FixedClock(),
                project_root=repo,
                max_inflight=1,
                max_attempts=1,
            )
            first = {
                **_implementation_result(
                    "TASK-IMPLEMENT-A",
                    agent_id="agent-implementation-a",
                ),
                "integration_base_sha": base_commit,
                "integration_code_state_commit_sha": first_commit,
            }
            second = {
                **_implementation_result(
                    "TASK-IMPLEMENT-B",
                    agent_id="agent-implementation-b",
                ),
                "integration_base_sha": first_commit,
                "integration_code_state_commit_sha": final_commit,
            }
            scheduler.state["steps"].extend(
                [
                    # Parallel workers can finish and be recorded in a different
                    # order from the integration lineage.  The controller must
                    # bind review to Git HEAD, not to step insertion order.
                    {
                        "step_id": "STEP-0002-TASK-IMPLEMENT-B",
                        "task_id": "TASK-IMPLEMENT-B",
                        "step_status": "completed",
                        "result": second,
                    },
                    {
                        "step_id": "STEP-0001-TASK-IMPLEMENT-A",
                        "task_id": "TASK-IMPLEMENT-A",
                        "step_status": "completed",
                        "result": first,
                    },
                ]
            )

            dispatch = scheduler.dispatch_ready()

            self.assertEqual(dispatch["dispatched_task_ids"], ["TASK-REVIEW-M0"])
            contract = scheduler._review_dispatch_contract(review_task)
            self.assertEqual(contract["schema_version"], "independent_semantic_review.v2")
            self.assertEqual(
                contract["reviewed_task_ids"],
                ["TASK-IMPLEMENT-A", "TASK-IMPLEMENT-B"],
            )
            self.assertEqual(
                contract["reviewed_code_state"]["commit_sha"],
                final_commit,
            )

            inflight = scheduler.state["inflight_attempts"][0]
            runtime_result = {
                "message_id": f"RESULT-{inflight['message_id']}",
                "from_agent": "agent-reviewer",
                "to_agent": "agent-scheduler",
                "message_type": "runtime_result",
                "correlation_id": inflight["correlation_id"],
                "created_at": "2026-08-18T03:00:00Z",
                "payload": {
                    "source_message_id": inflight["message_id"],
                    "task_id": inflight["task_id"],
                    "attempt_id": inflight["attempt_id"],
                    "lease_id": inflight["lease_id"],
                    "result_status": "completed",
                    "changed_files": [],
                    "output": {"independent_review": _review(contract)},
                },
            }
            outbox_path = Path(inflight["outbox_path"])
            outbox_path.parent.mkdir(parents=True, exist_ok=True)
            outbox_path.write_text(
                json.dumps(runtime_result, sort_keys=True) + "\n",
                encoding="utf-8",
            )

            result = scheduler.collect_ready_results()["results"][0]

            self.assertEqual(result["validation_status"], "accepted")
            self.assertEqual(result["evidence_level"], "L2")
            self.assertEqual(result["evidence_status"], "complete")
            self.assertEqual(result["missing_evidence"], [])
            self.assertFalse(result["evidence_review_required"])
            self.assertEqual(
                result["trace_carrier"][0]["kind"],
                "independent_semantic_review",
            )
            self.assertEqual(
                result["independent_review"]["reviewed_attempt_ids"],
                [first["attempt_id"], second["attempt_id"]],
            )
            self.assertEqual(result["independent_review_persistence"], "run_artifact")

    def test_scheduler_publishes_package_bound_to_final_milestone_head(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            output_dir = root / "run"
            output_dir.mkdir()
            _init_repo(repo)
            base_commit = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                cwd=repo,
                check=True,
                stdout=subprocess.PIPE,
                text=True,
            ).stdout.strip()
            (repo / "src").mkdir()
            (repo / "src" / "a.py").write_text("VALUE = 1\n", encoding="utf-8")
            subprocess.run(["git", "add", "src/a.py"], cwd=repo, check=True)
            subprocess.run(
                ["git", "commit", "-m", "task a"],
                cwd=repo,
                check=True,
                stdout=subprocess.PIPE,
            )
            first_commit = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                cwd=repo,
                check=True,
                stdout=subprocess.PIPE,
                text=True,
            ).stdout.strip()
            (repo / "src" / "b.py").write_text("VALUE = 2\n", encoding="utf-8")
            subprocess.run(["git", "add", "src/b.py"], cwd=repo, check=True)
            subprocess.run(
                ["git", "commit", "-m", "task b"],
                cwd=repo,
                check=True,
                stdout=subprocess.PIPE,
            )
            final_commit = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                cwd=repo,
                check=True,
                stdout=subprocess.PIPE,
                text=True,
            ).stdout.strip()

            first = {
                **_implementation_result("TASK-A", agent_id="agent-a"),
                "integration_base_sha": base_commit,
                "integration_code_state_commit_sha": first_commit,
                "evidence_path": str(output_dir / "evidence-a.json"),
                "evidence_sha256": "1" * 64,
                "evidence_artifact_id": "ART-EVIDENCE-A",
            }
            second = {
                **_implementation_result("TASK-B", agent_id="agent-b"),
                "integration_base_sha": first_commit,
                "integration_code_state_commit_sha": final_commit,
                "evidence_path": str(output_dir / "evidence-b.json"),
                "evidence_sha256": "2" * 64,
                "evidence_artifact_id": "ART-EVIDENCE-B",
            }
            review_task = {
                "task_id": "TASK-REVIEW-M0",
                "milestone_id": "M0",
                "required_role": "reviewer",
                "review_scope": "milestone",
                "depends_on": ["TASK-A", "TASK-B"],
            }
            implementation_tasks = [
                {
                    "task_id": task_id,
                    "required_role": "implementation_worker",
                    "objective": f"Implement {task_id}.",
                    "required_deliverables": [f"deliverable_{task_id}"],
                    "read_scope": ["src"],
                    "write_scope": ["src"],
                }
                for task_id in ("TASK-A", "TASK-B")
            ]
            scheduler = TwoPhaseFileScheduler.__new__(TwoPhaseFileScheduler)
            scheduler.project_root = repo
            scheduler.output_dir = output_dir
            scheduler.integration_verification_command = [
                "python3",
                "-m",
                "unittest",
            ]
            scheduler.state = {
                "integration_baseline": {
                    "integration_baseline_worktree_path": str(repo),
                    "integration_baseline_head_sha": final_commit,
                },
                "backlog": {
                    "items": [*implementation_tasks, review_task],
                },
                "steps": [
                    {"task_id": "TASK-A", "result": first},
                    {"task_id": "TASK-B", "result": second},
                ],
            }

            contract = scheduler._review_dispatch_contract(review_task)
            repeated = scheduler._review_dispatch_contract(review_task)

            self.assertEqual(contract, repeated)
            self.assertEqual(
                contract["review_context_final_integration_commit"],
                final_commit,
            )
            context = validate_review_dispatch_context(contract)
            self.assertEqual(context["base_commit"], base_commit)
            self.assertEqual(context["final_integration_commit"], final_commit)
            self.assertEqual(
                [item["path"] for item in context["changed_files"]],
                ["src/a.py", "src/b.py"],
            )
            self.assertEqual(context["summary"]["reviewed_task_count"], 2)
            self.assertEqual(context["summary"]["verification_count"], 2)
            self.assertLessEqual(
                context["summary"]["total_excerpt_chars"],
                context["limits"]["max_total_excerpt_chars"],
            )

    def test_mailbox_rejects_tampered_v2_package_before_adapter_launch(self):
        class CountingAdapter:
            def __init__(self):
                self.calls = 0

            def run(self, message, worktree_path=None):
                self.calls += 1
                return {
                    "result_status": "completed",
                    "changed_files": [],
                    "output": {},
                }

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            run_dir = root / "run"
            _init_repo(repo)
            commit = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                cwd=repo,
                check=True,
                stdout=subprocess.PIPE,
                text=True,
            ).stdout.strip()
            from agentteam_runtime.review_context import (
                build_review_context,
                publish_review_context,
            )

            context = build_review_context(
                milestone_id="M0",
                base_commit=commit,
                final_integration_commit=commit,
                reviewed_tasks=[
                    {
                        "task_id": "TASK-A",
                        "attempt_id": "ATTEMPT-A",
                        "objective": "Implement task A.",
                        "acceptance_criteria": [],
                        "read_scope": ["."],
                        "write_scope": ["src"],
                    }
                ],
                changed_files=[],
                controller_verifications=[
                    {
                        "task_id": "TASK-A",
                        "attempt_id": "ATTEMPT-A",
                        "commands": [],
                        "status": "passed",
                        "exit_code": 0,
                    }
                ],
            )
            binding = publish_review_context(run_dir, context)
            contract = build_review_dispatch_contract(
                {
                    "task_id": "TASK-REVIEW",
                    "milestone_id": "M0",
                    "required_role": "reviewer",
                    "review_scope": "milestone",
                },
                [
                    {
                        **_implementation_result("TASK-A"),
                        "integration_code_state_commit_sha": commit,
                    }
                ],
                review_context_binding=binding,
            )
            context_path = Path(contract["review_context_path"])
            tampered = json.loads(context_path.read_text(encoding="utf-8"))
            tampered["milestone_id"] = "TAMPERED"
            context_path.write_text(json.dumps(tampered), encoding="utf-8")

            pool_path = root / "agent_pool.json"
            pool_path.write_text(
                json.dumps(
                    {
                        "scheduler_agent_id": "agent-scheduler",
                        "agents": [
                            {
                                "agent_id": "agent-reviewer",
                                "role": "reviewer",
                                "status": "idle",
                                "inbox_path": "mailboxes/agent-reviewer/inbox.jsonl",
                                "outbox_path": "mailboxes/agent-reviewer/outbox.jsonl",
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            inbox = run_dir / "mailboxes" / "agent-reviewer" / "inbox.jsonl"
            inbox.parent.mkdir(parents=True)
            message = {
                "message_id": "MSG-REVIEW",
                "from_agent": "agent-scheduler",
                "to_agent": "agent-reviewer",
                "message_type": "dispatch_task",
                "correlation_id": "TASK-REVIEW:ATTEMPT-001",
                "created_at": "2026-08-18T03:00:00Z",
                "lease_expires_at": "2026-08-18T03:15:00Z",
                "payload": {
                    "task_id": "TASK-REVIEW",
                    "attempt_id": "ATTEMPT-001",
                    "lease_id": "LEASE-001",
                    "worktree_path": str(repo),
                    "expected_output_artifacts": [],
                    "independent_review_contract": contract,
                },
            }
            inbox.write_text(json.dumps(message) + "\n", encoding="utf-8")
            adapter = CountingAdapter()
            worker = FileMailboxWorker(
                pool_path,
                run_dir,
                "agent-reviewer",
                runtime_adapter=adapter,
                clock=FixedClock(),
            )

            result = worker.poll_once()

            self.assertEqual(result["result_status"], "failed")
            self.assertEqual(adapter.calls, 0)
            outbox = run_dir / "mailboxes" / "agent-reviewer" / "outbox.jsonl"
            payload = json.loads(outbox.read_text(encoding="utf-8"))["payload"]
            self.assertEqual(
                payload["output"]["error"],
                "review_context_binding_failed",
            )

    def test_review_runtime_envelope_is_read_only_and_not_implementation_shaped(self):
        matched = {
            "diff_status": "matched",
            "actual_changed_files": [],
        }
        accepted = classify_independent_review_attempt(
            {
                "result_status": "completed",
                "changed_files": [],
                "output": {"independent_review": {}},
            },
            matched,
        )
        self.assertEqual(accepted["validation_status"], "accepted")
        self.assertIsNone(accepted["semantic_validation"])

        changed = classify_independent_review_attempt(
            {"result_status": "completed", "changed_files": ["src/change.py"]},
            matched,
        )
        self.assertEqual(changed["failure_category"], "reviewer_source_change")

        failed = classify_independent_review_attempt(
            {"result_status": "failed", "changed_files": []},
            matched,
        )
        self.assertEqual(failed["failure_category"], "runtime_error")

    def test_codex_author_canonicalizes_real_review_dogfood_shape(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            drafts = root / "drafts"
            _init_repo(repo)
            (repo / "src").mkdir()
            result = draft_taskpack_files(
                project_root=repo,
                goal="Implement a bounded runtime feature with independent semantic review.",
                draft_root=drafts,
                taskpack_id="review-canonicalization",
                write_scope=["src"],
                risk_target="L1",
            )
            taskpack_dir = Path(result["taskpack_dir"])
            loaded = load_taskpack(taskpack_dir)
            _legacy_author_fixture(loaded)
            loaded["taskpack"]["policy"]["independent_review_mode"] = "task"
            implementation = loaded["backlog"]["items"][0]
            implementation["expected_output_artifacts"] = ["src"]
            reviewer = copy.deepcopy(implementation)
            reviewer.update(
                {
                    "task_id": "TASK-REVIEW",
                    "objective": "Independently review the integrated implementation.",
                    "required_role": "semantic_reviewer",
                    "work_type": "audit",
                    "depends_on": [implementation["task_id"]],
                    "backlog_status": "blocked",
                    "blockers": [
                        "isolated_integration_and_controller_verification_required"
                    ],
                    "write_scope": [
                        ".agentteam/generated/semantic_review_recommendation.json"
                    ],
                    "expected_output_artifacts": [
                        ".agentteam/generated/semantic_review_recommendation.json"
                    ],
                }
            )
            loaded["backlog"]["items"].append(reviewer)
            loaded["agent_pool"]["agents"].append(
                {
                    "agent_id": "agent-semantic-reviewer-1",
                    "role": "semantic_reviewer",
                    "status": "idle",
                    "inbox_path": "mailboxes/agent-semantic-reviewer-1/inbox.jsonl",
                    "outbox_path": "mailboxes/agent-semantic-reviewer-1/outbox.jsonl",
                }
            )
            loaded["agent_pool"]["role_runtime_profiles"]["semantic_reviewer"] = {
                "adapter": "codex"
            }
            for name, value in (
                ("taskpack.yaml", loaded["taskpack"]),
                ("agent_pool.json", loaded["agent_pool"]),
                ("backlog.json", loaded["backlog"]),
            ):
                (taskpack_dir / name).write_text(
                    json.dumps(value, sort_keys=True),
                    encoding="utf-8",
                )

            _canonicalize_codex_taskpack_files(taskpack_dir)

            canonical = load_taskpack(taskpack_dir)
            self.assertEqual(canonical["backlog"]["task_graph_schema_version"], "task_graph.v1")
            self.assertNotIn("requirement_delivery", canonical["backlog"])
            tasks = {
                item["task_id"]: item for item in canonical["backlog"]["items"]
            }
            review_task = tasks["TASK-REVIEW"]
            self.assertIn(implementation["task_id"], tasks)
            self.assertEqual(
                tasks[implementation["task_id"]]["expected_output_artifacts"],
                [],
            )
            self.assertEqual(review_task["required_role"], "reviewer")
            self.assertEqual(review_task["work_type"], "semantic_review")
            self.assertEqual(review_task["backlog_status"], "ready")
            self.assertEqual(review_task["blockers"], [])
            self.assertEqual(review_task["expected_output_artifacts"], [])
            self.assertEqual(review_task["write_scope"], [".agentteam/generated/"])
            self.assertEqual(
                review_task["required_deliverables"],
                ["independent_semantic_review"],
            )
            roles = [agent["role"] for agent in canonical["agent_pool"]["agents"]]
            self.assertIn("reviewer", roles)
            self.assertNotIn("semantic_reviewer", roles)
            self.assertIn("reviewer", canonical["agent_pool"]["role_runtime_profiles"])
            self.assertNotIn(
                "semantic_reviewer",
                canonical["agent_pool"]["role_runtime_profiles"],
            )
            self.assertEqual(validate_taskpack(taskpack_dir)["status"], "accepted")

    def test_new_taskpacks_default_to_milestone_review_without_small_task_reviewer(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            drafts = root / "drafts"
            _init_repo(repo)

            result = draft_taskpack_files(
                project_root=repo,
                goal="Implement one narrow local fix.",
                draft_root=drafts,
                taskpack_id="small-worker-controller",
                write_scope=["src/"],
                risk_target="L1",
            )
            loaded = load_taskpack(result["taskpack_dir"])

            self.assertEqual(
                loaded["taskpack"]["policy"]["independent_review_mode"],
                "milestone",
            )
            self.assertEqual(
                [item["required_role"] for item in loaded["backlog"]["items"]],
                ["implementation_worker"],
            )
            self.assertEqual(validate_taskpack(result["taskpack_dir"])["status"], "accepted")

    def test_validate_taskpack_accepts_one_declared_l2_milestone_reviewer(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            drafts = root / "drafts"
            _init_repo(repo)
            result = draft_taskpack_files(
                project_root=repo,
                goal="Implement one substantial cross-cutting feature.",
                draft_root=drafts,
                taskpack_id="l2-milestone-review",
                write_scope=["src/"],
                risk_target="L2",
            )
            taskpack_dir = Path(result["taskpack_dir"])
            loaded = load_taskpack(taskpack_dir)
            implementation = next(
                item
                for item in loaded["backlog"]["items"]
                if item["required_role"] == "implementation_worker"
            )
            loaded["backlog"]["items"].append(
                {
                    "task_id": "TASK-MILESTONE-REVIEW",
                    "milestone_id": implementation["milestone_id"],
                    "work_unit_id": "milestone-independent-review",
                    "requirement_ids": ["REQ-001"],
                    "acceptance_criteria": ["Review the integrated milestone against REQ-001 with independent evidence."],
                    "acceptance_bindings": [{
                        "criterion": "Review the integrated milestone against REQ-001 with independent evidence.",
                        "requirement_ids": ["REQ-001"],
                    }],
                    "objective": "Review the completed L2 milestone once.",
                    "work_type": "semantic_review",
                    "review_scope": "milestone",
                    "goal_alignment": "Check the integrated feature before source merge.",
                    "required_deliverables": ["independent_semantic_review"],
                    "backlog_status": "ready",
                    "risk_target": "L1",
                    "depends_on": [implementation["task_id"]],
                    "read_scope": ["src/"],
                    "write_scope": [".agentteam/generated/"],
                    "expected_output_artifacts": [],
                    "required_role": "reviewer",
                    "blockers": [],
                }
            )
            loaded["agent_pool"]["agents"].append(
                {
                    "agent_id": "agent-reviewer-1",
                    "role": "reviewer",
                    "status": "idle",
                    "inbox_path": "mailboxes/agent-reviewer-1/inbox.jsonl",
                    "outbox_path": "mailboxes/agent-reviewer-1/outbox.jsonl",
                }
            )
            loaded["agent_pool"]["role_runtime_profiles"]["reviewer"] = {
                "adapter": "codex"
            }
            for name, value in (
                ("agent_pool.json", loaded["agent_pool"]),
                ("backlog.json", loaded["backlog"]),
            ):
                (taskpack_dir / name).write_text(
                    json.dumps(value, sort_keys=True),
                    encoding="utf-8",
                )

            self.assertEqual(validate_taskpack(taskpack_dir)["status"], "accepted")

    def test_codex_author_infers_missing_milestone_from_reviewer_dependencies(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            drafts = root / "drafts"
            _init_repo(repo)
            result = draft_taskpack_files(
                project_root=repo,
                goal="Implement one substantial cross-cutting feature.",
                draft_root=drafts,
                taskpack_id="missing-review-milestone",
                write_scope=["src/"],
                risk_target="L2",
            )
            taskpack_dir = Path(result["taskpack_dir"])
            loaded = load_taskpack(taskpack_dir)
            _legacy_author_fixture(loaded)
            for item in loaded["backlog"]["items"]:
                item.pop("milestone_id", None)
            implementation = next(
                item
                for item in loaded["backlog"]["items"]
                if item["required_role"] == "implementation_worker"
            )
            loaded["backlog"]["items"].append(
                {
                    "task_id": "TASK-MILESTONE-REVIEW",
                    "objective": "Review the completed L2 milestone once.",
                    "work_type": "semantic_review",
                    "review_scope": "milestone",
                    "goal_alignment": "Check the integrated feature before source merge.",
                    "required_deliverables": ["independent_semantic_review"],
                    "backlog_status": "ready",
                    "risk_target": "L1",
                    "depends_on": [implementation["task_id"]],
                    "read_scope": ["src/"],
                    "write_scope": [".agentteam/generated/"],
                    "expected_output_artifacts": [],
                    "required_role": "reviewer",
                    "blockers": [],
                }
            )
            for name, value in (
                ("taskpack.yaml", loaded["taskpack"]),
                ("agent_pool.json", loaded["agent_pool"]),
                ("backlog.json", loaded["backlog"]),
            ):
                (taskpack_dir / name).write_text(
                    json.dumps(value, sort_keys=True),
                    encoding="utf-8",
                )

            _canonicalize_codex_taskpack_files(taskpack_dir)

            canonical = load_taskpack(taskpack_dir)
            self.assertEqual(canonical["backlog"]["task_graph_schema_version"], "task_graph.v1")
            self.assertNotIn("requirement_delivery", canonical["backlog"])
            tasks = {
                item["task_id"]: item for item in canonical["backlog"]["items"]
            }
            reviewer = tasks["TASK-MILESTONE-REVIEW"]
            implementation = tasks[implementation["task_id"]]
            self.assertTrue(reviewer["milestone_id"])
            self.assertEqual(
                reviewer["milestone_id"],
                implementation["milestone_id"],
            )
            self.assertEqual(validate_taskpack(taskpack_dir)["status"], "accepted")

    def test_codex_author_does_not_merge_conflicting_review_milestones(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            drafts = root / "drafts"
            _init_repo(repo)
            result = draft_taskpack_files(
                project_root=repo,
                goal="Implement two substantial milestones.",
                draft_root=drafts,
                taskpack_id="conflicting-review-milestones",
                write_scope=["src/"],
                risk_target="L2",
            )
            taskpack_dir = Path(result["taskpack_dir"])
            loaded = load_taskpack(taskpack_dir)
            implementation = next(
                item
                for item in loaded["backlog"]["items"]
                if item["required_role"] == "implementation_worker"
            )
            implementation["milestone_id"] = "MILESTONE-A"
            second = copy.deepcopy(implementation)
            second["task_id"] = "TASK-IMPLEMENTATION-B"
            second["milestone_id"] = "MILESTONE-B"
            loaded["backlog"]["items"].extend(
                [
                    second,
                    {
                        "task_id": "TASK-MILESTONE-REVIEW",
                        "objective": "Review both implementation tasks.",
                        "work_type": "semantic_review",
                        "review_scope": "milestone",
                        "goal_alignment": "Check both implementations.",
                        "required_deliverables": ["independent_semantic_review"],
                        "backlog_status": "ready",
                        "risk_target": "L1",
                        "depends_on": [implementation["task_id"], second["task_id"]],
                        "read_scope": ["src/"],
                        "write_scope": [".agentteam/generated/"],
                        "expected_output_artifacts": [],
                        "required_role": "reviewer",
                        "blockers": [],
                    },
                ]
            )
            for name, value in (
                ("agent_pool.json", loaded["agent_pool"]),
                ("backlog.json", loaded["backlog"]),
            ):
                (taskpack_dir / name).write_text(
                    json.dumps(value, sort_keys=True),
                    encoding="utf-8",
                )

            _canonicalize_codex_taskpack_files(taskpack_dir)

            canonical = load_taskpack(taskpack_dir)
            reviewer = next(
                item
                for item in canonical["backlog"]["items"]
                if item["task_id"] == "TASK-MILESTONE-REVIEW"
            )
            self.assertNotIn("milestone_id", reviewer)
            with self.assertRaisesRegex(
                TaskpackValidationError,
                "milestone reviewer requires milestone_id",
            ):
                validate_taskpack(taskpack_dir)

    def test_taskpack_validation_rejects_existing_directory_as_output_artifact(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            drafts = root / "drafts"
            _init_repo(repo)
            (repo / "src").mkdir()
            result = draft_taskpack_files(
                project_root=repo,
                goal="Implement a bounded runtime feature.",
                draft_root=drafts,
                taskpack_id="directory-output",
                write_scope=["src"],
                risk_target="L1",
            )
            backlog_path = Path(result["taskpack_dir"]) / "backlog.json"
            backlog = json.loads(backlog_path.read_text(encoding="utf-8"))
            backlog["items"][0]["expected_output_artifacts"] = ["src"]
            backlog_path.write_text(json.dumps(backlog), encoding="utf-8")

            with self.assertRaisesRegex(
                TaskpackValidationError,
                "must reference files, not directories",
            ):
                validate_taskpack(result["taskpack_dir"])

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
                record["statement"],
                "Independent review of TASK-IMPLEMENT-ATTEMPT-001 recommends repair.",
            )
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

    def test_milestone_review_decision_scope_binds_every_reviewed_task(self):
        with tempfile.TemporaryDirectory() as temporary:
            work_root = Path(temporary) / "work"
            run_dir = work_root / "runs" / "RUN-MILESTONE"
            run_dir.mkdir(parents=True)
            ledger = DecisionLedger.create(work_root)
            ledger.append_decision(_decision())
            binding = {
                "work_root": str(work_root),
                "root_decision_id": "DEC-implementation",
                "task_bindings": {
                    "TASK-A": "DEC-implementation",
                    "TASK-B": "DEC-implementation",
                },
            }
            review_task = {
                "task_id": "TASK-REVIEW-M0",
                "milestone_id": "M0",
                "required_role": "reviewer",
                "review_scope": "milestone",
                "depends_on": ["TASK-A", "TASK-B"],
            }
            dependency_results = [
                _implementation_result(
                    "TASK-A",
                    agent_id="agent-implementation-a",
                    commit_character="a",
                ),
                _implementation_result(
                    "TASK-B",
                    agent_id="agent-implementation-b",
                    commit_character="b",
                ),
            ]
            contract = build_review_dispatch_contract(
                review_task,
                dependency_results,
            )
            review = _review(contract, "repair")
            validated = validate_independent_review(
                review,
                dispatch_contract=contract,
                reviewer_agent_id="agent-reviewer",
                reviewer_role="reviewer",
                implementation_agent_ids=[
                    "agent-implementation-a",
                    "agent-implementation-b",
                ],
            )

            published = publish_independent_review(
                binding,
                run_dir,
                validated,
                review_task_id="TASK-REVIEW-M0",
                review_attempt_id="TASK-REVIEW-M0-ATTEMPT-001",
                reviewed_parent_decision_id="DEC-implementation",
                created_at="2026-08-18T03:00:00Z",
            )

            record = {
                item["decision_id"]: item for item in ledger.latest_decisions()
            }[published["independent_review_decision_id"]]
            self.assertIn("task:TASK-A", record["scope"])
            self.assertIn("task:TASK-B", record["scope"])
            self.assertIn("attempt:TASK-A-ATTEMPT-001", record["scope"])
            self.assertIn("attempt:TASK-B-ATTEMPT-001", record["scope"])
            self.assertEqual(
                validated["reviewed_code_state"]["commit_sha"],
                "b" * 40,
            )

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
        self.assertNotIn("reviewed_task_ids", queue["selected_item"])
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

        milestone_contract = build_review_dispatch_contract(
            {
                "task_id": "TASK-REVIEW-M0",
                "milestone_id": "M0",
                "required_role": "reviewer",
                "review_scope": "milestone",
                "depends_on": ["TASK-A", "TASK-B"],
            },
            [
                _implementation_result("TASK-A", agent_id="agent-a"),
                _implementation_result(
                    "TASK-B",
                    agent_id="agent-b",
                    commit_character="b",
                ),
            ],
        )
        milestone_review = _review(milestone_contract, "repair")
        milestone_queue = build_follow_up_queue_summary(
            source_report={
                "completion_summary": {
                    "independent_review_outcome": milestone_review,
                }
            },
            source_taskpack_id="TASKPACK-002",
        )
        selected = milestone_queue["selected_item"]
        self.assertEqual(selected["reviewed_milestone_id"], "M0")
        self.assertEqual(selected["reviewed_task_ids"], ["TASK-A", "TASK-B"])
        self.assertNotIn("reviewed_task_id", selected)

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
                    "backlog_status": "ready",
                    "blockers": [],
                    "expected_output_artifacts": [],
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
                    "work_type": "semantic_review",
                    "depends_on": [],
                    "backlog_status": "ready",
                    "blockers": [],
                    "expected_output_artifacts": [],
                }
            ],
            errors,
        )
        self.assertIn("exactly one", errors[0])

    def test_milestone_review_requires_large_scope_and_complete_dependency_set(self):
        implementation_tasks = [
            {
                "task_id": "TASK-A",
                "milestone_id": "M0",
                "required_role": "implementation_worker",
                "risk_target": "L1",
                "depends_on": [],
            },
            {
                "task_id": "TASK-B",
                "milestone_id": "M0",
                "required_role": "implementation_worker",
                "risk_target": "L2",
                "depends_on": [],
            },
        ]
        review = {
            "task_id": "TASK-REVIEW",
            "milestone_id": "M0",
            "required_role": "reviewer",
            "work_type": "semantic_review",
            "review_scope": "milestone",
            "depends_on": ["TASK-A", "TASK-B"],
            "backlog_status": "ready",
            "blockers": [],
            "expected_output_artifacts": [],
        }
        errors = []
        _validate_independent_review_tasks(
            [*implementation_tasks, review],
            errors,
            review_mode="milestone",
        )
        self.assertEqual(errors, [])

        errors = []
        _validate_independent_review_tasks(
            [
                {**implementation_tasks[0]},
                {
                    **review,
                    "depends_on": ["TASK-A"],
                },
            ],
            errors,
            review_mode="milestone",
        )
        self.assertTrue(
            any("L0/L1-only milestone" in error for error in errors),
            errors,
        )

        errors = []
        _validate_independent_review_tasks(
            [*implementation_tasks, {**review, "depends_on": ["TASK-B"]}],
            errors,
            review_mode="milestone",
        )
        self.assertTrue(
            any("every pre-review implementation task" in error for error in errors),
            errors,
        )


if __name__ == "__main__":
    unittest.main()
