import json
import tempfile
import unittest
from pathlib import Path

from experiments.native_agentteam_runtime.m0_runtime.agentteam_runtime.agentteam import (
    _build_run_status_summary,
    _status_independent_review_lines,
    _status_latest_independent_review,
)
from experiments.native_agentteam_runtime.m0_runtime.agentteam_runtime.operator_report import (
    aggregate_model_invocation_usage,
    compact_model_invocation_usage_lines,
    render_run_completion_report,
)
from experiments.native_agentteam_runtime.m0_runtime.agentteam_runtime.review_context import (
    build_review_context,
    publish_review_context,
)
from experiments.native_agentteam_runtime.m0_runtime.agentteam_runtime.two_phase_scheduler import (
    _operator_task_report,
    _retained_review_context_evidence,
)


class ReviewContextReportingTests(unittest.TestCase):
    def test_milestone_context_metrics_are_retained_without_changing_v1(self):
        context = build_review_context(
            milestone_id="MILESTONE-REPORTING",
            base_commit="a" * 40,
            final_integration_commit="b" * 40,
            reviewed_tasks=[
                {
                    "task_id": "TASK-A",
                    "attempt_id": "TASK-A-ATTEMPT-001",
                    "objective": "Implement the bounded reporting fixture.",
                    "acceptance_criteria": ["focused test passes"],
                    "read_scope": ["src"],
                    "write_scope": ["src/report.py"],
                }
            ],
            changed_files=[
                {"path": "src/report.py", "excerpt": "+metric = 1\n"},
                {"path": "tests/test_report.py", "excerpt": "+assert metric\n"},
            ],
            controller_verifications=[],
        )
        with tempfile.TemporaryDirectory() as tmp:
            binding = publish_review_context(tmp, context)
            contract = {
                "schema_version": "independent_semantic_review.v2",
                **binding,
            }
            evidence = _retained_review_context_evidence(contract)

            self.assertEqual(
                evidence["evidence_schema_version"],
                "review_context_evidence.v1",
            )
            self.assertEqual(evidence["reviewed_file_count"], 2)
            self.assertEqual(evidence["reviewed_task_count"], 1)
            self.assertEqual(
                evidence["package_bytes"],
                Path(binding["review_context_path"]).stat().st_size,
            )
            self.assertEqual(
                evidence["review_context_sha256"],
                context["context_sha256"],
            )

        self.assertIsNone(
            _retained_review_context_evidence(
                {"schema_version": "independent_semantic_review.v1"}
            )
        )
        self.assertNotIn(
            "review_context_evidence",
            _operator_task_report(
                {},
                {
                    "task_id": "TASK-REVIEW-V1",
                    "validation_status": "accepted",
                    "worker_result_status": "completed",
                    "runtime_output": {},
                },
            ),
        )

    def test_usage_observability_is_attributed_by_role_and_invocation(self):
        events = [
            _start_event(
                "INV-WORKER",
                role="implementation_worker",
                stage="implementation_worker",
                task_id="TASK-A",
            ),
            _terminal_event(
                "INV-WORKER",
                role="implementation_worker",
                stage="implementation_worker",
                input_tokens=100,
                cached_input_tokens=10,
                output_tokens=20,
                reasoning_tokens=5,
                total_tokens=120,
                wall_time_seconds=2.5,
            ),
            _start_event(
                "INV-REVIEWER",
                role="reviewer",
                stage="reviewer",
                task_id="TASK-REVIEW",
            ),
            _terminal_event(
                "INV-REVIEWER",
                role="reviewer",
                stage="reviewer",
                input_tokens=200,
                cached_input_tokens=50,
                output_tokens=40,
                reasoning_tokens=15,
                total_tokens=240,
                wall_time_seconds=3.75,
            ),
        ]

        summary = aggregate_model_invocation_usage(events)

        self.assertEqual(summary["reviewer_invocation_count"], 1)
        reviewer = summary["role_breakdown"]["reviewer"]
        self.assertEqual(reviewer["invocation_count"], 1)
        self.assertEqual(reviewer["wall_time_seconds"], 3.75)
        self.assertEqual(
            reviewer["reported_token_totals"],
            {
                "input_tokens": 200,
                "cached_input_tokens": 50,
                "uncached_input_tokens": 150,
                "output_tokens": 40,
                "reasoning_tokens": 15,
                "total_tokens": 240,
                "contributing_invocation_count": 1,
            },
        )
        reviewer_invocation = next(
            item
            for item in summary["invocation_breakdown"]
            if item["invocation_id"] == "INV-REVIEWER"
        )
        self.assertEqual(reviewer_invocation["role"], "reviewer")
        self.assertEqual(reviewer_invocation["wall_time_seconds"], 3.75)
        self.assertEqual(
            reviewer_invocation["token_usage"]["uncached_input_tokens"],
            150,
        )
        compact = compact_model_invocation_usage_lines(summary)
        self.assertIn("Reviewer invocations: 1", compact)
        self.assertTrue(
            any("reviewer=1/tokens=240/wall=3.75s" in line for line in compact)
        )

        with tempfile.TemporaryDirectory() as tmp:
            work_root = Path(tmp) / "work"
            run_dir = work_root / "runs" / "usage-status"
            state_path = run_dir / "state" / "two_phase_scheduler_state.json"
            state_path.parent.mkdir(parents=True)
            state_path.write_text(
                json.dumps(
                    {
                        "scheduler_status": "idle",
                        "backlog": {"items": []},
                        "inflight_attempts": [],
                        "steps": [],
                    }
                ),
                encoding="utf-8",
            )
            (run_dir / "events.jsonl").write_text(
                "".join(
                    json.dumps({**event, "sequence": index}) + "\n"
                    for index, event in enumerate(events, start=1)
                ),
                encoding="utf-8",
            )
            status = _build_run_status_summary(
                {"project_key": "fixture", "work_root": str(work_root)},
                run_dir,
            )
        self.assertEqual(
            status["model_invocation_usage"]["reviewer_invocation_count"],
            1,
        )
        self.assertEqual(
            status["model_invocation_usage"]["role_breakdown"]["reviewer"][
                "wall_time_seconds"
            ],
            3.75,
        )

    def test_status_and_report_surface_retained_context_metrics(self):
        evidence = {
            "evidence_schema_version": "review_context_evidence.v1",
            "review_context_schema_version": "milestone_review_context.v1",
            "review_context_path": "/tmp/review-context.json",
            "review_context_sha256": "c" * 64,
            "final_integration_commit": "b" * 40,
            "package_bytes": 4096,
            "reviewed_file_count": 7,
            "reviewed_task_count": 3,
        }
        result = {
            "task_id": "TASK-REVIEW",
            "attempt_id": "TASK-REVIEW-ATTEMPT-001",
            "validation_status": "accepted",
            "worker_result_status": "completed",
            "runtime_output": {},
            "independent_review": {
                "schema_version": "independent_semantic_review.v2",
                "review_scope": "milestone",
                "recommendation": "accept",
                "task_or_milestone": "MILESTONE-REPORTING",
                "reviewed_task_ids": ["TASK-A", "TASK-B", "TASK-C"],
                "reviewed_attempt_ids": ["ATTEMPT-A", "ATTEMPT-B", "ATTEMPT-C"],
                "unresolved_items": [],
            },
            "independent_review_decision_id": "DEC-REVIEW",
            "review_context_evidence": evidence,
        }
        state = {
            "steps": [
                {
                    "step_status": "processed",
                    "validation_status": "accepted",
                    "result": result,
                }
            ]
        }

        status_review = _status_latest_independent_review(state)
        self.assertEqual(
            status_review["review_context_evidence"]["package_bytes"],
            4096,
        )
        self.assertIn(
            "review_context: package_bytes=4096 reviewed_files=7 reviewed_tasks=3",
            _status_independent_review_lines(status_review),
        )

        task_report = _operator_task_report({}, result)
        self.assertEqual(task_report["review_context_evidence"], evidence)
        markdown = render_run_completion_report(
            {
                "project": "fixture",
                "run_id": "RUN-REPORTING",
                "run_status": "completed",
                "run_outcome": "completed",
                "scheduler_status": "idle",
                "run_dir": "/tmp/RUN-REPORTING",
                "task_count": 1,
                "blocked_count": 0,
                "token_usage": {},
                "completion_summary": {},
                "operator_report": {"task_reports": [task_report]},
            }
        )
        self.assertIn(
            "Review context: package_bytes=4096, reviewed_files=7, reviewed_tasks=3",
            markdown,
        )


def _start_event(invocation_id, *, role, stage, task_id):
    return {
        "event_type": "model_invocation_started",
        "payload": {
            "invocation_id": invocation_id,
            "coverage_class": "supported_model_invocation",
            "role": role,
            "usage_stage": stage,
            "task_id": task_id,
            "attempt_id": f"{task_id}-ATTEMPT-001",
        },
    }


def _terminal_event(
    invocation_id,
    *,
    role,
    stage,
    input_tokens,
    cached_input_tokens,
    output_tokens,
    reasoning_tokens,
    total_tokens,
    wall_time_seconds,
):
    return {
        "event_type": "model_invocation_usage_recorded",
        "payload": {
            "usage_event_id": f"USAGE-{invocation_id}",
            "invocation_id": invocation_id,
            "coverage_class": "supported_model_invocation",
            "role": role,
            "usage_stage": stage,
            "terminal_status": "completed",
            "usage_status": "reported",
            "provider_usage_scope": "invocation",
            "input_tokens": input_tokens,
            "cached_input_tokens": cached_input_tokens,
            "output_tokens": output_tokens,
            "reasoning_tokens": reasoning_tokens,
            "total_tokens": total_tokens,
            "wall_time_seconds": wall_time_seconds,
        },
    }


if __name__ == "__main__":
    unittest.main()
