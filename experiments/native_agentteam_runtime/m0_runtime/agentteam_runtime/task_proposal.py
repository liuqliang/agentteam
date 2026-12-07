from copy import deepcopy

from .independent_review import (
    CANONICAL_REVIEWER_ROLE,
    MILESTONE_REVIEW_SCOPE,
    REVIEWER_ROLE_ALIASES,
    REVIEW_WORK_TYPES,
)
from .work_units import work_unit_fields
from .task_graph import TASK_GRAPH_V2, apply_requirement_delivery


_VALID_BACKLOG_STATUSES = {"ready", "blocked"}
_VALID_RISK_TARGETS = {"L0", "L1", "L2", "L3"}
_VALID_EVIDENCE_STATUSES = {"complete", "incomplete", "escalated", "blocked"}
SEMANTIC_ARCHITECTURE_ROLE = "semantic_architecture_agent"


def normalize_task_proposal(
    proposal,
    existing_task_ids=None,
    allowed_roles=None,
    allowed_write_scopes=None,
):
    existing_task_ids = set(existing_task_ids or set())
    allowed_roles = set(allowed_roles) if allowed_roles is not None else None
    allowed_write_scopes = (
        [_scope_prefix(scope) for scope in allowed_write_scopes]
        if allowed_write_scopes is not None
        else None
    )
    if not isinstance(proposal, dict):
        raise ValueError("task proposal must be an object")
    if {"removed_task_ids", "updated_tasks", "goal", "semantic_authority"}.intersection(proposal):
        raise ValueError("task proposal may only add work within the authorized goal")
    milestone_id = _required_string(proposal, "milestone_id")
    raw_tasks = proposal.get("tasks")
    version = proposal.get("task_graph_schema_version", "task_graph.v1")
    if not isinstance(version, str) or version not in {"task_graph.v1", TASK_GRAPH_V2}:
        raise ValueError("unsupported proposal task_graph_schema_version")
    delivery = None
    if version == TASK_GRAPH_V2:
        delivery = apply_requirement_delivery(
            {"task_graph_schema_version": version, "requirement_delivery": []},
            proposal.get("requirement_delivery"),
        )["requirement_delivery"]
    elif "requirement_delivery" in proposal:
        raise ValueError("requirement_delivery requires task_graph.v2")
    if not isinstance(raw_tasks, list) or (not raw_tasks and not delivery):
        raise ValueError("tasks must be a non-empty list")

    generated_task_ids = []
    for raw_task in raw_tasks:
        task_id = _required_string(raw_task, "task_id")
        if task_id in existing_task_ids or task_id in generated_task_ids:
            raise ValueError(f"duplicate task_id: {task_id}")
        generated_task_ids.append(task_id)

    allowed_dependency_ids = existing_task_ids | set(generated_task_ids)
    tasks = [
        _normalize_task(
            raw_task,
            default_milestone_id=milestone_id,
            allowed_dependency_ids=allowed_dependency_ids,
            allowed_roles=allowed_roles,
            allowed_write_scopes=allowed_write_scopes,
            explicit_execution_contract=version == TASK_GRAPH_V2,
        )
        for raw_task in raw_tasks
    ]
    _validate_generated_dependency_cycles(tasks)
    normalized = {
        "proposal_status": "accepted",
        "milestone_id": milestone_id,
        "generated_task_ids": generated_task_ids,
        "tasks": tasks,
    }
    if delivery is not None:
        normalized.update(task_graph_schema_version=version, requirement_delivery=delivery)
    if "base_plan_sha256" in proposal:
        digest = proposal["base_plan_sha256"]
        if not isinstance(digest, str) or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError("base_plan_sha256 must be a SHA-256 digest")
        normalized["base_plan_sha256"] = digest
    if "rationale" in proposal:
        rationale = _required_string(proposal, "rationale")
        if len(rationale) > 2000:
            raise ValueError("task proposal rationale exceeds 2000 characters")
        normalized["rationale"] = rationale
    return normalized


def _normalize_task(
    raw_task,
    default_milestone_id,
    allowed_dependency_ids,
    allowed_roles,
    allowed_write_scopes,
    explicit_execution_contract=False,
):
    if not isinstance(raw_task, dict):
        raise ValueError("task must be an object")
    if raw_task.get("task_kind") == "decompose_backlog":
        raise ValueError("generated task may not be a decomposition task")

    task_id = _required_string(raw_task, "task_id")
    objective = _required_string(raw_task, "objective")
    risk_target = _required_string(raw_task, "risk_target")
    _validate_risk_target(risk_target)
    required_role = _required_string(raw_task, "required_role")
    if risk_target == "L3":
        required_role = SEMANTIC_ARCHITECTURE_ROLE
    if allowed_roles is not None and required_role not in allowed_roles:
        raise ValueError(f"unknown required_role: {required_role}")
    milestone_id = _optional_string(raw_task, "milestone_id", default_milestone_id)
    backlog_status = _optional_string(raw_task, "backlog_status", "ready")
    if backlog_status not in _VALID_BACKLOG_STATUSES:
        raise ValueError(f"unsupported backlog_status: {backlog_status}")

    depends_on = _string_list(raw_task, "depends_on")
    if task_id in depends_on:
        raise ValueError(f"self dependency: {task_id}")
    unknown_dependencies = [
        dependency_id
        for dependency_id in depends_on
        if dependency_id not in allowed_dependency_ids
    ]
    if unknown_dependencies:
        raise ValueError(f"unknown dependency: {unknown_dependencies[0]}")

    write_scope = _string_list(raw_task, "write_scope")
    _validate_write_scope(write_scope, allowed_write_scopes)
    _validate_risk_scope_size(risk_target, write_scope)
    blockers = _string_list(raw_task, "blockers")
    backlog_status, blockers, risk_fields = _apply_risk_policy(
        risk_target,
        backlog_status,
        blockers,
    )

    task = {
        "task_id": task_id,
        "milestone_id": milestone_id,
        "objective": objective,
        "goal_alignment": _optional_string(
            raw_task,
            "goal_alignment",
            f"This generated task advances the current milestone objective: {objective}",
        ),
        "required_deliverables": _non_empty_string_list(
            raw_task,
            "required_deliverables",
            [
                "goal_alignment_summary",
                "implemented_changes_or_no_safe_change_rationale",
                "verification_summary",
                "next_steps",
            ],
        ),
        "backlog_status": backlog_status,
        "risk_target": risk_target,
        "depends_on": depends_on,
        "read_scope": _string_list(raw_task, "read_scope"),
        "write_scope": write_scope,
        "required_role": required_role,
        "blockers": blockers,
    }
    for artifact_field in ("input_artifacts", "expected_output_artifacts"):
        artifacts = _string_list(raw_task, artifact_field)
        if artifacts:
            task[artifact_field] = artifacts
    for field in ("requirement_ids", "acceptance_criteria"):
        if field in raw_task:
            task[field] = _non_empty_string_list(raw_task, field, [])
    if "acceptance_bindings" in raw_task:
        bindings = raw_task["acceptance_bindings"]
        if not isinstance(bindings, list) or not bindings:
            raise ValueError("acceptance_bindings must be a non-empty list")
        for binding in bindings:
            if not isinstance(binding, dict) or binding.get("criterion") not in task.get("acceptance_criteria", []):
                raise ValueError("acceptance binding must reference a task criterion")
            refs = _non_empty_string_list(binding, "requirement_ids", [])
            if not set(refs).issubset(task.get("requirement_ids", [])):
                raise ValueError("acceptance binding must reference the task requirements")
        task["acceptance_bindings"] = deepcopy(bindings)
    task.update(work_unit_fields(raw_task))
    task.update(risk_fields)
    if explicit_execution_contract:
        _preserve_execution_contract(raw_task, task)
    return task


def _preserve_execution_contract(raw_task, task):
    # Review lineage is controller output, not an honored task-selection input.
    unsupported = {
        "reviewed_task_id", "reviewed_task_ids", "reviewed_attempt_id",
        "reviewed_attempt_ids", "reviewed_milestone_id", "reviewed_code_state",
        "task_or_milestone",
    }.intersection(raw_task)
    if unsupported:
        raise ValueError(
            "v2 proposal cannot set controller-owned review lineage: "
            + ", ".join(sorted(unsupported))
            + "; use depends_on, milestone_id and review_scope"
        )
    command_field = "task_delta_verification_command"
    if command_field in raw_task:
        command = raw_task[command_field]
        if not isinstance(command, list) or not command or not all(
            isinstance(part, str) and part.strip() and "\x00" not in part
            for part in command
        ):
            raise ValueError(f"{command_field} must be a non-empty string array without NUL bytes")
        # Adoption must also apply taskpack's project/controller command policy.
        task[command_field] = list(command)
    timeout_field = "task_delta_verification_timeout_seconds"
    if timeout_field in raw_task:
        raise ValueError(
            f"v2 proposal does not support {timeout_field}; "
            "use run-level integration_verification_timeout_seconds"
        )
    if "work_type" in raw_task:
        work_type = raw_task["work_type"]
        if not isinstance(work_type, str) or not work_type.strip():
            raise ValueError("work_type must be a non-empty string")
        task["work_type"] = work_type
    if "review_scope" in raw_task:
        scope = raw_task["review_scope"]
        if scope not in ("task", MILESTONE_REVIEW_SCOPE):
            raise ValueError("v2 review_scope must be task or milestone")
        task["review_scope"] = scope
    if (
        task["required_role"] in REVIEWER_ROLE_ALIASES
        or task.get("work_type") in REVIEW_WORK_TYPES
        or "review_scope" in raw_task
    ):
        if task["required_role"] != CANONICAL_REVIEWER_ROLE:
            raise ValueError("v2 independent review requires canonical required_role reviewer")
        if task.get("work_type") not in REVIEW_WORK_TYPES:
            raise ValueError("v2 reviewer work_type must be semantic_review or code_review")
        if "review_scope" not in task:
            raise ValueError("v2 reviewer requires explicit review_scope: task or milestone")
        if not task["depends_on"]:
            raise ValueError("v2 reviewer requires depends_on review targets")
        if task["review_scope"] == "task" and len(task["depends_on"]) != 1:
            raise ValueError("v2 task review requires exactly one dependency; use milestone for joint review")


def normalize_evidence_summary(summary, default_level="L1"):
    summary = summary if isinstance(summary, dict) else {}
    evidence_level = summary.get("evidence_level", default_level)
    _validate_risk_target(evidence_level)
    missing_evidence = _string_list(summary, "missing_evidence")
    evidence_status = summary.get(
        "evidence_status",
        "incomplete" if missing_evidence else "complete",
    )
    if evidence_status not in _VALID_EVIDENCE_STATUSES:
        raise ValueError(f"unsupported evidence_status: {evidence_status}")
    trace_carrier = summary.get("trace_carrier", [])
    if not isinstance(trace_carrier, list) or not all(isinstance(item, dict) for item in trace_carrier):
        raise ValueError("trace_carrier must be a list of objects")
    return {
        "evidence_level": evidence_level,
        "evidence_status": evidence_status,
        "trace_carrier": [dict(item) for item in trace_carrier],
        "missing_evidence": missing_evidence,
    }


def _required_string(source, key):
    if not isinstance(source, dict):
        raise ValueError(f"{key} must be a string")
    value = source.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"{key} must be a non-empty string")
    return value


def _optional_string(source, key, default):
    value = source.get(key, default)
    if not isinstance(value, str) or not value:
        raise ValueError(f"{key} must be a non-empty string")
    return value


def _string_list(source, key):
    value = source.get(key, [])
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError(f"{key} must be a list of strings")
    return list(value)


def _non_empty_string_list(source, key, default):
    value = source.get(key, default)
    if not isinstance(value, list) or not value or not all(isinstance(item, str) and item for item in value):
        raise ValueError(f"{key} must be a non-empty list of strings")
    return list(value)


def _validate_write_scope(write_scope, allowed_write_scopes):
    if allowed_write_scopes is None:
        return
    for scope in write_scope:
        scope_prefix = _scope_prefix(scope)
        if not any(scope_prefix.startswith(allowed) for allowed in allowed_write_scopes):
            raise ValueError(f"write_scope outside allowed scope: {scope}")


def _validate_risk_target(risk_target):
    if risk_target not in _VALID_RISK_TARGETS:
        raise ValueError(f"unsupported risk_target: {risk_target}")


def _validate_risk_scope_size(risk_target, write_scope):
    if risk_target == "L0":
        if len(write_scope) > 1:
            raise ValueError("L0 task may not declare multiple write scopes")
        if "." in write_scope:
            raise ValueError("L0 task may not use repository-wide write_scope")
    if risk_target == "L1" and len(write_scope) > 3:
        raise ValueError("L1 task may not declare more than three write scopes")


def _apply_risk_policy(risk_target, backlog_status, blockers):
    if risk_target == "L2":
        normalized_blockers = list(blockers)
        if "requires_review" not in normalized_blockers:
            normalized_blockers.append("requires_review")
        return "blocked", normalized_blockers, {}
    if risk_target == "L3":
        return backlog_status, blockers, {
            "semantic_escalation_status": "required",
            "recommended_role": SEMANTIC_ARCHITECTURE_ROLE,
        }
    return backlog_status, blockers, {}


def _validate_generated_dependency_cycles(tasks):
    generated_ids = {task["task_id"] for task in tasks}
    graph = {
        task["task_id"]: [
            dependency_id
            for dependency_id in task["depends_on"]
            if dependency_id in generated_ids
        ]
        for task in tasks
    }
    visiting = set()
    visited = set()

    def visit(task_id):
        if task_id in visiting:
            raise ValueError(f"dependency cycle involving task_id: {task_id}")
        if task_id in visited:
            return
        visiting.add(task_id)
        for dependency_id in graph[task_id]:
            visit(dependency_id)
        visiting.remove(task_id)
        visited.add(task_id)

    for task_id in sorted(graph):
        visit(task_id)


def _scope_prefix(scope):
    if scope == ".":
        return "."
    return scope.rstrip("/") + "/"
