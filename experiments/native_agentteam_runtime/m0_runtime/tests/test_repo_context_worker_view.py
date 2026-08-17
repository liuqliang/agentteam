import json
import tempfile
import unittest
from pathlib import Path

from agentteam_runtime.repo_map import build_worker_repo_context_view


class RepoContextWorkerViewTests(unittest.TestCase):
    def test_worker_view_bounds_advisory_detail_and_retains_full_pointer(self):
        with tempfile.TemporaryDirectory() as tmp:
            full_path = Path(tmp) / "TASK-001-implementation_worker.json"
            context = {
                "repo_context_schema_version": "repo_context.v1",
                "repo_context_path": str(full_path),
                "task_id": "TASK-001",
                "agent_role": "implementation_worker",
                "repo_map_manifest_path": str(Path(tmp) / "manifest.json"),
                "selected_files": [
                    {
                        "path": "src/runtime.py",
                        "language": "python",
                        "category": "source",
                        "size_bytes": 100,
                        "selection_score": 150,
                        "selection_reasons": ["read_scope", "write_scope"],
                        "symbols": {
                            "imports": [f"pkg.import_{index}" for index in range(20)],
                            "functions": [
                                {"name": f"function_{index}", "line": index + 1}
                                for index in range(30)
                            ],
                            "classes": [
                                {"name": f"Class{index}", "line": index + 1}
                                for index in range(18)
                            ],
                        },
                    }
                ],
                "candidate_tests": [
                    {"path": f"tests/test_{index}.py", "language": "python"}
                    for index in range(15)
                ],
                "repository_structure": {
                    "structure_schema_version": "repo_structure.v1",
                    "tracked_file_count": 100,
                    "category_counts": [{"category": "source", "file_count": 80}],
                    "language_counts": [{"language": "python", "file_count": 100}],
                    "top_level_entries": [
                        {"path": f"large-{index}/"} for index in range(100)
                    ],
                    "task_scope_summaries": [
                        {"scope_type": "write", "scope": "src/runtime.py"}
                    ],
                },
                "warnings": [
                    {"warning": "file_too_large", "path": "src/large.py"},
                    {"warning": "file_too_large", "path": "src/large_2.py"},
                    {"warning": "parse_failed", "path": "src/broken.py"},
                ],
            }
            full_path.write_text(
                json.dumps(context, indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )

            view = build_worker_repo_context_view(context)
            stored = json.loads(Path(view["repo_context_path"]).read_text())

            self.assertEqual(stored, view)
            self.assertEqual(
                view["repo_context_schema_version"],
                "repo_context_worker_view.v1",
            )
            self.assertEqual(view["full_repo_context_path"], str(full_path))
            self.assertEqual(len(view["selected_files"]), 1)
            self.assertEqual(len(view["candidate_tests"]), 12)
            self.assertEqual(view["candidate_test_count"], 15)
            self.assertEqual(view["omitted_candidate_test_count"], 3)
            self.assertEqual(
                view["warning_summary"],
                {
                    "warning_count": 3,
                    "warning_kinds": ["file_too_large", "parse_failed"],
                },
            )
            self.assertNotIn("warnings", view)
            self.assertNotIn("top_level_entries", view["repository_structure"])
            selected = view["selected_files"][0]
            self.assertEqual(len(selected["symbols"]["functions"]), 24)
            self.assertEqual(
                selected["omitted_symbol_counts"],
                {"imports": 4, "functions": 6, "classes": 2},
            )

    def test_worker_view_requires_regular_full_context(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "missing.json"
            with self.assertRaisesRegex(ValueError, "regular file"):
                build_worker_repo_context_view(
                    {"repo_context_path": str(missing)}
                )


if __name__ == "__main__":
    unittest.main()
