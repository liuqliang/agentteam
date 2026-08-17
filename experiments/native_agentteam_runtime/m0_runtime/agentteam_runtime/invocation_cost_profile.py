"""Build deterministic context-cost diagnostics from retained Codex JSONL."""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

from .token_usage import parse_terminal_usage_from_jsonl


INVOCATION_COST_PROFILE_SCHEMA_VERSION = "invocation_cost_profile.v1"
_COMMAND_OUTPUT_FIELDS = ("aggregated_output", "output")
_PATH_REFERENCE_RE = re.compile(
    r"(?<![A-Za-z0-9_.-])(?:/[A-Za-z0-9_.@+~-]+(?:/[A-Za-z0-9_.@+~-]+)+"
    r"|[A-Za-z0-9_.@+~-]+(?:/[A-Za-z0-9_.@+~-]+)+)"
)
_IGNORED_PATH_REFERENCES = {
    "/bin/bash",
    "/usr/bin/env",
    "/usr/bin/python",
    "/usr/bin/python3",
}


def profile_codex_invocation_jsonl(path):
    """Profile one host-retained Codex JSONL transcript."""

    jsonl_path = Path(path).resolve(strict=True)
    if jsonl_path.is_symlink() or not jsonl_path.is_file():
        raise ValueError("Codex JSONL path must be a regular file")
    text = jsonl_path.read_text(encoding="utf-8")
    profile = profile_codex_invocation_text(text)
    profile["transcript"].update(
        {
            "path": str(jsonl_path),
            "bytes": jsonl_path.stat().st_size,
        }
    )
    return profile


def profile_codex_invocation_text(text):
    """Profile transcript text without treating diagnostics as token authority."""

    text = str(text or "")
    event_counts = Counter()
    category_counts = {}
    referenced_paths = Counter()
    malformed_lines = 0
    command_count = 0
    file_change_count = 0
    command_output_chars = 0
    commands_before_first_file_change = 0
    first_file_change_seen = False
    max_output = {
        "chars": 0,
        "category": None,
        "command_excerpt": None,
    }

    for raw_line in text.splitlines():
        if not raw_line.strip():
            continue
        try:
            event = json.loads(raw_line)
        except (TypeError, ValueError):
            malformed_lines += 1
            continue
        if not isinstance(event, dict):
            malformed_lines += 1
            continue
        event_type = str(event.get("type") or "unknown")
        event_counts[event_type] += 1
        item = event.get("item")
        if not isinstance(item, dict):
            continue
        item_type = item.get("type")
        if item_type == "file_change" and event_type in {
            "item.started",
            "item.completed",
        }:
            first_file_change_seen = True
        if event_type != "item.completed":
            continue
        if item_type == "file_change":
            file_change_count += 1
            continue
        if item_type != "command_execution":
            continue

        command_count += 1
        if not first_file_change_seen:
            commands_before_first_file_change += 1
        command = str(item.get("command") or "")
        output = _command_output(item)
        output_chars = len(output)
        command_output_chars += output_chars
        category = _command_category(command)
        bucket = category_counts.setdefault(
            category,
            {"command_count": 0, "output_chars": 0},
        )
        bucket["command_count"] += 1
        bucket["output_chars"] += output_chars
        if output_chars > max_output["chars"]:
            max_output = {
                "chars": output_chars,
                "category": category,
                "command_excerpt": command[:500],
            }
        for reference in set(_path_references(command)):
            referenced_paths[reference] += 1

    usage = parse_terminal_usage_from_jsonl(text)
    if isinstance(usage, dict):
        usage = dict(usage)
        input_tokens = usage.get("input_tokens")
        cached_tokens = usage.get("cached_input_tokens")
        usage["uncached_input_tokens"] = (
            max(input_tokens - cached_tokens, 0)
            if isinstance(input_tokens, int) and isinstance(cached_tokens, int)
            else None
        )

    return {
        "schema_version": INVOCATION_COST_PROFILE_SCHEMA_VERSION,
        "token_authority": "provider_terminal_usage",
        "provider_usage": usage,
        "transcript": {
            "path": None,
            "bytes": len(text.encode("utf-8")),
            "line_count": len(text.splitlines()),
            "malformed_line_count": malformed_lines,
            "event_counts": dict(sorted(event_counts.items())),
        },
        "tool_round_proxy": {
            "completed_tool_operations": command_count + file_change_count,
            "completed_command_count": command_count,
            "completed_file_change_count": file_change_count,
            "commands_before_first_file_change": (
                commands_before_first_file_change
            ),
        },
        "command_output": {
            "total_chars": command_output_chars,
            "max_single_command": max_output,
            "by_category": {
                key: category_counts[key]
                for key in sorted(category_counts)
            },
        },
        "repeated_path_references": [
            {"path": path, "command_count": count}
            for path, count in sorted(
                referenced_paths.items(),
                key=lambda item: (-item[1], item[0]),
            )
            if count > 1
        ][:20],
    }


def render_invocation_cost_profile(profile):
    """Render the high-signal fields used to compare long-cycle runs."""

    if profile.get("schema_version") != INVOCATION_COST_PROFILE_SCHEMA_VERSION:
        raise ValueError("invocation cost profile schema is unsupported")
    usage = profile.get("provider_usage") or {}
    rounds = profile["tool_round_proxy"]
    output = profile["command_output"]
    lines = [
        (
            "tokens: "
            f"total={usage.get('total_tokens')} "
            f"input={usage.get('input_tokens')} "
            f"cached_input={usage.get('cached_input_tokens')} "
            f"uncached_input={usage.get('uncached_input_tokens')} "
            f"output={usage.get('output_tokens')} "
            f"reasoning={usage.get('reasoning_tokens')}"
        ),
        (
            "tool_round_proxy: "
            f"completed={rounds['completed_tool_operations']} "
            f"commands={rounds['completed_command_count']} "
            f"file_changes={rounds['completed_file_change_count']} "
            "commands_before_first_change="
            f"{rounds['commands_before_first_file_change']}"
        ),
        (
            "command_output_chars: "
            f"total={output['total_chars']} "
            f"max={output['max_single_command']['chars']}"
        ),
    ]
    for category, values in output["by_category"].items():
        lines.append(
            f"category {category}: commands={values['command_count']} "
            f"output_chars={values['output_chars']}"
        )
    for item in profile["repeated_path_references"][:10]:
        lines.append(
            f"repeated_path: commands={item['command_count']} path={item['path']}"
        )
    return "\n".join(lines)


def _command_output(item):
    for field in _COMMAND_OUTPUT_FIELDS:
        value = item.get(field)
        if isinstance(value, str):
            return value
    return ""


def _command_category(command):
    lowered = command.lower()
    if "repo_context" in lowered or "repo-context" in lowered:
        return "repo_context"
    if any(
        marker in lowered
        for marker in (
            " pytest",
            "pytest ",
            " unittest",
            "unittest ",
            "compileall",
            "git diff --check",
        )
    ):
        return "verification"
    if re.search(r"(?:^|[;&|'\"\s])git(?:\s|$)", lowered):
        return "git"
    if any(
        marker in lowered
        for marker in (
            " sed ",
            "sed -",
            " rg ",
            "rg -",
            " cat ",
            "cat ",
            " head ",
            "tail ",
            " find ",
            "find ",
            " jq ",
            "jq ",
        )
    ):
        return "source_read"
    return "other"


def _path_references(command):
    for match in _PATH_REFERENCE_RE.finditer(command):
        value = match.group(0).rstrip(".,:;)")
        if value in _IGNORED_PATH_REFERENCES:
            continue
        yield value


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Profile retained Codex JSONL context cost without a model call."
    )
    parser.add_argument("jsonl", help="Path to one invocation stdout.jsonl")
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print the complete machine-readable profile.",
    )
    args = parser.parse_args(argv)
    profile = profile_codex_invocation_jsonl(args.jsonl)
    if args.json:
        print(json.dumps(profile, indent=2, sort_keys=True))
    else:
        print(render_invocation_cost_profile(profile))


if __name__ == "__main__":
    main()
