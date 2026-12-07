"""Strict final-output contract for artifact-producing execution workers."""

from __future__ import annotations


STRICT_WORKER_ROLES = frozenset(
    {
        "implementation_worker",
        "repair_worker",
        "repo_map_agent",
        "semantic_architecture_agent",
    }
)
WORKER_OUTPUT_SCHEMA_VERSION = "agentteam_worker_output.v1"


class WorkerOutputContractError(ValueError):
    """Raised when a dispatch cannot produce a bounded worker schema."""


def build_worker_output_schema(message):
    payload = message.get("payload") if isinstance(message, dict) else None
    if not isinstance(payload, dict):
        raise WorkerOutputContractError("worker message payload is unavailable")
    role = payload.get("agent_role")
    if role not in STRICT_WORKER_ROLES:
        return None
    required_deliverables = payload.get("required_deliverables") or []
    if not isinstance(required_deliverables, list) or not all(
        isinstance(item, str) and item for item in required_deliverables
    ):
        raise WorkerOutputContractError(
            "required_deliverables must be a string array"
        )
    evidence_policy = payload.get("evidence_policy")
    evidence_level = (
        evidence_policy.get("evidence_level")
        if isinstance(evidence_policy, dict)
        else None
    )
    evidence_level_schema = {"type": "string"}
    if isinstance(evidence_level, str) and evidence_level:
        evidence_level_schema["enum"] = [evidence_level]

    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "result_status": {
                "type": "string",
                "enum": ["completed", "blocked", "failed", "cancelled"],
            },
            "changed_files": {
                "type": "array",
                "items": {"type": "string"},
            },
            "output": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "schema_version": {
                        "type": "string",
                        "enum": [WORKER_OUTPUT_SCHEMA_VERSION],
                    },
                    "operator_summary": _operator_summary_schema(
                        required_deliverables
                    ),
                    "evidence_summary": _evidence_summary_schema(
                        evidence_level_schema
                    ),
                    "verification_additions": {
                        "type": "array",
                        "items": _verification_addition_schema(),
                    },
                    "verification_deferred": {"type": "boolean"},
                    "verification_deferred_reason": {
                        "type": ["string", "null"],
                        "enum": ["tool_budget_exhausted", None],
                    },
                    "manual_gate": {
                        "anyOf": [_manual_gate_schema(), {"type": "null"}]
                    },
                    "permission_request": {
                        "anyOf": [
                            _permission_request_schema(),
                            {"type": "null"},
                        ]
                    },
                },
                "required": [
                    "schema_version",
                    "operator_summary",
                    "evidence_summary",
                    "verification_additions",
                    "verification_deferred",
                    "verification_deferred_reason",
                    "manual_gate",
                    "permission_request",
                ],
            },
        },
        "required": ["result_status", "changed_files", "output"],
    }


def _operator_summary_schema(required_deliverables):
    deliverable_name = {"type": "string"}
    if required_deliverables:
        deliverable_name["enum"] = list(required_deliverables)
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "what_changed": _string_array_schema(),
            "measured_result": _string_array_schema(),
            "verification_summary": _string_array_schema(),
            "merge_recommendation": {"type": "string"},
            "next_steps": _string_array_schema(),
            "deliverables": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "deliverable": deliverable_name,
                        "summary": {"type": "string"},
                        "evidence": _string_array_schema(),
                    },
                    "required": ["deliverable", "summary", "evidence"],
                },
            },
        },
        "required": [
            "what_changed",
            "measured_result",
            "verification_summary",
            "merge_recommendation",
            "next_steps",
            "deliverables",
        ],
    }


def _evidence_summary_schema(evidence_level_schema):
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "evidence_level": evidence_level_schema,
            "evidence_status": {
                "type": "string",
                "enum": ["complete", "incomplete", "not_applicable"],
            },
            "trace_carrier": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "type": {"type": "string"},
                        "command": {"type": ["string", "null"]},
                        "path": {"type": ["string", "null"]},
                        "result": {"type": "string"},
                        "summary": {"type": ["string", "null"]},
                    },
                    "required": [
                        "type",
                        "command",
                        "path",
                        "result",
                        "summary",
                    ],
                },
            },
            "missing_evidence": _string_array_schema(),
        },
        "required": [
            "evidence_level",
            "evidence_status",
            "trace_carrier",
            "missing_evidence",
        ],
    }


def _verification_addition_schema():
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "label": {"type": "string"},
            "command": {
                "type": "array",
                "minItems": 1,
                "items": {"type": "string"},
            },
            "reason": {"type": "string"},
        },
        "required": ["label", "command", "reason"],
    }


def _manual_gate_schema():
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "question": {"type": "string"},
            "options": _string_array_schema(),
            "reason": {"type": "string"},
        },
        "required": ["question", "options", "reason"],
    }


def _permission_request_schema():
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "request_type": {"type": "string"},
            "requested_capability": {"type": "string"},
            "reason": {"type": "string"},
            "command": {
                "type": "array",
                "items": {"type": "string"},
            },
            "sandbox": {"type": "string"},
            "scope": {"type": "string"},
        },
        "required": [
            "request_type",
            "requested_capability",
            "reason",
            "command",
            "sandbox",
            "scope",
        ],
    }


def _string_array_schema():
    return {"type": "array", "items": {"type": "string"}}
