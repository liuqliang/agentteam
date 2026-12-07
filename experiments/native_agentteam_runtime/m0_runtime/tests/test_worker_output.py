import tempfile
import unittest
from pathlib import Path

from agentteam_runtime.m0_runtime import CodexRuntimeAdapter
from agentteam_runtime.worker_output import (
    WORKER_OUTPUT_SCHEMA_VERSION,
    build_worker_output_schema,
)


class WorkerOutputSchemaTests(unittest.TestCase):
    def test_implementation_worker_receives_strict_schema(self):
        schema = build_worker_output_schema(
            {
                "payload": {
                    "agent_role": "implementation_worker",
                    "required_deliverables": ["verification_summary"],
                    "evidence_policy": {"evidence_level": "L2"},
                }
            }
        )

        self.assertFalse(schema["additionalProperties"])
        output = schema["properties"]["output"]
        self.assertFalse(output["additionalProperties"])
        self.assertEqual(
            output["properties"]["schema_version"]["enum"],
            [WORKER_OUTPUT_SCHEMA_VERSION],
        )
        self.assertEqual(
            output["properties"]["evidence_summary"]["properties"][
                "evidence_level"
            ]["enum"],
            ["L2"],
        )
        self.assertIn("operator_summary", output["required"])
        self.assertIn("verification_additions", output["required"])
        self.assertIn("manual_gate", output["required"])
        self.assertEqual(
            output["properties"]["manual_gate"]["anyOf"][1],
            {"type": "null"},
        )

    def test_reviewer_does_not_receive_execution_worker_schema(self):
        self.assertIsNone(
            build_worker_output_schema(
                {"payload": {"agent_role": "reviewer"}}
            )
        )

    def test_repo_map_worker_receives_strict_schema(self):
        schema = build_worker_output_schema(
            {
                "payload": {
                    "agent_role": "repo_map_agent",
                    "required_deliverables": ["repo_map_handoff"],
                    "evidence_policy": {"evidence_level": "L0"},
                }
            }
        )

        self.assertIn("changed_files", schema["required"])

    def test_semantic_architecture_worker_receives_strict_schema(self):
        schema = build_worker_output_schema(
            {
                "payload": {
                    "agent_role": "semantic_architecture_agent",
                    "required_deliverables": ["semantic_resolution"],
                    "evidence_policy": {"evidence_level": "L3"},
                }
            }
        )

        self.assertEqual(
            schema["properties"]["output"]["properties"]["evidence_summary"]
            ["properties"]["evidence_level"]["enum"],
            ["L3"],
        )
        self.assertIn(
            "changed_files",
            schema["required"],
        )

    def test_codex_adapter_publishes_worker_schema_for_output_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter = CodexRuntimeAdapter(
                command=["codex", "exec"],
                output_dir=Path(tmp),
            )
            message = {
                "payload": {
                    "agent_role": "repair_worker",
                    "required_deliverables": [],
                    "evidence_policy": {"evidence_level": "L1"},
                }
            }

            schema_path = adapter._output_schema_path(message, Path(tmp))
            command = adapter._build_command(
                "/tmp/worktree",
                "/tmp/result.json",
                output_schema_path=schema_path,
            )

            self.assertTrue(schema_path.is_file())
            self.assertIn("--output-schema", command)
            self.assertEqual(
                command[command.index("--output-schema") + 1],
                str(schema_path),
            )


if __name__ == "__main__":
    unittest.main()
