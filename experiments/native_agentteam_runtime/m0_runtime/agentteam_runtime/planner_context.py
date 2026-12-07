import hashlib
from datetime import UTC, datetime
from pathlib import Path

from .task_graph import TaskGraph
from .work_units import WORK_UNIT_FIELDS, WORK_UNIT_PROMPT


def build_planner_context(
    agent_pool,
    state,
    milestone_id,
    default_worker_role,
    allowed_read_scopes=None,
    allowed_write_scopes=None,
    context_artifact_paths=None,
    context_artifact_excerpt_chars=1200,
):
    allowed_read_scopes = list(allowed_read_scopes or ["."])
    allowed_write_scopes = list(allowed_write_scopes or ["generated/"])
    backlog_items = state.get("backlog", {}).get("items", [])
    graph = TaskGraph(
        state.get("backlog", {}),
        contract=state.get("task_graph_contract"),
        inflight_task_ids=[item["task_id"] for item in state.get("inflight_attempts", [])],
        decision_ids=state.get("task_graph_decision_ids"),
    )
    context = {
        "context_schema_version": "planner_context.v1",
        "milestone_id": milestone_id,
        "default_worker_role": default_worker_role,
        "allowed_read_scopes": allowed_read_scopes,
        "allowed_write_scopes": allowed_write_scopes,
        "available_agent_roles": _available_roles(agent_pool),
        "backlog_summary": _backlog_summary(backlog_items),
        "completed_task_ids": [
            item["task_id"] for item in backlog_items if item.get("backlog_status") == "done"
        ],
        "task_graph": graph.planner_view(),
        "inflight_task_ids": [
            attempt["task_id"]
            for attempt in state.get("inflight_attempts", [])
        ],
        "proposal_contract": {
            "schema_version": "task_proposal.v1",
            "required_fields": [
                "task_id",
                "objective",
                "read_scope",
                "write_scope",
                "required_role",
                "risk_target",
            ],
            "forbidden_task_kind": "decompose_backlog",
            "allowed_backlog_statuses": ["ready", "blocked"],
            "base_plan_sha256": graph.plan_sha256,
            "revision_policy": "additive_only",
            "work_unit_fields": list(WORK_UNIT_FIELDS),
            "work_unit_principles": list(WORK_UNIT_PROMPT),
            "rationale_required": graph.explicit_delivery or bool(state.get("task_graph_decision_required")),
            "revision_authority": "decision_ledger" if state.get("task_graph_decision_required") else "retained_run_contract_only",
            "requirement_bindings_required": bool(graph.requirements),
            "task_graph_schema_version": graph.version,
            "requirement_delivery_required": graph.explicit_delivery,
            "requirement_delivery_shape": {
                "requirement_id": "<authorized requirement ID>",
                "task_ids": ["<all jointly responsible task IDs>"],
                "rationale": "Why these tasks jointly deliver the complete requirement.",
            },
            "delivery_revision_policy": "add_entries_or_expand_existing_members_only",
            "optional_field_policy": "omit continuation_of unless it is a non-empty compatible predecessor ID",
            "artifact_policy": "artifact lists contain file paths, not natural-language deliverables",
            "risk_policy": {
                "L0": "at most one write scope; no repository-wide write scope",
                "L1": "at most three write scopes",
                "L2": "requires_review blocker; release via existing review process",
                "L3": "semantic_architecture_agent; cannot authorize implementation by task completion",
            },
        },
        "runtime_capabilities": [
            "two_phase_dispatch_collect",
            "retry_timeout_recovery",
            "worker_health_restart",
            "planner_proposal_decomposition",
            "goal_linked_task_graph",
        ],
    }
    if context_artifact_paths:
        context["artifact_context"] = build_artifact_context(
            context_artifact_paths,
            excerpt_chars=context_artifact_excerpt_chars,
        )
    return context


def build_artifact_context(artifact_paths, excerpt_chars=1200):
    if not isinstance(excerpt_chars, int) or excerpt_chars < 1:
        raise ValueError("context artifact excerpt chars must be an integer >= 1")
    sources = []
    warnings = []
    for raw_path in artifact_paths:
        path = Path(raw_path)
        if not path.exists():
            warnings.append({"path": str(path), "warning": "missing"})
            continue
        if not path.is_file():
            warnings.append({"path": str(path), "warning": "not_file"})
            continue
        try:
            data = path.read_bytes()
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            warnings.append({"path": str(path), "warning": "decode_error"})
            continue
        sources.append(_artifact_source_summary(path, data, text, excerpt_chars))
    return {
        "schema_version": "artifact_context.v1",
        "excerpt_budget_chars": excerpt_chars,
        "sources": sources,
        "warnings": warnings,
    }


def _artifact_source_summary(path, data, text, excerpt_chars):
    normalized_text = _normalize_excerpt_text(text)
    excerpt = normalized_text[:excerpt_chars]
    stat = path.stat()
    return {
        "path": str(path),
        "sha256": hashlib.sha256(data).hexdigest(),
        "size_bytes": len(data),
        "modified_at": _utc_timestamp(stat.st_mtime),
        "heading_count": len(_markdown_headings(text)),
        "headings": _markdown_headings(text)[:12],
        "excerpt": excerpt,
        "excerpt_chars": len(excerpt),
        "omitted_chars": max(len(normalized_text) - len(excerpt), 0),
    }


def _normalize_excerpt_text(text):
    lines = [line.rstrip() for line in text.replace("\r\n", "\n").split("\n")]
    return "\n".join(line for line in lines if line.strip())


def _markdown_headings(text):
    headings = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("#"):
            continue
        marker, _, title = stripped.partition(" ")
        if marker and set(marker) == {"#"} and title.strip():
            headings.append(title.strip())
    return headings


def _utc_timestamp(epoch_seconds):
    return (
        datetime.fromtimestamp(epoch_seconds, UTC)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def _available_roles(agent_pool):
    roles = {
        agent.get("role")
        for agent in agent_pool.get("agents", [])
        if agent.get("role")
    }
    return sorted(roles)


def _backlog_summary(backlog_items):
    summary = {
        "total": len(backlog_items),
        "ready": 0,
        "blocked": 0,
        "done": 0,
        "other": 0,
    }
    for item in backlog_items:
        status = item.get("backlog_status")
        if status in {"ready", "blocked", "done"}:
            summary[status] += 1
        else:
            summary["other"] += 1
    return summary
