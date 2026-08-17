import json
import tempfile
import unittest
from pathlib import Path

from agentteam_runtime.invocation_cost_profile import (
    profile_codex_invocation_jsonl,
    profile_codex_invocation_text,
    render_invocation_cost_profile,
)


class InvocationCostProfileTests(unittest.TestCase):
    def test_profiles_usage_tool_rounds_outputs_and_repeated_paths(self):
        events = [
            {"type": "thread.started", "thread_id": "thread-1"},
            {
                "type": "item.completed",
                "item": {
                    "id": "cmd-1",
                    "type": "command_execution",
                    "command": "sed -n '1,80p' src/module.py",
                    "aggregated_output": "source output",
                },
            },
            {
                "type": "item.completed",
                "item": {
                    "id": "cmd-2",
                    "type": "command_execution",
                    "command": "sed -n '1,80p' state/repo_context.json src/module.py",
                    "aggregated_output": "repo context output",
                },
            },
            {
                "type": "item.started",
                "item": {"id": "patch-1", "type": "file_change"},
            },
            {
                "type": "item.completed",
                "item": {"id": "patch-1", "type": "file_change"},
            },
            {
                "type": "item.completed",
                "item": {
                    "id": "cmd-3",
                    "type": "command_execution",
                    "command": "python3 -m unittest tests.test_module src/module.py",
                    "aggregated_output": "ok",
                },
            },
            {
                "type": "turn.completed",
                "usage": {
                    "input_tokens": 1000,
                    "cached_input_tokens": 800,
                    "output_tokens": 120,
                    "reasoning_output_tokens": 20,
                },
            },
        ]
        transcript = "\n".join(json.dumps(event) for event in events)
        transcript += "\nnot-json\n"

        profile = profile_codex_invocation_text(transcript)

        self.assertEqual(profile["provider_usage"]["total_tokens"], 1120)
        self.assertEqual(profile["provider_usage"]["uncached_input_tokens"], 200)
        self.assertEqual(
            profile["tool_round_proxy"],
            {
                "completed_tool_operations": 4,
                "completed_command_count": 3,
                "completed_file_change_count": 1,
                "commands_before_first_file_change": 2,
            },
        )
        self.assertEqual(profile["command_output"]["total_chars"], 34)
        self.assertEqual(
            profile["command_output"]["by_category"],
            {
                "repo_context": {"command_count": 1, "output_chars": 19},
                "source_read": {"command_count": 1, "output_chars": 13},
                "verification": {"command_count": 1, "output_chars": 2},
            },
        )
        self.assertEqual(profile["transcript"]["malformed_line_count"], 1)
        self.assertEqual(
            profile["repeated_path_references"][0],
            {"path": "src/module.py", "command_count": 3},
        )
        rendered = render_invocation_cost_profile(profile)
        self.assertIn("total=1120", rendered)
        self.assertIn("commands_before_first_change=2", rendered)

    def test_file_profile_retains_resolved_path_and_byte_count(self):
        event = {
            "type": "turn.completed",
            "usage": {"input_tokens": 10, "output_tokens": 2},
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "stdout.jsonl"
            path.write_text(json.dumps(event) + "\n", encoding="utf-8")

            profile = profile_codex_invocation_jsonl(path)

            self.assertEqual(profile["transcript"]["path"], str(path.resolve()))
            self.assertEqual(profile["transcript"]["bytes"], path.stat().st_size)


if __name__ == "__main__":
    unittest.main()
