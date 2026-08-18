"""Independent semantic-review contracts and durable controller records."""

from __future__ import annotations

import hashlib
import json
import os
from copy import deepcopy
from pathlib import Path

from .decision_ledger import DecisionLedger
from .decision_runtime import inherited_decision_id
from .experiment_contract import canonical_json_bytes
from .review_context import (
    REVIEW_CONTEXT_SCHEMA_VERSION,
    ReviewContextError,
    load_review_context_binding,
)


REVIEW_SCHEMA_VERSION = "independent_semantic_review.v1"
MILESTONE_REVIEW_SCHEMA_VERSION = "independent_semantic_review.v2"
MILESTONE_REVIEW_SCOPE = "milestone"
REVIEW_RECOMMENDATIONS = ("accept", "repair", "replan", "escalate_l3")
CANONICAL_REVIEWER_ROLE = "reviewer"
REVIEWER_ROLE_ALIASES = frozenset(
    {CANONICAL_REVIEWER_ROLE, "code_reviewer", "semantic_reviewer"}
)
REVIEW_WORK_TYPES = frozenset({"semantic_review", "code_review"})
REVIEWER_ROLES = REVIEWER_ROLE_ALIASES


class IndependentReviewError(RuntimeError):
    """Raised when a semantic review is not independent or lineage-bound."""


def is_independent_reviewer_task(task):
    return isinstance(task, dict) and task.get("required_role") in REVIEWER_ROLES


def classify_independent_review_attempt(runtime_result, diff_audit=None):
    """Validate the read-only runtime envelope before accepting review semantics."""
    if runtime_result.get("result_status") != "completed":
        status = runtime_result.get("result_status")
        return {
            "validation_status": "rejected",
            "failure_category": (
                status if status in {"blocked", "cancelled"} else "runtime_error"
            ),
            "retryable": status not in {"blocked", "cancelled"},
        }
    if runtime_result.get("changed_files"):
        return {
            "validation_status": "rejected",
            "failure_category": "reviewer_source_change",
            "retryable": False,
        }
    if isinstance(diff_audit, dict):
        if diff_audit.get("actual_changed_files"):
            return {
                "validation_status": "rejected",
                "failure_category": "reviewer_source_change",
                "retryable": False,
            }
        if diff_audit.get("diff_status") != "matched":
            return {
                "validation_status": "rejected",
                "failure_category": "diff_mismatch",
                "retryable": False,
            }
    return {
        "validation_status": "accepted",
        "failure_category": None,
        "retryable": False,
        "semantic_validation": None,
        "semantic_review_required": False,
        "semantic_review_reasons": [],
    }


def build_review_dispatch_contract(
    task,
    dependency_result,
    *,
    review_context_binding=None,
):
    """Build the compact controller-owned lineage a reviewer must echo."""
    if not is_independent_reviewer_task(task):
        return None
    if task.get("review_scope") == MILESTONE_REVIEW_SCOPE:
        dependency_results = _dependency_results(dependency_result)
        if not dependency_results:
            raise IndependentReviewError(
                "milestone reviewer has no completed implementation dependencies"
            )
        final_result = dependency_results[-1]
        contract = {
            "schema_version": MILESTONE_REVIEW_SCHEMA_VERSION,
            "review_scope": MILESTONE_REVIEW_SCOPE,
            "recommendation_values": list(REVIEW_RECOMMENDATIONS),
            "required_output_key": "independent_review",
            "reviewed_task_ids": [result.get("task_id") for result in dependency_results],
            "reviewed_attempt_ids": [
                result.get("attempt_id") for result in dependency_results
            ],
            "task_or_milestone": task.get("milestone_id")
            or final_result.get("milestone_id")
            or final_result.get("task_id"),
            "reviewed_code_state": _reviewed_code_state(final_result),
            "controller_verifications": [
                {
                    "task_id": result.get("task_id"),
                    "attempt_id": result.get("attempt_id"),
                    **_controller_verification(result),
                }
                for result in dependency_results
            ],
            "required_fields": [
                "schema_version",
                "review_scope",
                "recommendation",
                "reviewed_task_ids",
                "reviewed_attempt_ids",
                "task_or_milestone",
                "reviewed_code_state",
                "controller_verifications",
                "evidence_references",
                "rationale",
                "unresolved_items",
                "reviewer",
            ],
        }
        if review_context_binding is not None:
            contract.update(
                _validate_review_context_binding_fields(
                    review_context_binding,
                    reviewed_code_state=contract["reviewed_code_state"],
                )
            )
        return contract
    dependency_result = _single_dependency_result(dependency_result)
    reviewed_code_state = _reviewed_code_state(dependency_result)
    return {
        "schema_version": REVIEW_SCHEMA_VERSION,
        "recommendation_values": list(REVIEW_RECOMMENDATIONS),
        "required_output_key": "independent_review",
        "reviewed_task_id": dependency_result.get("task_id"),
        "reviewed_attempt_id": dependency_result.get("attempt_id"),
        "task_or_milestone": (
            dependency_result.get("milestone_id")
            or dependency_result.get("task_id")
        ),
        "reviewed_code_state": reviewed_code_state,
        "controller_verification": _controller_verification(dependency_result),
        "required_fields": [
            "schema_version",
            "recommendation",
            "reviewed_task_id",
            "reviewed_attempt_id",
            "task_or_milestone",
            "reviewed_code_state",
            "controller_verification",
            "evidence_references",
            "rationale",
            "unresolved_items",
            "reviewer",
        ],
    }


def build_independent_review_output_schema(
    dispatch_contract,
    *,
    reviewer_agent_id,
    reviewer_role,
):
    """Build the strict Codex final-output schema for one review dispatch."""
    _require_string(reviewer_agent_id, "reviewer_agent_id", 200)
    _require_string(reviewer_role, "reviewer_role", 100)
    if not isinstance(dispatch_contract, dict):
        raise IndependentReviewError(
            "independent semantic-review contract is unavailable"
        )
    schema_version = dispatch_contract.get("schema_version")
    if schema_version not in {
        REVIEW_SCHEMA_VERSION,
        MILESTONE_REVIEW_SCHEMA_VERSION,
    }:
        raise IndependentReviewError(
            "independent semantic-review contract schema is unsupported"
        )
    recommendations = dispatch_contract.get("recommendation_values")
    if recommendations != list(REVIEW_RECOMMENDATIONS):
        raise IndependentReviewError(
            "independent semantic-review recommendation contract is invalid"
        )

    review_properties = {
        "schema_version": {
            "type": "string",
            "enum": [schema_version],
        },
        "recommendation": {
            "type": "string",
            "enum": list(REVIEW_RECOMMENDATIONS),
        },
        "task_or_milestone": {
            "type": "string",
            "enum": [dispatch_contract["task_or_milestone"]],
        },
        "reviewed_code_state": _reviewed_code_state_output_schema(),
        "evidence_references": _compact_string_array_output_schema(
        ),
        "rationale": {"type": "string"},
        "unresolved_items": _compact_string_array_output_schema(
        ),
        "reviewer": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "agent_id": {
                    "type": "string",
                    "enum": [reviewer_agent_id],
                },
                "role": {
                    "type": "string",
                    "enum": [reviewer_role],
                },
            },
            "required": ["agent_id", "role"],
        },
    }
    if schema_version == MILESTONE_REVIEW_SCHEMA_VERSION:
        review_properties.update(
            {
                "review_scope": {
                    "type": "string",
                    "enum": [MILESTONE_REVIEW_SCOPE],
                },
                "reviewed_task_ids": _lineage_array_output_schema(),
                "reviewed_attempt_ids": _lineage_array_output_schema(),
                "controller_verifications": {
                    "type": "array",
                    "items": _controller_verification_output_schema(
                        milestone=True,
                    ),
                },
            }
        )
    else:
        review_properties.update(
            {
                "reviewed_task_id": {
                    "type": "string",
                    "enum": [dispatch_contract["reviewed_task_id"]],
                },
                "reviewed_attempt_id": {
                    "type": "string",
                    "enum": [dispatch_contract["reviewed_attempt_id"]],
                },
                "controller_verification": (
                    _controller_verification_output_schema(milestone=False)
                ),
            }
        )

    required_fields = list(dispatch_contract.get("required_fields") or [])
    if set(required_fields) != set(review_properties):
        raise IndependentReviewError(
            "independent semantic-review required_fields are invalid"
        )
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "result_status": {
                "type": "string",
                "enum": ["completed"],
            },
            "changed_files": {
                "type": "array",
                "items": {"type": "string"},
                "maxItems": 0,
            },
            "output": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "independent_review": {
                        "type": "object",
                        "additionalProperties": False,
                        "properties": review_properties,
                        "required": required_fields,
                    }
                },
                "required": ["independent_review"],
            },
        },
        "required": ["result_status", "changed_files", "output"],
    }


def validate_independent_review(
    review,
    *,
    dispatch_contract,
    reviewer_agent_id,
    reviewer_role,
    implementation_agent_id=None,
    implementation_agent_ids=None,
):
    if not isinstance(review, dict):
        raise IndependentReviewError("output.independent_review must be an object")
    required = set(dispatch_contract["required_fields"])
    if set(review) != required:
        raise IndependentReviewError(
            "independent_review fields must be exactly: "
            + ", ".join(sorted(required))
        )
    expected_schema_version = dispatch_contract["schema_version"]
    if review["schema_version"] != expected_schema_version:
        raise IndependentReviewError(
            "independent_review.schema_version must be "
            f"{expected_schema_version}"
        )
    recommendation = review["recommendation"]
    if recommendation not in REVIEW_RECOMMENDATIONS:
        raise IndependentReviewError("independent_review.recommendation is unsupported")
    lineage_fields = (
        (
            "review_scope",
            "reviewed_task_ids",
            "reviewed_attempt_ids",
            "task_or_milestone",
        )
        if expected_schema_version == MILESTONE_REVIEW_SCHEMA_VERSION
        else ("reviewed_task_id", "reviewed_attempt_id", "task_or_milestone")
    )
    for field in lineage_fields:
        if review[field] != dispatch_contract[field]:
            raise IndependentReviewError(f"independent_review.{field} differs from dispatch lineage")
    if review["reviewed_code_state"] != dispatch_contract["reviewed_code_state"]:
        raise IndependentReviewError(
            "independent_review.reviewed_code_state differs from controller code state"
        )
    verification_field = (
        "controller_verifications"
        if expected_schema_version == MILESTONE_REVIEW_SCHEMA_VERSION
        else "controller_verification"
    )
    if review[verification_field] != dispatch_contract[verification_field]:
        raise IndependentReviewError(
            f"independent_review.{verification_field} differs from controller evidence"
        )
    reviewer = review["reviewer"]
    if not isinstance(reviewer, dict) or set(reviewer) != {"agent_id", "role"}:
        raise IndependentReviewError(
            "independent_review.reviewer must contain exactly agent_id and role"
        )
    if reviewer != {"agent_id": reviewer_agent_id, "role": reviewer_role}:
        raise IndependentReviewError("independent_review.reviewer differs from dispatch identity")
    reviewed_agent_ids = implementation_agent_ids
    if reviewed_agent_ids is None:
        reviewed_agent_ids = [implementation_agent_id]
    if (
        not isinstance(reviewed_agent_ids, list)
        or not reviewed_agent_ids
        or not all(
            isinstance(agent_id, str) and agent_id for agent_id in reviewed_agent_ids
        )
    ):
        raise IndependentReviewError("reviewed implementation agent identity is unavailable")
    if reviewer_agent_id in reviewed_agent_ids:
        raise IndependentReviewError("implementation worker cannot review its own result")
    _require_string(review["rationale"], "independent_review.rationale", 2000)
    _require_string_list(
        review["evidence_references"],
        "independent_review.evidence_references",
        required=True,
        limit=64,
    )
    _require_string_list(
        review["unresolved_items"],
        "independent_review.unresolved_items",
        required=False,
        limit=64,
    )
    if recommendation == "accept" and review["unresolved_items"]:
        raise IndependentReviewError("accept recommendation cannot retain unresolved_items")
    if recommendation == "escalate_l3" and not review["unresolved_items"]:
        raise IndependentReviewError("escalate_l3 recommendation requires unresolved_items")
    return deepcopy(review)


def _reviewed_code_state_output_schema():
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "commit_sha": {"type": "string"},
            "artifact_id": {"type": ["string", "null"]},
            "git_object_format": {"type": ["string", "null"]},
        },
        "required": ["commit_sha", "artifact_id", "git_object_format"],
    }


def _controller_verification_output_schema(*, milestone):
    properties = {
        "status": {"type": "string"},
        "exit_code": {"type": ["integer", "null"]},
        "additions_status": {"type": "string"},
        "evidence_status": {"type": ["string", "null"]},
        "acceptance_decision_id": {"type": ["string", "null"]},
    }
    if milestone:
        properties.update(
            {
                "task_id": {"type": "string"},
                "attempt_id": {"type": "string"},
            }
        )
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": properties,
        "required": list(properties),
    }


def _compact_string_array_output_schema():
    return {
        "type": "array",
        "items": {"type": "string"},
    }


def _lineage_array_output_schema():
    return {
        "type": "array",
        "items": {"type": "string"},
    }


def publish_independent_review(
    binding,
    run_dir,
    review,
    *,
    review_task_id,
    review_attempt_id,
    reviewed_parent_decision_id,
    created_at,
):
    """Publish an immutable review report and, when available, its ledger decision."""
    run_dir = Path(run_dir).resolve()
    identity_payload = {
        "review_task_id": review_task_id,
        "review_attempt_id": review_attempt_id,
        "review": review,
    }
    identity = hashlib.sha256(canonical_json_bytes(identity_payload)).hexdigest()[:24]
    review_id = "REV-" + identity
    relative_path = Path("reviews") / f"{identity}.json"
    artifact_path = run_dir / relative_path
    artifact = {
        "schema_version": "independent_semantic_review_record.v1",
        "review_id": review_id,
        "review_task_id": review_task_id,
        "review_attempt_id": review_attempt_id,
        "created_at": created_at,
        "review": deepcopy(review),
    }
    _publish_idempotent_json(artifact_path, artifact)
    artifact_sha256 = hashlib.sha256(
        canonical_json_bytes(artifact) + b"\n"
    ).hexdigest()
    result = {
        "independent_review": deepcopy(review),
        "independent_review_id": review_id,
        "independent_review_artifact_path": str(artifact_path),
        "independent_review_artifact_sha256": artifact_sha256,
        "independent_review_authorization": review_authorization(
            review["recommendation"]
        ),
    }
    if binding is None:
        result["independent_review_persistence"] = "run_artifact"
        return result

    reviewed_task_ids = _reviewed_task_ids(review)
    reviewed_attempt_ids = _reviewed_attempt_ids(review)
    parent = reviewed_parent_decision_id or inherited_decision_id(
        binding, reviewed_task_ids[-1]
    )
    reviewed_subject = (
        review["task_or_milestone"]
        if review.get("review_scope") == MILESTONE_REVIEW_SCOPE
        else review["reviewed_attempt_id"]
    )
    decision_id = "DEC-review-" + identity
    record = {
        "schema_version": "decision_record.v1",
        "decision_id": decision_id,
        "revision": 1,
        "decision_kind": "execution",
        "subject": f"semantic_review:{identity}",
        "authority_level": "L2",
        "parent_decision_id": parent,
        "supersedes_decision_id": None,
        "statement": (
            f"Independent review of {reviewed_subject} recommends "
            f"{review['recommendation']}."
        ),
        "selected_option": review["recommendation"],
        "alternatives": [
            {
                "option": option,
                "rejected_reason": "The independent reviewer selected another recommendation.",
            }
            for option in REVIEW_RECOMMENDATIONS
            if option != review["recommendation"]
        ],
        "rationale": review["rationale"],
        "scope": [
            f"run:{run_dir.name}",
            *[f"task:{task_id}" for task_id in reviewed_task_ids],
            *[f"attempt:{attempt_id}" for attempt_id in reviewed_attempt_ids],
            f"review-task:{review_task_id}",
        ],
        "expected_outcome": review_authorization(review["recommendation"])["summary"],
        "acceptance_refs": list(review["evidence_references"]),
        "status": "completed",
        "created_at": created_at,
        "created_by": review["reviewer"]["agent_id"],
        "previous_revision_sha256": None,
    }
    ledger = DecisionLedger(binding["work_root"])
    ledger.append_decision(record)
    artifact_id = "ART-review-" + identity
    work_root = Path(binding["work_root"]).resolve()
    try:
        locator = "path:" + artifact_path.relative_to(work_root).as_posix()
    except ValueError as exc:
        raise IndependentReviewError("review artifact is outside decision work root") from exc
    ledger.append_artifact_link(
        {
            "schema_version": "decision_artifact_link.v1",
            "artifact_id": artifact_id,
            "decision_id": decision_id,
            "artifact_kind": "report",
            "locator": locator,
            "digest_algorithm": "sha256",
            "digest": artifact_sha256,
            "producer": review["reviewer"]["agent_id"],
            "created_at": created_at,
        }
    )
    result.update(
        {
            "independent_review_decision_id": decision_id,
            "independent_review_artifact_id": artifact_id,
            "independent_review_parent_decision_id": parent,
            "independent_review_persistence": "decision_ledger_and_run_artifact",
        }
    )
    return result


def review_authorization(recommendation):
    authorizations = {
        "accept": {
            "allowed_next_work": ["integration", "follow_up"],
            "operator_gate": ["source_merge", "push", "release_activation"],
            "summary": "Controller may continue integration or bounded follow-up; operator release gates remain.",
        },
        "repair": {
            "allowed_next_work": ["repair_worker"],
            "operator_gate": ["source_merge", "push", "release_activation"],
            "summary": "Controller may schedule only bounded repair work.",
        },
        "replan": {
            "allowed_next_work": ["planner", "follow_up_author"],
            "operator_gate": ["source_merge", "push", "release_activation"],
            "summary": "Controller may schedule only bounded replanning work.",
        },
        "escalate_l3": {
            "allowed_next_work": [],
            "operator_gate": ["semantic_architecture", "source_merge", "push", "release_activation"],
            "summary": "Controller must stop for operator L3 semantic architecture authority.",
        },
    }
    try:
        return deepcopy(authorizations[recommendation])
    except KeyError as exc:
        raise IndependentReviewError("unsupported review recommendation") from exc


def validate_review_dispatch_context(dispatch_contract):
    """Fail closed before a v2 provider launch if its package is stale."""
    if dispatch_contract is None:
        return None
    if not isinstance(dispatch_contract, dict):
        raise IndependentReviewError(
            "independent semantic-review contract is unavailable"
        )
    if dispatch_contract.get("schema_version") != MILESTONE_REVIEW_SCHEMA_VERSION:
        return None
    binding = _validate_review_context_binding_fields(
        dispatch_contract,
        reviewed_code_state=dispatch_contract.get("reviewed_code_state"),
    )
    try:
        return load_review_context_binding(
            binding["review_context_path"],
            final_integration_commit=binding[
                "review_context_final_integration_commit"
            ],
            context_sha256=binding["review_context_sha256"],
        )
    except ReviewContextError as exc:
        raise IndependentReviewError(str(exc)) from exc


def _validate_review_context_binding_fields(binding, *, reviewed_code_state):
    fields = (
        "review_context_schema_version",
        "review_context_path",
        "review_context_sha256",
        "review_context_final_integration_commit",
    )
    if not isinstance(binding, dict) or not all(
        binding.get(field) for field in fields
    ):
        raise IndependentReviewError(
            "independent_semantic_review.v2 requires a complete review context binding"
        )
    if binding["review_context_schema_version"] != REVIEW_CONTEXT_SCHEMA_VERSION:
        raise IndependentReviewError("review context schema version is unsupported")
    reviewed_commit = (
        reviewed_code_state.get("commit_sha")
        if isinstance(reviewed_code_state, dict)
        else None
    )
    if binding["review_context_final_integration_commit"] != reviewed_commit:
        raise IndependentReviewError(
            "review context code-state binding differs from reviewed code state"
        )
    return {field: binding[field] for field in fields}


def _reviewed_code_state(result):
    commit_sha = (
        result.get("integration_code_state_commit_sha")
        or result.get("verified_integration_head_sha")
        or result.get("code_state_commit_sha")
    )
    artifact_id = (
        result.get("integration_code_state_artifact_id")
        or result.get("code_state_artifact_id")
    )
    if not isinstance(commit_sha, str) or not commit_sha:
        raise IndependentReviewError("review dependency has no controller-bound code state")
    return {
        "commit_sha": commit_sha,
        "artifact_id": artifact_id,
        "git_object_format": result.get("git_object_format"),
    }


def _controller_verification(result):
    return {
        "status": result.get("integration_verification_status", "not_requested"),
        "exit_code": result.get("integration_verification_exit_code"),
        "additions_status": result.get(
            "integration_verification_additions_status", "not_requested"
        ),
        "evidence_status": result.get("evidence_status"),
        "acceptance_decision_id": result.get("acceptance_decision_id"),
    }


def _dependency_results(value):
    if isinstance(value, list):
        if not all(isinstance(item, dict) for item in value):
            raise IndependentReviewError(
                "review dependencies must be completed result objects"
            )
        return value
    if isinstance(value, dict):
        return [value]
    raise IndependentReviewError("review dependency result is unavailable")


def _single_dependency_result(value):
    results = _dependency_results(value)
    if len(results) != 1:
        raise IndependentReviewError(
            "task reviewer requires exactly one completed implementation dependency"
        )
    return results[0]


def _reviewed_task_ids(review):
    task_ids = review.get("reviewed_task_ids")
    if isinstance(task_ids, list) and task_ids:
        return list(task_ids)
    task_id = review.get("reviewed_task_id")
    if isinstance(task_id, str) and task_id:
        return [task_id]
    raise IndependentReviewError("independent review has no reviewed task lineage")


def _reviewed_attempt_ids(review):
    attempt_ids = review.get("reviewed_attempt_ids")
    if isinstance(attempt_ids, list) and attempt_ids:
        return list(attempt_ids)
    attempt_id = review.get("reviewed_attempt_id")
    if isinstance(attempt_id, str) and attempt_id:
        return [attempt_id]
    raise IndependentReviewError("independent review has no reviewed attempt lineage")


def _require_string(value, field, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise IndependentReviewError(f"{field} must be a non-empty string up to {limit} characters")


def _require_string_list(value, field, *, required, limit):
    if not isinstance(value, list) or len(value) > limit:
        raise IndependentReviewError(f"{field} must be a list with at most {limit} entries")
    if required and not value:
        raise IndependentReviewError(f"{field} must be non-empty")
    if not all(isinstance(item, str) and item.strip() and len(item) <= 500 for item in value):
        raise IndependentReviewError(f"{field} entries must be non-empty compact strings")
    if len(set(value)) != len(value):
        raise IndependentReviewError(f"{field} entries must be unique")


def _publish_idempotent_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n"
    if path.exists():
        if path.is_symlink() or not path.is_file() or path.read_text(encoding="utf-8") != encoded:
            raise IndependentReviewError("review artifact conflicts with existing state")
        return
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(encoded)
        handle.flush()
        os.fsync(handle.fileno())
