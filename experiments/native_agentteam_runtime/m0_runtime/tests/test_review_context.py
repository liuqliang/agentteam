import copy
import unittest

from experiments.native_agentteam_runtime.m0_runtime.agentteam_runtime \
    import review_context as review_context_module


REVIEW_CONTEXT_SCHEMA_VERSION = review_context_module.REVIEW_CONTEXT_SCHEMA_VERSION
ReviewContextError = review_context_module.ReviewContextError
build_review_context = review_context_module.build_review_context
review_context_sha256 = review_context_module.review_context_sha256
validate_review_context = review_context_module.validate_review_context
validate_review_context_binding = review_context_module.validate_review_context_binding


BASE_COMMIT = "a" * 40
FINAL_COMMIT = "b" * 40


def _task(task_id, attempt_id):
    return {
        "task_id": task_id,
        "attempt_id": attempt_id,
        "objective": f"Implement {task_id}.",
        "acceptance_criteria": ["Tests pass.", "Output is deterministic."],
        "read_scope": ["tests", "src"],
        "write_scope": ["src"],
    }


def _verification(task_id, attempt_id):
    return {
        "task_id": task_id,
        "attempt_id": attempt_id,
        "command": ["python3", "-m", "unittest", "tests.test_example"],
        "status": "passed",
        "exit_code": 0,
        "evidence_status": "complete",
        "artifact_path": f"verification/{attempt_id}.json",
        "artifact_sha256": "c" * 64,
    }


def _build(**overrides):
    values = {
        "milestone_id": "MILESTONE-REVIEW-CONTEXT-V1",
        "base_commit": BASE_COMMIT,
        "final_integration_commit": FINAL_COMMIT,
        "reviewed_tasks": [
            _task("TASK-B", "ATTEMPT-B"),
            _task("TASK-A", "ATTEMPT-A"),
        ],
        "changed_files": [
            {
                "path": "src/z.py",
                "status": "modified",
                "additions": 4,
                "deletions": 1,
                "source_sha256": "d" * 64,
                "size_bytes": 200,
                "excerpt": "z" * 40,
            },
            {
                "path": "src/a.py",
                "status": "added",
                "additions": 10,
                "deletions": 0,
                "source_sha256": "e" * 64,
                "size_bytes": 100,
                "excerpt": "a" * 40,
            },
        ],
        "controller_verifications": [
            _verification("TASK-B", "ATTEMPT-B"),
            _verification("TASK-A", "ATTEMPT-A"),
        ],
        "decision_references": ["DEC-B", "DEC-A"],
        "unresolved_item_references": [],
        "artifact_references": [
            {
                "reference": "ART-B",
                "artifact_path": "artifacts/b.json",
                "sha256": "f" * 64,
            }
        ],
    }
    values.update(overrides)
    return build_review_context(**values)


class ReviewContextTests(unittest.TestCase):
    def test_builder_is_versioned_canonical_and_deterministic(self):
        first = _build()
        second = _build(
            reviewed_tasks=list(reversed(first["reviewed_tasks"])),
            changed_files=list(reversed(first["changed_files"])),
            controller_verifications=list(reversed(first["controller_verifications"])),
            decision_references=list(reversed(first["decision_references"])),
        )

        self.assertEqual(first, second)
        self.assertEqual(first["schema_version"], REVIEW_CONTEXT_SCHEMA_VERSION)
        self.assertEqual(
            [item["task_id"] for item in first["reviewed_tasks"]],
            ["TASK-A", "TASK-B"],
        )
        self.assertEqual(
            [item["path"] for item in first["changed_files"]],
            ["src/a.py", "src/z.py"],
        )
        self.assertEqual(first["context_sha256"], review_context_sha256(first))
        self.assertEqual(validate_review_context(first), first)

    def test_builder_bounds_excerpts_after_canonical_path_order(self):
        context = _build(
            changed_files=[
                {"path": "src/z.py", "excerpt": "z" * 12},
                {"path": "src/a.py", "excerpt": "a" * 12},
            ],
            limits={
                "max_excerpt_chars_per_file": 8,
                "max_total_excerpt_chars": 10,
            },
        )

        first, second = context["changed_files"]
        self.assertEqual(first["path"], "src/a.py")
        self.assertEqual(first["excerpt"], "a" * 8)
        self.assertEqual(first["omitted_chars"], 4)
        self.assertEqual(second["excerpt"], "z" * 2)
        self.assertEqual(second["omitted_chars"], 10)
        self.assertEqual(context["summary"]["total_excerpt_chars"], 10)
        self.assertEqual(context["summary"]["truncated_file_count"], 2)
        self.assertNotIn("a" * 12, first["excerpt"])

    def test_binding_rejects_stale_final_integration_commit(self):
        context = _build()
        next_context = _build(final_integration_commit="9" * 40)

        self.assertNotEqual(
            context["context_sha256"],
            next_context["context_sha256"],
        )

        with self.assertRaisesRegex(ReviewContextError, "stale or mismatched"):
            validate_review_context_binding(
                context,
                final_integration_commit="9" * 40,
                context_sha256=context["context_sha256"],
            )

    def test_binding_rejects_dispatch_digest_mismatch(self):
        context = _build()

        with self.assertRaisesRegex(ReviewContextError, "dispatch SHA-256"):
            validate_review_context_binding(
                context,
                final_integration_commit=FINAL_COMMIT,
                context_sha256="0" * 64,
            )

    def test_validation_rejects_tampering_and_noncanonical_order(self):
        context = _build()
        tampered = copy.deepcopy(context)
        tampered["changed_files"][0]["excerpt"] = "tampered"
        tampered["changed_files"][0]["excerpt_chars"] = len("tampered")
        with self.assertRaisesRegex(ReviewContextError, "digest mismatch"):
            validate_review_context(tampered)

        reordered = copy.deepcopy(context)
        reordered["changed_files"].reverse()
        body = {
            key: value
            for key, value in reordered.items()
            if key != "context_sha256"
        }
        reordered["context_sha256"] = review_context_sha256(
            {**body, "context_sha256": "0" * 64}
        )
        with self.assertRaisesRegex(ReviewContextError, "canonically ordered"):
            validate_review_context(reordered)

    def test_builder_rejects_duplicate_paths_and_oversize_metadata(self):
        with self.assertRaisesRegex(ReviewContextError, "changed_files.path entries"):
            _build(changed_files=["src/a.py", "src/a.py"])
        with self.assertRaisesRegex(ReviewContextError, "objective"):
            _build(
                reviewed_tasks=[
                    {
                        **_task("TASK-A", "ATTEMPT-A"),
                        "objective": "x" * 4_001,
                    }
                ]
            )


if __name__ == "__main__":
    unittest.main()
