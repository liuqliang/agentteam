"""Deterministic, bounded input package for aggregate semantic review.

The package is deliberately a navigation artifact rather than an authority
source.  It contains compact task metadata, changed-file statistics and
bounded excerpts; callers retain Git, taskpacks and controller artifacts as
the authoritative sources referenced by the package.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import stat
from pathlib import Path, PurePosixPath

from .experiment_contract import canonical_json_bytes


REVIEW_CONTEXT_SCHEMA_VERSION = "milestone_review_context.v1"
REVIEW_CONTEXT_DIGEST_ALGORITHM = "sha256"
DEFAULT_REVIEW_CONTEXT_LIMITS = {
    "max_artifact_references": 256,
    "max_changed_files": 512,
    "max_context_bytes": 131_072,
    "max_excerpt_chars_per_file": 2_000,
    "max_reference_entries": 256,
    "max_reviewed_tasks": 128,
    "max_total_excerpt_chars": 20_000,
    "max_verifications": 256,
}

_TOP_LEVEL_FIELDS = {
    "schema_version",
    "digest_algorithm",
    "context_sha256",
    "milestone_id",
    "base_commit",
    "final_integration_commit",
    "git_object_format",
    "reviewed_tasks",
    "changed_files",
    "controller_verifications",
    "decision_references",
    "unresolved_item_references",
    "artifact_references",
    "limits",
    "summary",
}
_TASK_FIELDS = {
    "task_id",
    "attempt_ids",
    "objective",
    "acceptance_criteria",
    "read_scope",
    "write_scope",
}
_CHANGED_FILE_FIELDS = {
    "path",
    "status",
    "additions",
    "deletions",
    "source_sha256",
    "size_bytes",
    "excerpt",
    "excerpt_chars",
    "omitted_chars",
}
_VERIFICATION_FIELDS = {
    "task_id",
    "attempt_id",
    "commands",
    "status",
    "exit_code",
    "evidence_status",
    "artifact_path",
    "artifact_sha256",
}
_REFERENCE_FIELDS = {"reference", "artifact_path", "sha256"}
_SUMMARY_FIELDS = {
    "reviewed_task_count",
    "reviewed_attempt_count",
    "reviewed_file_count",
    "verification_count",
    "total_excerpt_chars",
    "truncated_file_count",
}
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_GIT_OBJECT_FORMAT_LENGTHS = {"sha1": 40, "sha256": 64}


class ReviewContextError(RuntimeError):
    """Raised when a review context is unbounded, non-canonical or stale."""


def build_review_context(
    *,
    milestone_id,
    base_commit,
    final_integration_commit,
    reviewed_tasks,
    changed_files,
    controller_verifications,
    decision_references=(),
    unresolved_item_references=(),
    artifact_references=(),
    git_object_format="sha1",
    limits=None,
):
    """Build one canonical context bound to the final integrated Git commit.

    Input collection order is not significant.  Excerpts are allocated after
    changed paths are sorted, so both truncation and the resulting digest are
    deterministic for equivalent inputs.
    """
    normalized_limits = _normalize_limits(limits)
    milestone_id = _require_string(milestone_id, "milestone_id", 200)
    _require_git_object(base_commit, git_object_format, "base_commit")
    _require_git_object(
        final_integration_commit,
        git_object_format,
        "final_integration_commit",
    )

    tasks = sorted(
        (
            _normalize_task(item)
            for item in _require_list(reviewed_tasks, "reviewed_tasks")
        ),
        key=lambda item: item["task_id"],
    )
    _require_count(tasks, normalized_limits["max_reviewed_tasks"], "reviewed_tasks")
    _require_unique((item["task_id"] for item in tasks), "reviewed_tasks.task_id")

    pending_files = sorted(
        (
            _normalize_changed_file_input(item)
            for item in _require_list(changed_files, "changed_files")
        ),
        key=lambda item: item["path"],
    )
    _require_count(
        pending_files,
        normalized_limits["max_changed_files"],
        "changed_files",
    )
    _require_unique((item["path"] for item in pending_files), "changed_files.path")
    files = _allocate_excerpts(pending_files, normalized_limits)

    verifications = sorted(
        (
            _normalize_verification(item)
            for item in _require_list(
                controller_verifications,
                "controller_verifications",
            )
        ),
        key=_canonical_sort_key,
    )
    _require_count(
        verifications,
        normalized_limits["max_verifications"],
        "controller_verifications",
    )
    _require_unique(
        (_canonical_sort_key(item) for item in verifications),
        "controller_verifications",
    )

    decisions = _normalize_references(
        decision_references,
        "decision_references",
        normalized_limits["max_reference_entries"],
    )
    unresolved = _normalize_references(
        unresolved_item_references,
        "unresolved_item_references",
        normalized_limits["max_reference_entries"],
    )
    artifacts = _normalize_references(
        artifact_references,
        "artifact_references",
        normalized_limits["max_artifact_references"],
    )

    body = {
        "schema_version": REVIEW_CONTEXT_SCHEMA_VERSION,
        "digest_algorithm": REVIEW_CONTEXT_DIGEST_ALGORITHM,
        "milestone_id": milestone_id,
        "base_commit": base_commit,
        "final_integration_commit": final_integration_commit,
        "git_object_format": git_object_format,
        "reviewed_tasks": tasks,
        "changed_files": files,
        "controller_verifications": verifications,
        "decision_references": decisions,
        "unresolved_item_references": unresolved,
        "artifact_references": artifacts,
        "limits": normalized_limits,
        "summary": {
            "reviewed_task_count": len(tasks),
            "reviewed_attempt_count": sum(len(item["attempt_ids"]) for item in tasks),
            "reviewed_file_count": len(files),
            "verification_count": len(verifications),
            "total_excerpt_chars": sum(item["excerpt_chars"] for item in files),
            "truncated_file_count": sum(
                item["omitted_chars"] > 0 for item in files
            ),
        },
    }
    context = {
        **body,
        "context_sha256": hashlib.sha256(canonical_json_bytes(body)).hexdigest(),
    }
    context = _json_snapshot(context, "review context")
    context_size = len(canonical_json_bytes(context))
    if context_size > normalized_limits["max_context_bytes"]:
        raise ReviewContextError(
            "review context exceeds limits.max_context_bytes: "
            f"{context_size} > {normalized_limits['max_context_bytes']}"
        )
    return context


def review_context_sha256(context):
    """Return the digest of the context body (excluding its digest field)."""
    snapshot = _json_snapshot(context, "review context")
    if "context_sha256" not in snapshot:
        raise ReviewContextError("review context has no context_sha256 field")
    snapshot.pop("context_sha256")
    return hashlib.sha256(canonical_json_bytes(snapshot)).hexdigest()


def validate_review_context(
    context,
    *,
    expected_final_integration_commit=None,
    expected_context_sha256=None,
):
    """Validate schema, bounds, digest and optional provider-dispatch binding."""
    snapshot = _json_snapshot(context, "review context")
    _require_exact_fields(snapshot, _TOP_LEVEL_FIELDS, "review context")
    if snapshot["schema_version"] != REVIEW_CONTEXT_SCHEMA_VERSION:
        raise ReviewContextError(
            "unsupported review context schema_version: "
            f"{snapshot['schema_version']!r}"
        )
    if snapshot["digest_algorithm"] != REVIEW_CONTEXT_DIGEST_ALGORITHM:
        raise ReviewContextError("review context digest_algorithm must be sha256")
    embedded_digest = snapshot["context_sha256"]
    _require_sha256(embedded_digest, "context_sha256", allow_none=False)
    actual_digest = review_context_sha256(snapshot)
    if embedded_digest != actual_digest:
        raise ReviewContextError("review context SHA-256 digest mismatch")

    rebuilt = build_review_context(
        milestone_id=snapshot["milestone_id"],
        base_commit=snapshot["base_commit"],
        final_integration_commit=snapshot["final_integration_commit"],
        git_object_format=snapshot["git_object_format"],
        reviewed_tasks=snapshot["reviewed_tasks"],
        changed_files=snapshot["changed_files"],
        controller_verifications=snapshot["controller_verifications"],
        decision_references=snapshot["decision_references"],
        unresolved_item_references=snapshot["unresolved_item_references"],
        artifact_references=snapshot["artifact_references"],
        limits=snapshot["limits"],
    )
    if rebuilt != snapshot:
        raise ReviewContextError(
            "review context is not canonically ordered or summarized"
        )

    if expected_context_sha256 is not None:
        _require_sha256(
            expected_context_sha256,
            "expected_context_sha256",
            allow_none=False,
        )
        if embedded_digest != expected_context_sha256:
            raise ReviewContextError(
                "review context differs from dispatch SHA-256 binding"
            )
    if expected_final_integration_commit is not None:
        _require_git_object(
            expected_final_integration_commit,
            snapshot["git_object_format"],
            "expected_final_integration_commit",
        )
        if snapshot["final_integration_commit"] != expected_final_integration_commit:
            raise ReviewContextError(
                "review context has a stale or mismatched final integration commit"
            )
    return copy.deepcopy(snapshot)


def validate_review_context_binding(
    context,
    *,
    final_integration_commit,
    context_sha256,
):
    """Fail closed unless a package matches both dispatch binding values."""
    return validate_review_context(
        context,
        expected_final_integration_commit=final_integration_commit,
        expected_context_sha256=context_sha256,
    )


def publish_review_context(run_dir, context):
    """Publish a validated context under its controller-owned digest."""
    context = validate_review_context(context)
    path = (
        Path(run_dir)
        / "review-contexts"
        / f"{context['context_sha256']}.json"
    )
    content = canonical_json_bytes(context) + b"\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        metadata = path.lstat()
        if (
            stat.S_ISLNK(metadata.st_mode)
            or not stat.S_ISREG(metadata.st_mode)
            or metadata.st_nlink != 1
            or path.read_bytes() != content
        ):
            raise ReviewContextError(
                "review context artifact conflicts with existing state"
            )
    else:
        descriptor = os.open(
            path,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
            0o600,
        )
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
    return {
        "review_context_schema_version": context["schema_version"],
        "review_context_path": str(path.resolve()),
        "review_context_sha256": context["context_sha256"],
        "review_context_final_integration_commit": context[
            "final_integration_commit"
        ],
    }


def load_review_context_binding(
    path,
    *,
    final_integration_commit,
    context_sha256,
):
    """Load an immutable regular file and validate its dispatch binding."""
    path = Path(path)
    try:
        metadata = path.lstat()
    except OSError as exc:
        raise ReviewContextError("review context artifact is unavailable") from exc
    if (
        stat.S_ISLNK(metadata.st_mode)
        or not stat.S_ISREG(metadata.st_mode)
        or metadata.st_nlink != 1
    ):
        raise ReviewContextError(
            "review context artifact must be one regular non-linked file"
        )
    try:
        context = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ReviewContextError("review context artifact is invalid JSON") from exc
    return validate_review_context_binding(
        context,
        final_integration_commit=final_integration_commit,
        context_sha256=context_sha256,
    )


def _normalize_limits(limits):
    if limits is None:
        return dict(DEFAULT_REVIEW_CONTEXT_LIMITS)
    if not isinstance(limits, dict):
        raise ReviewContextError("limits must be an object")
    unknown = set(limits) - set(DEFAULT_REVIEW_CONTEXT_LIMITS)
    if unknown:
        raise ReviewContextError(
            "limits has unsupported fields: " + ", ".join(sorted(unknown))
        )
    normalized = dict(DEFAULT_REVIEW_CONTEXT_LIMITS)
    normalized.update(limits)
    for field, value in normalized.items():
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            raise ReviewContextError(f"limits.{field} must be an integer >= 1")
    return normalized


def _normalize_task(value):
    if not isinstance(value, dict):
        raise ReviewContextError("reviewed_tasks entries must be objects")
    allowed = _TASK_FIELDS | {"attempt_id"}
    unknown = set(value) - allowed
    if unknown:
        raise ReviewContextError(
            "reviewed_tasks entry has unsupported fields: "
            + ", ".join(sorted(unknown))
        )
    task_id = _require_string(value.get("task_id"), "reviewed_tasks.task_id", 200)
    attempt_ids = value.get("attempt_ids")
    if attempt_ids is None and value.get("attempt_id") is not None:
        attempt_ids = [value["attempt_id"]]
    attempt_ids = _normalize_string_set(
        attempt_ids,
        "reviewed_tasks.attempt_ids",
        required=True,
        entry_limit=200,
        count_limit=64,
    )
    return {
        "task_id": task_id,
        "attempt_ids": attempt_ids,
        "objective": _require_string(
            value.get("objective"),
            "reviewed_tasks.objective",
            4_000,
        ),
        "acceptance_criteria": _normalize_string_set(
            value.get("acceptance_criteria", []),
            "reviewed_tasks.acceptance_criteria",
            required=False,
            entry_limit=1_000,
            count_limit=128,
        ),
        "read_scope": _normalize_string_set(
            value.get("read_scope", []),
            "reviewed_tasks.read_scope",
            required=False,
            entry_limit=500,
            count_limit=256,
        ),
        "write_scope": _normalize_string_set(
            value.get("write_scope", []),
            "reviewed_tasks.write_scope",
            required=False,
            entry_limit=500,
            count_limit=256,
        ),
    }


def _normalize_changed_file_input(value):
    if isinstance(value, str):
        value = {"path": value}
    if not isinstance(value, dict):
        raise ReviewContextError("changed_files entries must be objects or paths")
    allowed = _CHANGED_FILE_FIELDS | {"diff_excerpt"}
    unknown = set(value) - allowed
    if unknown:
        raise ReviewContextError(
            "changed_files entry has unsupported fields: "
            + ", ".join(sorted(unknown))
        )
    path = _normalize_repo_path(value.get("path"), "changed_files.path")
    excerpt = value.get("excerpt", value.get("diff_excerpt", ""))
    if not isinstance(excerpt, str):
        raise ReviewContextError("changed_files.excerpt must be a string")
    excerpt = excerpt.replace("\r\n", "\n").replace("\r", "\n")
    supplied_excerpt_chars = value.get("excerpt_chars")
    if supplied_excerpt_chars is not None and supplied_excerpt_chars != len(excerpt):
        raise ReviewContextError("changed_files.excerpt_chars does not match excerpt")
    return {
        "path": path,
        "status": _require_string(
            value.get("status", "modified"),
            "changed_files.status",
            40,
        ),
        "additions": _optional_non_negative_int(
            value.get("additions"),
            "changed_files.additions",
        ),
        "deletions": _optional_non_negative_int(
            value.get("deletions"),
            "changed_files.deletions",
        ),
        "source_sha256": _require_sha256(
            value.get("source_sha256"),
            "changed_files.source_sha256",
            allow_none=True,
        ),
        "size_bytes": _optional_non_negative_int(
            value.get("size_bytes"),
            "changed_files.size_bytes",
        ),
        "excerpt": excerpt,
        "omitted_chars": _non_negative_int(
            value.get("omitted_chars", 0),
            "changed_files.omitted_chars",
        ),
    }


def _allocate_excerpts(files, limits):
    remaining = limits["max_total_excerpt_chars"]
    result = []
    for item in files:
        raw_excerpt = item["excerpt"]
        kept_chars = min(
            len(raw_excerpt),
            limits["max_excerpt_chars_per_file"],
            remaining,
        )
        excerpt = raw_excerpt[:kept_chars]
        remaining -= kept_chars
        result.append(
            {
                **item,
                "excerpt": excerpt,
                "excerpt_chars": len(excerpt),
                "omitted_chars": item["omitted_chars"] + len(raw_excerpt) - kept_chars,
            }
        )
    return result


def _normalize_verification(value):
    if not isinstance(value, dict):
        raise ReviewContextError("controller_verifications entries must be objects")
    allowed = _VERIFICATION_FIELDS | {"command"}
    unknown = set(value) - allowed
    if unknown:
        raise ReviewContextError(
            "controller_verifications entry has unsupported fields: "
            + ", ".join(sorted(unknown))
        )
    commands = value.get("commands")
    if commands is None and value.get("command") is not None:
        commands = [value["command"]]
    if commands is None:
        commands = []
    if not isinstance(commands, list) or len(commands) > 64:
        raise ReviewContextError(
            "controller_verifications.commands must contain at most 64 commands"
        )
    normalized_commands = []
    for command in commands:
        if not isinstance(command, list) or not command or len(command) > 128:
            raise ReviewContextError(
                "controller_verifications.commands entries must be non-empty argv lists"
            )
        normalized_commands.append(
            [
                _require_string(
                    part,
                    "controller_verifications.commands argv",
                    2_000,
                )
                for part in command
            ]
        )
    normalized_commands.sort(key=_canonical_sort_key)
    return {
        "task_id": _require_string(
            value.get("task_id"),
            "controller_verifications.task_id",
            200,
        ),
        "attempt_id": _require_string(
            value.get("attempt_id"),
            "controller_verifications.attempt_id",
            200,
        ),
        "commands": normalized_commands,
        "status": _require_string(
            value.get("status"),
            "controller_verifications.status",
            80,
        ),
        "exit_code": _optional_int(
            value.get("exit_code"),
            "controller_verifications.exit_code",
        ),
        "evidence_status": _optional_string(
            value.get("evidence_status"),
            "controller_verifications.evidence_status",
            80,
        ),
        "artifact_path": _optional_string(
            value.get("artifact_path"),
            "controller_verifications.artifact_path",
            1_000,
        ),
        "artifact_sha256": _require_sha256(
            value.get("artifact_sha256"),
            "controller_verifications.artifact_sha256",
            allow_none=True,
        ),
    }


def _normalize_references(values, field, limit):
    result = []
    for value in _require_list(values, field):
        if isinstance(value, str):
            value = {"reference": value}
        if not isinstance(value, dict):
            raise ReviewContextError(f"{field} entries must be strings or objects")
        _require_exact_fields(
            {
                "reference": value.get("reference"),
                "artifact_path": value.get("artifact_path"),
                "sha256": value.get("sha256"),
            },
            _REFERENCE_FIELDS,
            f"{field} entry",
        )
        unknown = set(value) - _REFERENCE_FIELDS
        if unknown:
            raise ReviewContextError(
                f"{field} entry has unsupported fields: "
                + ", ".join(sorted(unknown))
            )
        result.append(
            {
                "reference": _require_string(
                    value.get("reference"),
                    f"{field}.reference",
                    500,
                ),
                "artifact_path": _optional_string(
                    value.get("artifact_path"),
                    f"{field}.artifact_path",
                    1_000,
                ),
                "sha256": _require_sha256(
                    value.get("sha256"),
                    f"{field}.sha256",
                    allow_none=True,
                ),
            }
        )
    result.sort(key=_canonical_sort_key)
    _require_count(result, limit, field)
    _require_unique((_canonical_sort_key(item) for item in result), field)
    return result


def _normalize_string_set(values, field, *, required, entry_limit, count_limit):
    values = _require_list(values, field)
    if required and not values:
        raise ReviewContextError(f"{field} must be non-empty")
    _require_count(values, count_limit, field)
    normalized = sorted(_require_string(item, field, entry_limit) for item in values)
    _require_unique(normalized, field)
    return normalized


def _normalize_repo_path(value, field):
    value = _require_string(value, field, 1_000).replace("\\", "/")
    path = PurePosixPath(value)
    if path.is_absolute() or value in {".", ".."} or ".." in path.parts:
        raise ReviewContextError(f"{field} must be a repository-relative path")
    normalized = path.as_posix()
    if normalized != value or "\x00" in value:
        raise ReviewContextError(
            f"{field} must be a normalized repository-relative path"
        )
    return normalized


def _require_git_object(value, object_format, field):
    length = _GIT_OBJECT_FORMAT_LENGTHS.get(object_format)
    if length is None:
        raise ReviewContextError("git_object_format must be sha1 or sha256")
    if (
        not isinstance(value, str)
        or len(value) != length
        or re.fullmatch(r"[0-9a-f]+", value) is None
    ):
        raise ReviewContextError(
            f"{field} must be a lowercase {object_format} Git object id"
        )
    return value


def _require_sha256(value, field, *, allow_none):
    if value is None and allow_none:
        return None
    if not isinstance(value, str) or _SHA256.fullmatch(value) is None:
        raise ReviewContextError(f"{field} must be a lowercase SHA-256 digest")
    return value


def _require_string(value, field, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ReviewContextError(
            f"{field} must be a non-empty string up to {limit} characters"
        )
    return value


def _optional_string(value, field, limit):
    if value is None:
        return None
    return _require_string(value, field, limit)


def _require_list(value, field):
    if not isinstance(value, (list, tuple)):
        raise ReviewContextError(f"{field} must be a list")
    return list(value)


def _require_count(values, limit, field):
    if len(values) > limit:
        raise ReviewContextError(f"{field} exceeds its limit of {limit} entries")


def _require_unique(values, field):
    values = list(values)
    if len(set(values)) != len(values):
        raise ReviewContextError(f"{field} entries must be unique")


def _optional_non_negative_int(value, field):
    if value is None:
        return None
    return _non_negative_int(value, field)


def _non_negative_int(value, field):
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ReviewContextError(f"{field} must be a non-negative integer")
    return value


def _optional_int(value, field):
    if value is None:
        return None
    if not isinstance(value, int) or isinstance(value, bool):
        raise ReviewContextError(f"{field} must be an integer or null")
    return value


def _require_exact_fields(value, fields, label):
    if set(value) != fields:
        raise ReviewContextError(
            f"{label} fields must be exactly: " + ", ".join(sorted(fields))
        )


def _canonical_sort_key(value):
    return canonical_json_bytes(value).decode("ascii")


def _json_snapshot(value, label):
    if not isinstance(value, dict):
        raise ReviewContextError(f"{label} must be an object")
    try:
        return json.loads(canonical_json_bytes(value).decode("ascii"))
    except (TypeError, ValueError, json.JSONDecodeError) as exc:
        raise ReviewContextError(f"{label} must contain canonical JSON values") from exc
