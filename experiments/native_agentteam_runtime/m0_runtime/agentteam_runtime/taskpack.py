import copy
import hashlib
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path

from .work_units import WORK_UNIT_FIELDS, validate_work_units
from .task_graph import TaskGraph, TaskGraphError, task_graph_contract

from .decision_runtime import (
    DecisionRuntimeError,
    validate_taskpack_decision_contract,
)
from .independent_review import (
    CANONICAL_REVIEWER_ROLE,
    REVIEWER_ROLE_ALIASES,
    REVIEW_WORK_TYPES,
)
from .model_routing import (
    default_model_routing_policy,
    validate_model_routing_policy,
)
from .release_manager import AgentTeamReleaseError, _rename_noreplace


TASKPACK_SCHEMA_VERSION = "taskpack.v1"
TASKPACK_SEMANTIC_CONTRACT_VERSION = "task_semantics.v1"
TASKPACK_VERIFICATION_PROFILE_SCHEMA_VERSION = "agentteam_verification_profile.v1"
TASKPACK_VERIFICATION_SCHEMA_VERSION = "taskpack_verification.v1"
TASKPACK_PHASED_VERIFICATION_SCHEMA_VERSION = "taskpack_verification.v2"
TASKPACK_SEMANTIC_AUTHORITY_SCHEMA_VERSION = "taskpack_semantic_authority.v1"
TASKPACK_TASK_GRAPH_SCHEMA_VERSION = "task_graph.v2"
TASKPACK_TASK_GRAPH_TASK_FIELDS = (
    "requirement_ids", "acceptance_criteria", "acceptance_bindings", *WORK_UNIT_FIELDS,
)
DEFAULT_WORKER_ROLE = "implementation_worker"
REPO_MAP_ROLE = "repo_map_agent"
REPO_MAP_HANDOFF_PATH = ".agentteam/generated/repo_map_handoff.json"
TASK_RISK_TARGETS = {"L0", "L1", "L2", "L3"}
DIRECT_IMPLEMENTATION_RISK_TARGETS = {"L0", "L1"}
REPO_MAP_REQUIRED_RISK_TARGETS = {"L2"}
SEMANTIC_GATE_RISK_TARGETS = {"L3"}
INDEPENDENT_REVIEW_MODES = {"task", "milestone"}
DEFAULT_INDEPENDENT_REVIEW_MODE = "milestone"
DEFAULT_DAEMON_MAX_STEPS = 45000
DEFAULT_CODEX_RUNTIME_TIMEOUT_SECONDS = 3600
DEFAULT_LEASE_TIMEOUT_GRACE_SECONDS = 60
DEFAULT_VERIFICATION_COMMAND = ["python3", "-m", "unittest", "discover"]
TASKPACK_TRANSLATABLE_RUNTIME_BACKENDS = {"fake", "codex"}
TASKPACK_ID_PATTERN = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,78}[a-z0-9])?$")
TASKPACK_GOAL_KINDS = {"implementation", "optimization", "audit"}
TASKPACK_BLUEPRINT_SCHEMA_VERSION = "agentteam_taskpack_blueprint.v1"
TASKPACK_BLUEPRINT_SCHEMA_PATH = (
    Path(__file__).resolve().parents[2] / "schemas" / "taskpack_blueprint.schema.json"
)
TASKPACK_BLUEPRINT_ARTIFACT_NAMES = (
    "taskpack.yaml",
    "agent_pool.json",
    "backlog.json",
    "verification.json",
    "README.md",
)
TASKPACK_AUTHORING_MODES = {
    "blueprint_materialized",
    "deterministic_skeleton",
    "direct_draft",
    "legacy_direct",
    "semantic_materialized",
}
BENCHMARK_EXPERIMENT_EXECUTION_MODE = "benchmark_experiment"
BENCHMARK_REPOSITORY_WRITE_SCOPE = "@benchmark-repository"
TASKPACK_BLUEPRINT_CONTROL_AGENT_IDS = {"agent-scheduler", "agent-integrator"}
TASKPACK_BLUEPRINT_CONTROL_ROLES = {"scheduler", "integrator"}
OPTIMIZATION_CODE_WORK_TYPES = {"code_implementation", "code_investigation"}
OPTIMIZATION_INTENT_MARKERS = [
    "optimize",
    "optimization",
    "performance",
    "accuracy",
    "latency",
    "throughput",
    "benchmark",
    "metric",
    "profile",
    "hotspot",
    "baseline",
    "speed",
    "优化",
    "性能",
    "准确率",
    "精度",
    "加速",
    "比赛",
    "指标",
    "延迟",
    "耗时",
]
OPTIMIZATION_DECOMPOSITION_MARKERS = [
    "baseline",
    "current behavior",
    "profile",
    "profiling",
    "candidate",
    "matrix",
    "benchmark",
    "metric",
    "measure",
    "measurement",
    "measured",
    "hotspot",
    "基线",
    "当前行为",
    "画像",
    "候选",
    "矩阵",
    "指标",
    "测量",
    "复测",
    "热点",
]
LONG_RUNNING_FOLLOWUP_MARKERS = [
    "follow-up goal:",
    "previous taskpack context:",
    "continue pursuing the long-running goal",
    "previous report",
    "source_report_path",
    "long-goal memory:",
    "goal_memory_path",
    "completed_rounds:",
]
FOLLOWUP_PREVIOUS_EVIDENCE_MARKERS = [
    "previous report",
    "source report",
    "source_report_path",
    "previous findings",
    "previous evidence",
    "verification results",
    "blockers",
    "goal memory",
    "long-goal memory",
    "completed_rounds",
    "latest_run_ids",
    "evidence",
    "report",
]
FOLLOWUP_CONCRETE_PREVIOUS_EVIDENCE_MARKERS = [
    "source_report_path",
    "source report path",
    "verification result",
    "verification results",
    "failed verification",
    "blocker",
    "blockers",
    "goal_memory_path",
    "goal memory path",
    "goal_memory",
    "completed_rounds",
    "latest_run_ids",
    "queue-selected next_goal",
    "queue selected next_goal",
    "selected next_goal",
    "next_goal",
]
FOLLOWUP_MEASURABLE_NEXT_STEP_MARKERS = [
    "next-step",
    "next step",
    "measurable",
    "implement",
    "verify",
    "validate",
    "test",
    "measure",
    "metric",
    "complete",
    "fix",
    "change",
    "下一步",
    "实现",
    "验证",
    "测量",
    "指标",
    "修复",
]
DOCUMENTATION_INTENT_MARKERS = [
    "documentation",
    "document",
    "docs",
    "readme",
    "文档",
    "说明",
]
ROADMAP_FOLLOWUP_REQUIRED_DELIVERABLES = [
    "repository_understanding_summary",
    "previous_evidence_summary",
    "roadmap_followup_route_template",
    "evidence_paths",
    "non_goals",
    "success_metrics_or_no_metric_delta",
    "candidate_changes_or_no_safe_change_rationale",
    "implemented_changes_or_no_safe_change_rationale",
    "verification_summary",
    "review_gate",
    "recommended_next_implementation_tasks",
]
BROAD_FRAMEWORK_ACTION_MARKERS = [
    "enhance",
    "enhancement",
    "improve",
    "improvement",
    "strengthen",
    "harden",
    "hardening",
    "extend",
    "long-run",
    "long running",
    "long-running",
    "long-term",
    "reliability",
    "增强",
    "完善",
    "改进",
    "强化",
    "提升",
    "长期",
    "可靠性",
]
BROAD_FRAMEWORK_SCOPE_MARKERS = [
    "agentteam",
    "framework",
    "runtime",
    "scheduler",
    "worker",
    "taskpack",
    "task pack",
    "pursue",
    "queue",
    "heartbeat",
    "orchestration",
    "capability",
    "infrastructure",
    "框架",
    "运行时",
    "调度",
    "worker",
    "任务包",
    "队列",
    "心跳",
    "能力",
]
BROAD_FRAMEWORK_REQUIRED_DELIVERABLES = [
    "repository_understanding_summary",
    "evidence_paths",
    "candidate_changes_or_no_safe_change_rationale",
    "non_goals",
    "implemented_changes_or_no_safe_change_rationale",
    "verification_summary",
    "review_gate",
    "recommended_next_implementation_tasks",
]
AGENTTEAM_TARGET_REVIEW_GATE_DELIVERABLE = "agentteam_target_review_gate"


class TaskpackValidationError(ValueError):
    pass


def draft_taskpack_files(
    project_root,
    goal,
    draft_root,
    taskpack_id=None,
    read_scope=None,
    write_scope=None,
    verification_command=None,
    verification_profile=None,
    allow_merge=False,
    codex_timeout_seconds=1800,
    codex_model=None,
    role_routing=True,
    risk_target=None,
):
    project_root = Path(project_root).resolve()
    draft_root = Path(draft_root).resolve()
    taskpack_id = _resolve_draft_taskpack_id(taskpack_id, goal, draft_root)
    taskpack_dir = (draft_root / taskpack_id).resolve()
    _require_contained_path(taskpack_dir, draft_root, "taskpack_dir")

    read_scope = _string_list(read_scope, ["."], "read_scope")
    write_scope = _string_list(write_scope, [".agentteam/generated/"], "write_scope")
    verification_profile = _normalize_taskpack_verification_profile(
        verification_profile,
        project_root=project_root,
    )
    default_verification_command = verification_profile["correctness"]["command"]
    verification_command = _string_list(verification_command, default_verification_command, "verification_command")
    verification_command = _canonical_taskpack_verification_command(
        verification_command,
        project_root,
    )
    codex_model = _optional_non_empty_string(codex_model, "codex_model")
    goal_kind = classify_goal_kind(goal)
    implementation_risk_target = _default_implementation_risk_target(
        goal_kind,
        role_routing=role_routing,
        risk_target=risk_target,
    )

    taskpack_dir.mkdir(parents=True, exist_ok=False)

    task_id = f"TASK-{taskpack_id.upper().replace('-', '_')}-001"
    repo_map_task_id = f"TASK-{taskpack_id.upper().replace('-', '_')}-REPO-MAP"
    runtime_codex = {
        "sandbox": "workspace-write",
        "timeout_seconds": codex_timeout_seconds,
    }
    if codex_model:
        runtime_codex["model"] = codex_model
    worker_runtime_profile = {
        "adapter": "codex",
        "sandbox": "workspace-write",
        "timeout_seconds": codex_timeout_seconds,
    }
    if codex_model:
        worker_runtime_profile["model"] = codex_model

    taskpack = {
        "taskpack_schema_version": TASKPACK_SCHEMA_VERSION,
        "taskpack_id": taskpack_id,
        "status": "draft",
        "authoring_mode": "direct_draft",
        "semantic_contract_version": TASKPACK_SEMANTIC_CONTRACT_VERSION,
        "project_root": str(project_root),
        "goal": goal,
        "original_goal": goal,
        "goal_kind": goal_kind,
        "semantic_authority": _default_semantic_authority(goal),
        "runtime": {
            "default_backend": "codex",
            "codex": runtime_codex,
        },
        "policy": {
            "allow_merge": bool(allow_merge),
            "merge_requires_verified_integration": True,
            "independent_review_mode": DEFAULT_INDEPENDENT_REVIEW_MODE,
        },
        "files": {
            "agent_pool": "agent_pool.json",
            "backlog": "backlog.json",
            "verification": "verification.json",
        },
    }
    agent_pool = {
        "scheduler_agent_id": "agent-scheduler",
        "role_runtime_profiles": _default_role_runtime_profiles(
            worker_runtime_profile,
            goal_kind=goal_kind,
            role_routing=role_routing,
            implementation_risk_target=implementation_risk_target,
        ),
        "agents": _default_agent_pool_agents(
            goal_kind=goal_kind,
            role_routing=role_routing,
            implementation_risk_target=implementation_risk_target,
        ),
    }
    backlog = {
        "backlog_id": f"BL-{taskpack_id}",
        "task_graph_schema_version": TASKPACK_TASK_GRAPH_SCHEMA_VERSION,
        "requirement_delivery": [],
        "items": _default_backlog_items(
            goal=goal,
            goal_kind=goal_kind,
            task_id=task_id,
            repo_map_task_id=repo_map_task_id,
            read_scope=read_scope,
            write_scope=write_scope,
            role_routing=role_routing,
            implementation_risk_target=implementation_risk_target,
        ),
    }
    verification = {
        "verification_schema_version": TASKPACK_VERIFICATION_SCHEMA_VERSION,
        "command": verification_command,
        "verification_profile": verification_profile,
        "success_criteria": [
            "verification command exits with code 0",
            "runtime validation accepts changed files inside declared write_scope",
        ],
    }
    performance_profile = verification_profile.get("performance")
    if isinstance(performance_profile, dict) and (
        performance_profile.get("command") or performance_profile.get("metrics")
    ):
        verification["performance"] = performance_profile

    _write_json(taskpack_dir / "taskpack.yaml", taskpack)
    _write_json(taskpack_dir / "agent_pool.json", agent_pool)
    _write_json(taskpack_dir / "backlog.json", backlog)
    _write_json(taskpack_dir / "verification.json", verification)
    (taskpack_dir / "README.md").write_text(_render_readme(taskpack, backlog, verification), encoding="utf-8")
    return {"taskpack_dir": str(taskpack_dir), "taskpack_id": taskpack_id}


def reuse_repo_map_handoff_in_taskpack(taskpack_dir, handoff_path=REPO_MAP_HANDOFF_PATH):
    taskpack_dir = Path(taskpack_dir).resolve()
    handoff_path = _normalize_repo_relative_artifact_path(
        handoff_path,
        "repo_map_handoff_path",
    )
    loaded = load_taskpack(taskpack_dir)
    taskpack = loaded["taskpack"]
    agent_pool = loaded["agent_pool"]
    backlog = loaded["backlog"]
    verification = loaded["verification"]
    items = backlog.get("items")
    if not isinstance(items, list):
        raise TaskpackValidationError("backlog.items must be a list")

    repo_map_task_ids = {
        item.get("task_id")
        for item in items
        if isinstance(item, dict) and _is_repo_map_backlog_item(item)
    }
    repo_map_task_ids.discard(None)
    _require_preserved_delivery_tasks(backlog, repo_map_task_ids)
    retained_items = [
        item
        for item in items
        if not (isinstance(item, dict) and item.get("task_id") in repo_map_task_ids)
    ]
    implementation_count = 0
    for item in retained_items:
        if not isinstance(item, dict):
            continue
        if isinstance(item.get("depends_on"), list):
            item["depends_on"] = [
                dependency
                for dependency in item["depends_on"]
                if dependency not in repo_map_task_ids
            ]
        if item.get("required_role") == DEFAULT_WORKER_ROLE:
            implementation_count += 1
            _append_unique_string(item, "input_artifacts", handoff_path)
            _append_unique_string(item, "required_deliverables", "repo_map_handoff")

    if not implementation_count:
        raise TaskpackValidationError("repo_map_handoff reuse requires an implementation_worker task")

    backlog["items"] = retained_items
    used_roles = {
        item.get("required_role")
        for item in retained_items
        if isinstance(item, dict) and _is_non_empty_string(item.get("required_role"))
    }
    if REPO_MAP_ROLE not in used_roles:
        agents = agent_pool.get("agents")
        if isinstance(agents, list):
            agent_pool["agents"] = [
                agent
                for agent in agents
                if not (isinstance(agent, dict) and agent.get("role") == REPO_MAP_ROLE)
            ]
        role_runtime_profiles = agent_pool.get("role_runtime_profiles")
        if isinstance(role_runtime_profiles, dict):
            role_runtime_profiles.pop(REPO_MAP_ROLE, None)

    _write_json(taskpack_dir / "agent_pool.json", agent_pool)
    _write_json(taskpack_dir / "backlog.json", backlog)
    (taskpack_dir / "README.md").write_text(_render_readme(taskpack, backlog, verification), encoding="utf-8")
    return {
        "status": "applied" if repo_map_task_ids else "already_applied",
        "handoff_path": handoff_path,
        "removed_task_count": len(repo_map_task_ids),
    }


def normalize_taskpack_for_direct_risk(
    taskpack_dir,
    *,
    implementation_risk_target,
):
    """Enforce protocol-owned L0/L1 routing on an authored taskpack."""

    if implementation_risk_target not in DIRECT_IMPLEMENTATION_RISK_TARGETS:
        raise TaskpackValidationError(
            "direct routing requires an L0 or L1 implementation risk target"
        )
    taskpack_dir = Path(taskpack_dir).resolve()
    loaded = load_taskpack(taskpack_dir)
    taskpack = loaded["taskpack"]
    agent_pool = loaded["agent_pool"]
    backlog = loaded["backlog"]
    verification = loaded["verification"]
    items = backlog.get("items", [])
    implementation_items = [
        item
        for item in items
        if isinstance(item, dict)
        and item.get("required_role") == DEFAULT_WORKER_ROLE
        and not _is_repo_map_backlog_item(item)
    ]
    if not implementation_items:
        raise TaskpackValidationError(
            "direct routing requires an implementation_worker task"
        )

    repo_map_items = [
        item
        for item in items
        if isinstance(item, dict) and _is_repo_map_backlog_item(item)
    ]
    review_items = [
        item
        for item in items
        if isinstance(item, dict) and _is_review_backlog_item(item)
    ]
    removed_task_ids = {
        item.get("task_id")
        for item in [*repo_map_items, *review_items]
        if _is_non_empty_string(item.get("task_id"))
    }
    _require_preserved_delivery_tasks(backlog, removed_task_ids)
    handoff_paths = {REPO_MAP_HANDOFF_PATH}
    for item in repo_map_items:
        for path in item.get("expected_output_artifacts", []):
            if _is_non_empty_string(path):
                handoff_paths.add(path)

    retained_items = [
        item
        for item in items
        if item not in repo_map_items and item not in review_items
    ]
    implementation_ids = {
        item.get("task_id") for item in implementation_items
    }
    for item in retained_items:
        if not isinstance(item, dict):
            continue
        if isinstance(item.get("depends_on"), list):
            item["depends_on"] = [
                dependency
                for dependency in item["depends_on"]
                if dependency not in removed_task_ids
            ]
        if item.get("task_id") not in implementation_ids:
            continue
        item["risk_target"] = implementation_risk_target
        if isinstance(item.get("input_artifacts"), list):
            item["input_artifacts"] = [
                artifact
                for artifact in item["input_artifacts"]
                if artifact not in handoff_paths
            ]
            if not item["input_artifacts"]:
                item.pop("input_artifacts")
        if isinstance(item.get("required_deliverables"), list):
            item["required_deliverables"] = [
                deliverable
                for deliverable in item["required_deliverables"]
                if deliverable != "repo_map_handoff"
            ]

    backlog["items"] = retained_items
    _remove_unused_routing_agents(agent_pool, retained_items)
    _write_json(taskpack_dir / "agent_pool.json", agent_pool)
    _write_json(taskpack_dir / "backlog.json", backlog)
    (taskpack_dir / "README.md").write_text(
        _render_readme(taskpack, backlog, verification),
        encoding="utf-8",
    )
    return {
        "status": "direct_risk_normalized",
        "implementation_risk_target": implementation_risk_target,
        "implementation_task_ids": [
            item["task_id"] for item in implementation_items
        ],
        "removed_repo_map_task_count": len(repo_map_items),
        "removed_review_task_count": len(review_items),
    }


def _require_preserved_delivery_tasks(backlog, changed_task_ids):
    if backlog.get("task_graph_schema_version") != TASKPACK_TASK_GRAPH_SCHEMA_VERSION:
        return
    for delivery in backlog.get("requirement_delivery", []):
        if changed_task_ids.intersection(delivery["task_ids"]):
            raise TaskpackValidationError(
                "cannot remove or replace requirement_delivery tasks during routing normalization"
            )


def _is_review_backlog_item(item):
    return (
        isinstance(item, dict)
        and (
            item.get("required_role") in REVIEWER_ROLE_ALIASES
            or item.get("work_type") in REVIEW_WORK_TYPES
        )
    )


def _remove_unused_routing_agents(agent_pool, retained_items):
    used_roles = {
        item.get("required_role")
        for item in retained_items
        if isinstance(item, dict)
        and _is_non_empty_string(item.get("required_role"))
    }
    removable_roles = {
        REPO_MAP_ROLE,
        CANONICAL_REVIEWER_ROLE,
        "milestone_reviewer",
        *REVIEWER_ROLE_ALIASES,
    }
    agents = agent_pool.get("agents")
    if isinstance(agents, list):
        agent_pool["agents"] = [
            agent
            for agent in agents
            if not (
                isinstance(agent, dict)
                and agent.get("role") in removable_roles - used_roles
            )
        ]
    for field in (
        "role_runtime_profiles",
        "role_prompt_contracts",
        "role_context_packages",
    ):
        role_map = agent_pool.get(field)
        if not isinstance(role_map, dict):
            continue
        for role in removable_roles - used_roles:
            role_map.pop(role, None)


def satisfy_repo_map_with_controller_handoff(
    taskpack_dir,
    handoff_path=REPO_MAP_HANDOFF_PATH,
    *,
    implementation_risk_target="L2",
):
    """Normalize model-authored repo-map topology to one controller producer."""

    taskpack_dir = Path(taskpack_dir).resolve()
    handoff_path = _normalize_repo_relative_artifact_path(
        handoff_path,
        "repo_map_handoff_path",
    )
    if implementation_risk_target not in REPO_MAP_REQUIRED_RISK_TARGETS:
        raise TaskpackValidationError(
            "controller grounding requires an L2 implementation risk target"
        )
    loaded = load_taskpack(taskpack_dir)
    taskpack = loaded["taskpack"]
    agent_pool = loaded["agent_pool"]
    backlog = loaded["backlog"]
    verification = loaded["verification"]
    items = backlog.get("items", [])
    implementation_items = [
        item
        for item in items
        if isinstance(item, dict)
        and item.get("required_role") == DEFAULT_WORKER_ROLE
        and not _is_repo_map_backlog_item(item)
    ]
    if not implementation_items:
        raise TaskpackValidationError(
            "controller grounding requires an implementation_worker task"
        )
    repo_map_items = [
        item
        for item in items
        if isinstance(item, dict) and _is_repo_map_backlog_item(item)
    ]
    repo_map_task_ids = {
        item.get("task_id")
        for item in repo_map_items
        if _is_non_empty_string(item.get("task_id"))
    }
    _require_preserved_delivery_tasks(backlog, repo_map_task_ids)
    if backlog.get("task_graph_schema_version") == TASKPACK_TASK_GRAPH_SCHEMA_VERSION and not repo_map_items:
        raise TaskpackValidationError(
            "task_graph.v2 controller grounding requires an explicitly authored mapping task and acceptance binding"
        )
    if repo_map_items:
        repo_map_item = repo_map_items[0]
    else:
        existing_ids = {
            item.get("task_id")
            for item in items
            if isinstance(item, dict)
        }
        producer_task_id = "TASK-CONTROLLER-REPO-MAP"
        suffix = 2
        while producer_task_id in existing_ids:
            producer_task_id = f"TASK-CONTROLLER-REPO-MAP-{suffix}"
            suffix += 1
        repo_map_item = {
            "task_id": producer_task_id,
            "milestone_id": (
                implementation_items[0].get("milestone_id")
                or "CONTROLLER-GROUNDING"
            ),
            "objective": (
                "Provide deterministic repository grounding for the "
                "implementation tasks in this taskpack."
            ),
            "work_type": "repository_mapping",
            "goal_alignment": (
                "Controller-owned grounding preserves the authored implementation "
                "objectives while supplying bounded repository evidence."
            ),
            "required_deliverables": [
                "repository_understanding_summary",
                "relevant_files_and_entry_points",
                "repo_map_handoff",
                "verification_candidates",
                "implementation_risks",
            ],
            "backlog_status": "done",
            "risk_target": "L0",
            "depends_on": [],
            "read_scope": ["."],
            "write_scope": [".agentteam/generated/"],
            "expected_output_artifacts": [handoff_path],
            "required_role": REPO_MAP_ROLE,
            "blockers": [],
        }

    producer_task_id = repo_map_item["task_id"]
    repo_map_task_ids.add(producer_task_id)
    repo_map_item.update(
        {
            "backlog_status": "done",
            "risk_target": "L0",
            "depends_on": [],
            "expected_output_artifacts": [handoff_path],
            "required_role": REPO_MAP_ROLE,
            "blockers": [],
        }
    )
    _append_unique_string(
        repo_map_item,
        "required_deliverables",
        "repo_map_handoff",
    )
    if not isinstance(repo_map_item.get("write_scope"), list):
        repo_map_item["write_scope"] = []
    if ".agentteam/generated/" not in repo_map_item["write_scope"]:
        repo_map_item["write_scope"].append(".agentteam/generated/")

    retained_items = [
        item
        for item in items
        if not (
            isinstance(item, dict)
            and _is_repo_map_backlog_item(item)
            and item is not repo_map_item
        )
    ]
    if repo_map_item not in retained_items:
        retained_items.insert(0, repo_map_item)
    for item in retained_items:
        if not isinstance(item, dict) or item is repo_map_item:
            continue
        dependencies = []
        for dependency in item.get("depends_on", []):
            normalized = (
                producer_task_id
                if dependency in repo_map_task_ids
                else dependency
            )
            if normalized not in dependencies:
                dependencies.append(normalized)
        item["depends_on"] = dependencies
        if item in implementation_items:
            item["risk_target"] = implementation_risk_target
            if producer_task_id not in item["depends_on"]:
                item["depends_on"].append(producer_task_id)
            _append_unique_string(item, "input_artifacts", handoff_path)
            _append_unique_string(
                item,
                "required_deliverables",
                "repo_map_handoff",
            )

    backlog["items"] = retained_items
    _ensure_controller_repo_map_agent(agent_pool)
    _write_json(taskpack_dir / "agent_pool.json", agent_pool)
    _write_json(taskpack_dir / "backlog.json", backlog)
    (taskpack_dir / "README.md").write_text(
        _render_readme(
            taskpack,
            backlog,
            verification,
        ),
        encoding="utf-8",
    )
    return {
        "status": "controller_grounded",
        "handoff_path": handoff_path,
        "producer_task_id": producer_task_id,
        "dependent_task_ids": [
            item["task_id"] for item in implementation_items
        ],
        "created_producer": not repo_map_items,
        "removed_task_count": max(0, len(repo_map_items) - 1),
        "implementation_risk_target": implementation_risk_target,
    }


def _ensure_controller_repo_map_agent(agent_pool):
    agents = agent_pool.get("agents")
    if not isinstance(agents, list):
        return
    if not any(
        isinstance(agent, dict) and agent.get("role") == REPO_MAP_ROLE
        for agent in agents
    ):
        existing_ids = {
            agent.get("agent_id")
            for agent in agents
            if isinstance(agent, dict)
        }
        agent_id = "agent-repo-map-controller"
        suffix = 2
        while agent_id in existing_ids:
            agent_id = f"agent-repo-map-controller-{suffix}"
            suffix += 1
        agents.insert(
            0,
            {
                "agent_id": agent_id,
                "role": REPO_MAP_ROLE,
                "status": "idle",
                "inbox_path": f"mailboxes/{agent_id}/inbox.jsonl",
                "outbox_path": f"mailboxes/{agent_id}/outbox.jsonl",
            },
        )
    profiles = agent_pool.get("role_runtime_profiles")
    if isinstance(profiles, dict) and REPO_MAP_ROLE not in profiles:
        worker_profile = profiles.get(DEFAULT_WORKER_ROLE)
        profiles[REPO_MAP_ROLE] = (
            dict(worker_profile)
            if isinstance(worker_profile, dict)
            else {"adapter": "codex"}
        )


def draft_deterministic_taskpack_skeleton(
    project_root,
    goal,
    draft_root,
    taskpack_id=None,
    context_refs=None,
    verification_command=None,
    verification_profile=None,
    codex_timeout_seconds=1800,
):
    if classify_goal_kind(goal) == "optimization":
        raise TaskpackValidationError(
            "deterministic taskpack skeleton requires semantic authoring for optimization goals"
        )
    result = draft_taskpack_files(
        project_root=project_root,
        goal=goal,
        draft_root=draft_root,
        taskpack_id=taskpack_id,
        read_scope=["."],
        write_scope=[".agentteam/generated/"],
        verification_command=verification_command,
        verification_profile=verification_profile,
        allow_merge=False,
        codex_timeout_seconds=codex_timeout_seconds,
        role_routing=False,
    )
    taskpack_dir = Path(result["taskpack_dir"])
    refs = _string_dict(context_refs, "context_refs")
    taskpack = _read_json(taskpack_dir / "taskpack.yaml")
    backlog = _read_json(taskpack_dir / "backlog.json")
    verification = _read_json(taskpack_dir / "verification.json")
    semantic_slots = [
        "task_specific_objective",
        "goal_alignment",
        "read_scope_refinement",
        "write_scope_refinement",
        "verification_plan",
        "evidence_paths",
    ]

    taskpack["authoring_mode"] = "deterministic_skeleton"
    taskpack["semantic_authoring_required"] = True
    taskpack["context_refs"] = refs
    taskpack["semantic_slots"] = semantic_slots
    policy = taskpack.get("policy") if isinstance(taskpack.get("policy"), dict) else {}
    policy["allow_merge"] = False
    policy["operator_review_required"] = True
    taskpack["policy"] = policy

    item = backlog["items"][0]
    item["work_type"] = "code_investigation"
    item["objective"] = (
        "Review the supplied deterministic context references and complete the "
        f"semantic task slots before code changes for: {goal}"
    )
    item["goal_alignment"] = (
        "This deterministic skeleton preserves taskpack.original_goal but does "
        "not infer repository semantics; semantic authoring is required before "
        f"selecting code changes for: {goal}"
    )
    item["required_deliverables"] = [
        "context_refs_review",
        "semantic_slots_completion",
        "verification_summary",
        "recommended_next_implementation_tasks",
    ]
    item["read_scope"] = ["."]
    item["write_scope"] = [".agentteam/generated/"]
    item["semantic_authoring_required"] = True
    item["context_refs"] = refs
    item["semantic_slots"] = semantic_slots
    item["blockers"] = ["semantic_authoring_required"]

    _write_json(taskpack_dir / "taskpack.yaml", taskpack)
    _write_json(taskpack_dir / "backlog.json", backlog)
    (taskpack_dir / "README.md").write_text(_render_readme(taskpack, backlog, verification), encoding="utf-8")
    validate_taskpack(taskpack_dir)
    return result


def materialize_semantic_taskpack(
    skeleton_taskpack_dir,
    output_root,
    semantic_task,
    taskpack_id=None,
):
    skeleton_taskpack_dir = Path(skeleton_taskpack_dir).resolve()
    loaded = load_taskpack(skeleton_taskpack_dir)
    _require_semantic_skeleton(loaded)
    semantic_task = _validate_semantic_task_materialization(semantic_task)

    source_taskpack = loaded["taskpack"]
    source_taskpack_id = _validate_existing_taskpack_id(source_taskpack.get("taskpack_id"))
    taskpack_id = _resolve_materialized_taskpack_id(taskpack_id, source_taskpack_id, output_root)
    output_root = Path(output_root).resolve()
    taskpack_dir = (output_root / taskpack_id).resolve()
    _require_contained_path(taskpack_dir, output_root, "taskpack_dir")
    if taskpack_dir.exists():
        raise TaskpackValidationError(f"materialized taskpack already exists: {taskpack_dir}")

    inventory = _build_taskpack_artifact_inventory(skeleton_taskpack_dir)
    _validate_taskpack_artifact_inventory(skeleton_taskpack_dir, inventory)
    for relative_path, source_path in inventory:
        destination_path = taskpack_dir / relative_path
        destination_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source_path, destination_path)

    taskpack = _read_json(taskpack_dir / "taskpack.yaml")
    backlog = _read_json(
        _resolve_companion_artifact_path(
            taskpack_dir,
            (taskpack.get("files") if isinstance(taskpack.get("files"), dict) else {}).get(
                "backlog",
                "backlog.json",
            ),
            "files.backlog",
        )
    )
    verification = _read_json(
        _resolve_companion_artifact_path(
            taskpack_dir,
            (taskpack.get("files") if isinstance(taskpack.get("files"), dict) else {}).get(
                "verification",
                "verification.json",
            ),
            "files.verification",
        )
    )

    taskpack["taskpack_id"] = taskpack_id
    taskpack["status"] = "draft"
    taskpack["authoring_mode"] = "semantic_materialized"
    taskpack["semantic_authoring_required"] = False
    taskpack["materialized_from"] = {
        "taskpack_id": source_taskpack_id,
        "taskpack_dir": str(skeleton_taskpack_dir),
        "authoring_mode": source_taskpack.get("authoring_mode") or "unknown",
    }
    taskpack["semantic_slots_completed"] = [
        "task_specific_objective",
        "goal_alignment",
        "read_scope_refinement",
        "write_scope_refinement",
        "verification_plan",
        "evidence_paths",
    ]

    items = backlog.get("items") if isinstance(backlog, dict) else None
    if not isinstance(items, list) or not items:
        raise TaskpackValidationError("skeleton backlog must contain at least one task")
    item = dict(items[0])
    source_task_id = item["task_id"]
    item["task_id"] = f"TASK-{taskpack_id.upper().replace('-', '_')}-001"
    item["objective"] = semantic_task["objective"]
    item["goal_alignment"] = semantic_task["goal_alignment"]
    item["read_scope"] = semantic_task["read_scope"]
    item["write_scope"] = semantic_task["write_scope"]
    item["work_type"] = semantic_task["work_type"]
    item["required_deliverables"] = semantic_task["required_deliverables"]
    item["required_role"] = semantic_task["required_role"]
    item["backlog_status"] = semantic_task["backlog_status"]
    item["risk_target"] = semantic_task["risk_target"]
    item["depends_on"] = semantic_task["depends_on"]
    for field in TASKPACK_TASK_GRAPH_TASK_FIELDS:
        if field in semantic_task:
            item[field] = copy.deepcopy(semantic_task[field])
    item["blockers"] = []
    item["semantic_authoring_required"] = False
    item["semantic_materialization"] = {
        "source_taskpack_id": source_taskpack_id,
        "evidence_paths": semantic_task["evidence_paths"],
    }
    if semantic_task["evidence_paths"]:
        item["evidence_paths"] = semantic_task["evidence_paths"]
    for key in ("context_refs", "semantic_slots"):
        if key in item:
            item.pop(key)
    backlog["backlog_id"] = f"BL-{taskpack_id}"
    backlog["items"] = [item]
    if backlog.get("task_graph_schema_version") == TASKPACK_TASK_GRAPH_SCHEMA_VERSION:
        for delivery in backlog["requirement_delivery"]:
            delivery["task_ids"] = [
                item["task_id"] if task_id == source_task_id else task_id
                for task_id in delivery["task_ids"]
            ]

    verification["command"] = semantic_task["verification_command"]

    _write_json(taskpack_dir / "taskpack.yaml", taskpack)
    _write_json(
        _resolve_companion_artifact_path(
            taskpack_dir,
            (taskpack.get("files") if isinstance(taskpack.get("files"), dict) else {}).get(
                "backlog",
                "backlog.json",
            ),
            "files.backlog",
        ),
        backlog,
    )
    _write_json(
        _resolve_companion_artifact_path(
            taskpack_dir,
            (taskpack.get("files") if isinstance(taskpack.get("files"), dict) else {}).get(
                "verification",
                "verification.json",
            ),
            "files.verification",
        ),
        verification,
    )
    (taskpack_dir / "README.md").write_text(_render_readme(taskpack, backlog, verification), encoding="utf-8")
    validation = validate_taskpack(taskpack_dir)
    return {
        "taskpack_dir": str(taskpack_dir),
        "taskpack_id": taskpack_id,
        "source_taskpack_id": source_taskpack_id,
        "validation": validation,
    }


def materialize_taskpack_blueprint(
    project_root,
    blueprint_path,
    output_root,
    taskpack_id=None,
    dry_run=False,
):
    project_root = Path(project_root).resolve()
    blueprint_path = Path(blueprint_path)
    if not blueprint_path.is_absolute():
        blueprint_path = project_root / blueprint_path
    blueprint_path = blueprint_path.resolve()
    output_root = Path(output_root).resolve()
    _require_contained_path(blueprint_path, project_root, "blueprint_path")
    if not project_root.is_dir() or not _is_git_repo(project_root):
        raise TaskpackValidationError("project_root must be a git repository")

    source_blueprint = _read_json(blueprint_path)
    blueprint_relative_path = blueprint_path.relative_to(project_root).as_posix()
    _validate_taskpack_blueprint_schema(source_blueprint)
    blueprint, authority_resolutions, registry_resolutions = (
        _resolve_blueprint_controller_action_inputs(
            source_blueprint,
            project_root=project_root,
        )
    )
    _validate_taskpack_blueprint(
        blueprint,
        project_root=project_root,
        blueprint_relative_path=blueprint_relative_path,
    )
    _require_git_tracked_path(
        project_root,
        blueprint_relative_path,
        "blueprint_path",
    )

    declared_taskpack_id = _validate_existing_taskpack_id(
        blueprint["taskpack"]["taskpack_id"]
    )
    if blueprint["blueprint_id"] != declared_taskpack_id:
        raise TaskpackValidationError(
            "blueprint_id must equal taskpack.taskpack_id"
        )
    if taskpack_id is not None and taskpack_id != declared_taskpack_id:
        raise TaskpackValidationError(
            "taskpack_id override must equal the approved blueprint taskpack_id"
        )
    taskpack_id = declared_taskpack_id

    context = _taskpack_blueprint_context(
        source_blueprint,
        project_root=project_root,
        blueprint_path=blueprint_path,
        blueprint_relative_path=blueprint_relative_path,
    )
    if authority_resolutions:
        context["materialized_authority_bindings"] = (
            authority_resolutions
        )
        context["materialized_authority_bindings_sha256"] = (
            _sha256_json(authority_resolutions)
        )
    if registry_resolutions:
        context["materialized_registry_bindings"] = registry_resolutions
        context["materialized_registry_bindings_sha256"] = (
            _sha256_json(registry_resolutions)
        )
    approval_diagnostics = []
    try:
        approval_context = _validate_taskpack_blueprint_approval(
            source_blueprint,
            project_root=project_root,
            context=context,
        )
    except TaskpackValidationError as exc:
        if not dry_run:
            raise
        approval_context = {}
        approval_diagnostics.append(str(exc))
    context.update(approval_context)
    if not dry_run:
        _require_blueprint_authority_matches_head(
            project_root,
            source_blueprint,
            blueprint_relative_path,
        )

    if dry_run:
        with tempfile.TemporaryDirectory(prefix="agentteam-blueprint-dry-run-") as temp_root:
            taskpack_dir = Path(temp_root) / taskpack_id
            manifest = _generate_taskpack_blueprint(
                blueprint,
                project_root=project_root,
                blueprint_relative_path=blueprint_relative_path,
                taskpack_dir=taskpack_dir,
                context=context,
                freeze_eligible=False,
                approval_diagnostics=approval_diagnostics,
            )
        manifest["taskpack_dir"] = None
        manifest["manifest_path"] = None
        manifest["dry_run"] = True
        return manifest

    taskpack_dir = (output_root / taskpack_id).resolve()
    _require_contained_path(taskpack_dir, output_root, "taskpack_dir")
    manifest_path = output_root / f"{taskpack_id}.materialization_manifest.json"
    if taskpack_dir.exists():
        raise TaskpackValidationError(
            f"materialized taskpack already exists: {taskpack_dir}"
        )
    if manifest_path.exists():
        raise TaskpackValidationError(
            f"materialization manifest already exists: {manifest_path}"
        )

    output_root_existed = output_root.exists()
    output_root.mkdir(parents=True, exist_ok=True)
    staging_dir = Path(
        tempfile.mkdtemp(
            prefix=f".{taskpack_id}.materializing-",
            dir=output_root,
        )
    )
    staged_taskpack_dir = staging_dir / taskpack_id
    staged_manifest_path = staging_dir / "materialization_manifest.json"
    committed_taskpack = False
    try:
        manifest = _generate_taskpack_blueprint(
            blueprint,
            project_root=project_root,
            blueprint_relative_path=blueprint_relative_path,
            taskpack_dir=staged_taskpack_dir,
            context=context,
            freeze_eligible=True,
            approval_diagnostics=[],
        )
        _write_json(staged_manifest_path, manifest)
        staged_taskpack_dir.rename(taskpack_dir)
        committed_taskpack = True
        staged_manifest_path.rename(manifest_path)
    except Exception:
        if committed_taskpack and taskpack_dir.exists():
            _remove_materialization_tree(taskpack_dir, ignore_errors=True)
        if manifest_path.exists():
            manifest_path.unlink()
        if staging_dir.exists():
            _remove_materialization_tree(staging_dir, ignore_errors=True)
        if not output_root_existed:
            try:
                output_root.rmdir()
            except OSError:
                pass
        raise
    if staging_dir.exists():
        _remove_materialization_tree(staging_dir)

    manifest["taskpack_dir"] = str(taskpack_dir)
    manifest["manifest_path"] = str(manifest_path)
    manifest["dry_run"] = False
    return manifest


def _remove_materialization_tree(path, *, ignore_errors=False):
    path = Path(path)
    try:
        for root, directories, files in os.walk(
            path,
            topdown=True,
            followlinks=False,
        ):
            root_path = Path(root)
            root_path.chmod(root_path.stat().st_mode | stat.S_IRWXU)
            for name in directories:
                candidate = root_path / name
                if candidate.is_symlink():
                    continue
                candidate.chmod(
                    candidate.stat().st_mode | stat.S_IRWXU
                )
            for name in files:
                candidate = root_path / name
                if candidate.is_symlink():
                    continue
                candidate.chmod(
                    candidate.stat().st_mode
                    | stat.S_IRUSR
                    | stat.S_IWUSR
                )
        shutil.rmtree(path)
    except OSError:
        if not ignore_errors:
            raise


def _validate_taskpack_blueprint_schema(blueprint):
    if not isinstance(blueprint, dict):
        raise TaskpackValidationError("blueprint must be an object")
    try:
        import jsonschema
    except ImportError as exc:
        raise TaskpackValidationError(
            "jsonschema is required to validate taskpack blueprints"
        ) from exc

    schema = _read_json(TASKPACK_BLUEPRINT_SCHEMA_PATH)
    try:
        validator_class = jsonschema.validators.validator_for(schema)
        validator_class.check_schema(schema)
        validator = validator_class(schema, format_checker=jsonschema.FormatChecker())
        errors = sorted(
            validator.iter_errors(blueprint),
            key=lambda error: tuple(str(part) for part in error.absolute_path),
        )
    except jsonschema.SchemaError as exc:
        raise TaskpackValidationError(
            f"invalid bundled taskpack blueprint schema: {exc.message}"
        ) from exc
    if not errors:
        return
    rendered = []
    for error in errors:
        path = ".".join(str(part) for part in error.absolute_path) or "<root>"
        rendered.append(f"{path}: {error.message}")
    raise TaskpackValidationError(
        "taskpack blueprint schema validation failed: " + "; ".join(rendered)
    )


def _validate_taskpack_blueprint(
    blueprint,
    *,
    project_root,
    blueprint_relative_path,
):
    errors = []
    agents = blueprint["agents"]
    declared_roles = set()
    seen_agent_ids = set()
    role_runtime_profiles = {}
    for agent in agents:
        agent_id = agent["agent_id"]
        role = agent["role"]
        if agent_id in seen_agent_ids:
            errors.append(f"duplicate agent_id: {agent_id}")
        seen_agent_ids.add(agent_id)
        if agent_id in TASKPACK_BLUEPRINT_CONTROL_AGENT_IDS:
            errors.append(
                f"blueprint agents must not duplicate control-plane agent: {agent_id}"
            )
        if role in TASKPACK_BLUEPRINT_CONTROL_ROLES:
            errors.append(
                f"blueprint agents must declare execution roles, not control role: {role}"
            )
        existing_profile = role_runtime_profiles.get(role)
        if existing_profile is not None and existing_profile != agent["runtime_profile"]:
            errors.append(
                f"agents for role {role} must use one runtime_profile"
            )
        role_runtime_profiles[role] = agent["runtime_profile"]
        declared_roles.add(role)

    tasks = blueprint["tasks"]
    task_id_set = set()
    dependency_graph = {}
    expected_output_producers = {}
    for task in tasks:
        task_id = task["task_id"]
        if task_id in task_id_set:
            errors.append(f"duplicate task_id: {task_id}")
        task_id_set.add(task_id)
        dependency_graph[task_id] = list(task["depends_on"])
        for artifact_path in task.get("expected_output_artifacts", []):
            expected_output_producers.setdefault(artifact_path, []).append(task_id)
    for artifact_path, producers in expected_output_producers.items():
        if len(producers) > 1:
            errors.append(
                "expected_output_artifacts must have one producer: "
                f"{artifact_path} declared by {', '.join(producers)}"
            )

    for task in tasks:
        task_id = task["task_id"]
        if task["required_role"] not in declared_roles:
            errors.append(
                f"{task_id} required_role is not declared by blueprint agents: "
                f"{task['required_role']}"
            )
        for field_name in (
            "read_scope",
            "write_scope",
            "input_artifacts",
            "expected_output_artifacts",
            "evidence_paths",
        ):
            for value in task.get(field_name, []):
                _validate_blueprint_repository_path(
                    value,
                    f"{task_id} {field_name}",
                    errors,
                    allow_repository_root=field_name == "read_scope",
                )
                _validate_blueprint_resolved_repository_path(
                    project_root,
                    value,
                    f"{task_id} {field_name}",
                    errors,
                )
                if field_name == "input_artifacts":
                    input_path = project_root / value
                    producers = expected_output_producers.get(value, [])
                    if producers:
                        ancestors = _blueprint_gate_task_ancestors(
                            task_id,
                            dependency_graph,
                            task_id_set,
                        )
                        if len(producers) != 1 or producers[0] not in ancestors:
                            errors.append(
                                f"{task_id} input_artifacts is not produced by "
                                "exactly one ancestor task: "
                                f"{value}"
                            )
                    elif not input_path.is_file():
                        errors.append(
                            f"{task_id} input_artifacts does not exist: {value}"
                        )
                    else:
                        try:
                            input_path.resolve().relative_to(project_root)
                        except ValueError:
                            errors.append(
                                f"{task_id} input_artifacts resolves outside repository: "
                                f"{value}"
                            )
        if blueprint_relative_path not in task["input_artifacts"]:
            errors.append(
                f"{task_id} input_artifacts must include tracked blueprint "
                f"{blueprint_relative_path}"
            )
    _validate_blueprint_write_scope_cardinality(blueprint, tasks, task_id_set, errors)
    _validate_dependency_graph(dependency_graph, task_id_set, errors)
    if blueprint.get("task_graph_schema_version") == TASKPACK_TASK_GRAPH_SCHEMA_VERSION:
        _validate_semantic_authority_contract(
            blueprint.get("semantic_authority"), tasks, errors, required=False,
        )
    _validate_taskpack_task_graph(
        {
            "items": tasks,
            **{
                field: blueprint[field]
                for field in ("task_graph_schema_version", "requirement_delivery")
                if field in blueprint
            },
        },
        {**blueprint["taskpack"], "semantic_authority": blueprint.get("semantic_authority")},
        errors,
    )

    decision_contract = blueprint.get("decision_contract")
    if decision_contract is not None:
        if "decision_contract" not in blueprint["approval"]["digest_bindings"]:
            errors.append(
                "decision-aware blueprint approval must bind decision_contract"
            )
        try:
            validated_contract = validate_taskpack_decision_contract(
                decision_contract,
                task_ids=task_id_set,
            )
        except DecisionRuntimeError as exc:
            errors.append(str(exc))
        else:
            bindings = validated_contract["task_bindings"]
            missing_bindings = sorted(task_id_set.difference(bindings))
            if missing_bindings:
                errors.append(
                    "decision-aware blueprint must bind every task: "
                    + ", ".join(missing_bindings)
                )
            decisions_by_id = {
                item["decision_id"]: item
                for item in validated_contract["decisions"]
            }
            non_execution_bindings = sorted(
                task_id
                for task_id, decision_id in bindings.items()
                if decisions_by_id[decision_id]["decision_kind"] != "execution"
            )
            if non_execution_bindings:
                errors.append(
                    "decision-aware blueprint tasks must bind execution decisions: "
                    + ", ".join(non_execution_bindings)
                )

    for field_name in ("source_plan", "research_authority"):
        value = blueprint.get(field_name)
        if value is None:
            continue
        _validate_blueprint_repository_path(
            value,
            field_name,
            errors,
            allow_repository_root=False,
        )
        path = project_root / value
        if not path.is_file():
            errors.append(f"{field_name} does not exist: {value}")
        else:
            try:
                path.resolve().relative_to(project_root)
            except ValueError:
                errors.append(f"{field_name} resolves outside repository: {value}")
            try:
                _require_git_tracked_path(project_root, value, field_name)
            except TaskpackValidationError as exc:
                errors.append(str(exc))

    for schema_path in blueprint.get("schema_inventory", []):
        _validate_blueprint_repository_path(
            schema_path,
            "schema_inventory",
            errors,
            allow_repository_root=False,
        )
        _validate_blueprint_resolved_repository_path(
            project_root,
            schema_path,
            "schema_inventory",
            errors,
        )
        if not (project_root / schema_path).is_file():
            errors.append(f"schema_inventory path does not exist: {schema_path}")
        else:
            try:
                _require_git_tracked_path(
                    project_root,
                    schema_path,
                    "schema_inventory",
                )
            except TaskpackValidationError as exc:
                errors.append(str(exc))

    approval = blueprint["approval"]
    for field_name in ("record_path", "schema_path"):
        _validate_blueprint_repository_path(
            approval[field_name],
            f"approval.{field_name}",
            errors,
            allow_repository_root=False,
        )
        _validate_blueprint_resolved_repository_path(
            project_root,
            approval[field_name],
            f"approval.{field_name}",
            errors,
        )
    review_schema_path = project_root / approval["schema_path"]
    if not review_schema_path.is_file():
        errors.append(
            f"approval.schema_path does not exist: {approval['schema_path']}"
        )
    else:
        try:
            _require_git_tracked_path(
                project_root,
                approval["schema_path"],
                "approval.schema_path",
            )
        except TaskpackValidationError as exc:
            errors.append(str(exc))

    operator_review_required = blueprint["policy"].get(
        "operator_review_required"
    )
    if operator_review_required is not None and not isinstance(
        operator_review_required,
        bool,
    ):
        errors.append("policy.operator_review_required must be a boolean")

    gates = blueprint.get("post_backlog_gates", [])
    controller_only = not blueprint["tasks"]
    if controller_only:
        if (
            blueprint["taskpack"].get("execution_mode")
            != "controller_only"
        ):
            errors.append(
                "controller-only blueprint requires "
                "taskpack.execution_mode=controller_only"
            )
        if blueprint["agents"]:
            errors.append(
                "controller-only blueprint must not declare model agents"
            )
        if not gates:
            errors.append(
                "controller-only blueprint requires deterministic gates"
            )
        if not blueprint["approval"].get(
            "runtime_release_binding_required"
        ):
            errors.append(
                "controller-only blueprint requires candidate release binding"
            )
        try:
            from .experiment_gates import (
                Phase2GateError,
                validate_controller_gate_graph,
            )

            validate_controller_gate_graph(gates)
        except (ImportError, Phase2GateError) as exc:
            errors.append(
                f"controller gate graph validation failed: {exc}"
            )
        try:
            _validate_controller_action_authority(
                project_root,
                gates,
            )
        except TaskpackValidationError as exc:
            errors.append(str(exc))
    gate_ids = set()
    combined_graph = {key: list(value) for key, value in dependency_graph.items()}
    for gate in gates:
        gate_id = gate["gate_id"]
        if gate_id in task_id_set or gate_id in gate_ids:
            errors.append(f"duplicate task or gate ID: {gate_id}")
        gate_ids.add(gate_id)
        if controller_only:
            for field_name in (
                "executor",
                "evidence_schema",
                "relation_validator",
                "controller_entrypoint",
            ):
                if not _is_non_empty_string(gate.get(field_name)):
                    errors.append(
                        f"{gate_id} controller-only gate requires "
                        f"{field_name}"
                    )
        if gate.get("controller_entrypoint") or gate.get(
            "relation_validator"
        ):
            try:
                from .experiment_gates import (
                    Phase2GateError,
                    resolve_gate_spec,
                )

                resolve_gate_spec(gate)
            except (ImportError, Phase2GateError) as exc:
                errors.append(
                    f"{gate_id} controller registry validation failed: {exc}"
                )
        combined_graph[gate_id] = list(gate["depends_on"])
        for field_name in (
            "evidence_artifact",
            "evidence_schema",
            "operator_authorization_schema",
            "operator_approval_schema",
        ):
            value = gate.get(field_name)
            if value is not None:
                _validate_blueprint_repository_path(
                    value,
                    f"{gate_id} {field_name}",
                    errors,
                    allow_repository_root=False,
                )
                _validate_blueprint_resolved_repository_path(
                    project_root,
                    value,
                    f"{gate_id} {field_name}",
                    errors,
                )
        if gate.get("operator_authorization_required") and gate.get(
            "controller_entrypoint"
        ):
            if not _is_non_empty_string(
                gate.get("operator_authorization_schema")
            ):
                errors.append(
                    f"{gate_id} controller-managed operator authorization "
                    "requires operator_authorization_schema"
                )
            if not _is_non_empty_string(
                gate.get("operator_authorization_required_decision")
            ):
                errors.append(
                    f"{gate_id} controller-managed operator authorization "
                    "requires operator_authorization_required_decision"
                )
        if gate.get("operator_review_required"):
            if not _is_non_empty_string(gate.get("operator_approval_schema")):
                errors.append(
                    f"{gate_id} operator_review_required requires operator_approval_schema"
                )
            if not _is_non_empty_string(
                gate.get("operator_approval_required_decision")
            ):
                errors.append(
                    f"{gate_id} operator_review_required requires "
                    "operator_approval_required_decision"
                )
    _validate_dependency_graph(combined_graph, task_id_set | gate_ids, errors)
    for gate in gates:
        for field_name in (
            "evidence_schema",
            "operator_authorization_schema",
            "operator_approval_schema",
        ):
            schema_path = gate.get(field_name)
            if schema_path is None or (project_root / schema_path).is_file():
                continue
            ancestors = _blueprint_gate_task_ancestors(
                gate["gate_id"],
                combined_graph,
                task_id_set,
            )
            if not any(
                _blueprint_path_in_write_scope(
                    schema_path,
                    next(
                        task["write_scope"]
                        for task in tasks
                        if task["task_id"] == ancestor
                    ),
                )
                for ancestor in ancestors
            ):
                errors.append(
                    f"{gate['gate_id']} {field_name} must exist or be inside "
                    f"an ancestor task write_scope: {schema_path}"
                )

    if errors:
        raise TaskpackValidationError("; ".join(errors))


def _validate_blueprint_repository_path(
    value,
    field_name,
    errors,
    *,
    allow_repository_root,
):
    if not isinstance(value, str) or not value.strip():
        errors.append(f"{field_name} must contain non-empty repository-relative paths")
        return
    path = Path(value)
    if path.is_absolute():
        errors.append(f"{field_name} must be repository-relative: {value}")
    elif _write_scope_escapes_repository(path):
        errors.append(f"{field_name} must stay inside repository: {value}")
    elif not allow_repository_root and _write_scope_is_repository_root(path):
        errors.append(f"{field_name} must not name repository root")


def _validate_blueprint_resolved_repository_path(
    project_root,
    value,
    field_name,
    errors,
):
    try:
        (project_root / value).resolve().relative_to(project_root)
    except ValueError:
        errors.append(f"{field_name} resolves outside repository: {value}")


def _blueprint_gate_task_ancestors(gate_id, graph, task_ids):
    ancestors = set()
    pending = list(graph.get(gate_id, []))
    while pending:
        dependency = pending.pop()
        if dependency in ancestors:
            continue
        if dependency in task_ids:
            ancestors.add(dependency)
        pending.extend(graph.get(dependency, []))
    return ancestors


def _validate_blueprint_write_scope_cardinality(
    blueprint,
    tasks,
    task_ids,
    errors,
):
    policy = (blueprint.get("contract") or {}).get(
        "write_scope_cardinality_policy"
    )
    if policy is None:
        return
    if not isinstance(policy, dict):
        errors.append("contract.write_scope_cardinality_policy must be an object")
        return
    default_max = policy.get("default_max_entries")
    exceptions = policy.get("exact_path_exceptions")
    if (
        not isinstance(default_max, int)
        or isinstance(default_max, bool)
        or default_max < 1
    ):
        errors.append(
            "contract.write_scope_cardinality_policy.default_max_entries "
            "must be a positive integer"
        )
        return
    if not isinstance(exceptions, dict):
        errors.append(
            "contract.write_scope_cardinality_policy.exact_path_exceptions "
            "must be an object"
        )
        return
    unknown_exceptions = sorted(set(exceptions) - set(task_ids))
    for task_id in unknown_exceptions:
        errors.append(
            "contract.write_scope_cardinality_policy exception references "
            f"unknown task: {task_id}"
        )
    for task in tasks:
        task_id = task["task_id"]
        write_count = len(task.get("write_scope") or [])
        if task_id in exceptions:
            expected_count = exceptions[task_id]
            if (
                not isinstance(expected_count, int)
                or isinstance(expected_count, bool)
                or expected_count < 1
            ):
                errors.append(
                    "contract.write_scope_cardinality_policy exception for "
                    f"{task_id} must be a positive integer"
                )
            elif write_count != expected_count:
                errors.append(
                    f"{task_id} write_scope count {write_count} does not match "
                    f"the contract exception {expected_count}"
                )
        elif write_count > default_max:
            errors.append(
                f"{task_id} write_scope count {write_count} exceeds the "
                f"contract default maximum {default_max}"
            )


def _blueprint_path_in_write_scope(path, write_scope):
    candidate = Path(path)
    for scope in write_scope:
        scope_path = Path(scope)
        if any(character in scope for character in "*?[]"):
            if candidate.match(scope):
                return True
            continue
        if candidate == scope_path:
            return True
        try:
            candidate.relative_to(scope_path)
            return True
        except ValueError:
            continue
    return False


def _taskpack_blueprint_context(
    blueprint,
    *,
    project_root,
    blueprint_path,
    blueprint_relative_path,
):
    source_plan_path = project_root / blueprint["source_plan"]
    context = {
        "blueprint_path": blueprint_relative_path,
        "blueprint_sha256": _sha256_file(blueprint_path),
        "source_plan": blueprint["source_plan"],
        "source_plan_sha256": _sha256_file(source_plan_path),
        "project_source_commit": _git_output(project_root, "rev-parse", "HEAD"),
        "git_object_format": _git_output(
            project_root,
            "rev-parse",
            "--show-object-format",
        ),
    }
    if blueprint.get("research_authority"):
        context["research_authority"] = blueprint["research_authority"]
        context["research_authority_sha256"] = _sha256_file(
            project_root / blueprint["research_authority"]
        )
    if blueprint.get("schema_inventory"):
        context["schema_inventory"] = [
            {
                "path": schema_path,
                "sha256": _sha256_file(project_root / schema_path),
            }
            for schema_path in sorted(blueprint["schema_inventory"])
        ]
        context["schema_inventory_sha256"] = _sha256_json(
            context["schema_inventory"]
        )
    if blueprint.get("decision_contract") is not None:
        context["decision_contract_sha256"] = _sha256_json(
            blueprint["decision_contract"]
        )
    return context


def _validate_taskpack_blueprint_approval(
    blueprint,
    *,
    project_root,
    context,
):
    approval = blueprint["approval"]
    record_path = project_root / approval["record_path"]
    if not record_path.is_file():
        raise TaskpackValidationError(
            f"blueprint approval record is missing: {approval['record_path']}"
        )
    _require_git_tracked_path(
        project_root,
        approval["record_path"],
        "approval.record_path",
    )
    record = _read_json(record_path)
    review_schema_path = project_root / approval["schema_path"]
    review_schema = _read_json(review_schema_path)
    try:
        import jsonschema

        validator_class = jsonschema.validators.validator_for(review_schema)
        validator_class.check_schema(review_schema)
        validator = validator_class(
            review_schema,
            format_checker=jsonschema.FormatChecker(),
        )
        validation_errors = sorted(
            validator.iter_errors(record),
            key=lambda error: tuple(str(part) for part in error.absolute_path),
        )
    except (jsonschema.SchemaError, jsonschema.ValidationError) as exc:
        raise TaskpackValidationError(
            f"approval schema validation failed: {exc.message}"
        ) from exc
    if validation_errors:
        details = "; ".join(error.message for error in validation_errors)
        raise TaskpackValidationError(
            f"blueprint approval record does not match review schema: {details}"
        )
    if record.get("decision") != approval["required_decision"]:
        raise TaskpackValidationError(
            "blueprint approval decision is not "
            f"{approval['required_decision']}: {record.get('decision')}"
        )
    remaining_escalations = record.get("remaining_escalations")
    if isinstance(remaining_escalations, list) and remaining_escalations:
        raise TaskpackValidationError(
            "blueprint approval has remaining escalations"
        )

    digest_values = {
        "source_plan": context["source_plan_sha256"],
        "blueprint": context["blueprint_sha256"],
        "research_authority": context.get("research_authority_sha256"),
        "review_schema": _sha256_file(review_schema_path),
        "stage_vocabulary": _sha256_json(
            (blueprint.get("contract") or {}).get("stage_vocabulary")
        ),
        "contract": _sha256_json(blueprint.get("contract")),
        "decision_contract": context.get("decision_contract_sha256"),
        "schema_inventory": context.get("schema_inventory_sha256"),
    }
    digest_record_fields = {
        "source_plan": "plan_sha256",
        "blueprint": "blueprint_sha256",
        "research_authority": "research_authority_sha256",
        "review_schema": "review_schema_sha256",
        "stage_vocabulary": "stage_vocabulary_sha256",
        "contract": "contract_decisions_sha256",
        "decision_contract": "decision_contract_sha256",
        "schema_inventory": "schema_inventory_sha256",
    }
    for binding in approval["digest_bindings"]:
        expected = digest_values.get(binding)
        actual = record.get(digest_record_fields[binding])
        if expected is None or actual != expected:
            raise TaskpackValidationError(
                f"blueprint approval digest mismatch for {binding}"
            )

    git_object_format = context["git_object_format"]
    if git_object_format not in {"sha1", "sha256"}:
        raise TaskpackValidationError(
            f"unsupported Git object format: {git_object_format}"
        )
    if approval.get("git_object_format_required"):
        if record.get("git_object_format") != git_object_format:
            raise TaskpackValidationError(
                "blueprint approval Git object format does not match repository"
            )
    oid = record.get("preflight_release_source_commit")
    oid_length = 40 if git_object_format == "sha1" else 64
    if not isinstance(oid, str) or not re.fullmatch(
        rf"[0-9a-f]{{{oid_length}}}",
        oid,
    ):
        raise TaskpackValidationError(
            f"approval release source commit must be a {git_object_format} Git OID"
        )
    completed = subprocess.run(
        ["git", "cat-file", "-e", f"{oid}^{{commit}}"],
        cwd=project_root,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        raise TaskpackValidationError(
            "approval release source commit is not a commit in the target repository"
        )

    release_id = record.get("preflight_release_id")
    release_source_commit = oid
    if approval.get("runtime_release_binding_required"):
        release = _active_taskpack_blueprint_release(project_root)
        if release.get("release_id") != release_id:
            raise TaskpackValidationError(
                "active runtime release ID does not match blueprint approval"
            )
        manifest_source_commit = release.get("source_commit")
        if manifest_source_commit != release_source_commit:
            raise TaskpackValidationError(
                "active runtime release source commit does not match blueprint approval"
            )
        completed = subprocess.run(
            [
                "git",
                "merge-base",
                "--is-ancestor",
                release_source_commit,
                context["project_source_commit"],
            ],
            cwd=project_root,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )
        if completed.returncode != 0:
            raise TaskpackValidationError(
                "preflight release source commit is not an ancestor "
                "of the blueprint source commit"
            )
    pre04_integration_commit = record.get("pre04_integration_commit")
    if approval.get("pre04_ancestor_binding_required"):
        if not isinstance(pre04_integration_commit, str) or not re.fullmatch(
            rf"[0-9a-f]{{{oid_length}}}",
            pre04_integration_commit,
        ):
            raise TaskpackValidationError(
                f"approval PRE-04 integration commit must be a "
                f"{git_object_format} Git OID"
            )
        completed = subprocess.run(
            ["git", "cat-file", "-e", f"{pre04_integration_commit}^{{commit}}"],
            cwd=project_root,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )
        if completed.returncode != 0:
            raise TaskpackValidationError(
                "approval PRE-04 integration commit is not a commit "
                "in the target repository"
            )
        completed = subprocess.run(
            [
                "git",
                "merge-base",
                "--is-ancestor",
                pre04_integration_commit,
                release_source_commit,
            ],
            cwd=project_root,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )
        if completed.returncode != 0:
            raise TaskpackValidationError(
                "approval PRE-04 integration commit is not an ancestor "
                "of the preflight release source commit"
            )
    return {
        "approval_record": approval["record_path"],
        "approval_record_sha256": _sha256_file(record_path),
        "approval_decision": record["decision"],
        "runtime_release_id": release_id,
        "runtime_release_source_commit": release_source_commit,
        "pre04_integration_commit": pre04_integration_commit,
        "git_object_format": git_object_format,
    }


def _active_taskpack_blueprint_release(project_root):
    profile_path = project_root / ".agentteam" / "profile.json"
    if not profile_path.is_file():
        raise TaskpackValidationError(
            "project profile is required for runtime release approval binding"
        )
    profile = _read_json(profile_path)
    work_root = profile.get("work_root") if isinstance(profile, dict) else None
    if not _is_non_empty_string(work_root):
        raise TaskpackValidationError(
            "project profile work_root is required for runtime release approval binding"
        )
    from .release_manager import read_active_release, release_manifest

    active = read_active_release(work_root)
    release_id = active.get("release_id")
    if not _is_non_empty_string(release_id):
        raise TaskpackValidationError("an active runtime release is required")
    manifest = release_manifest(work_root, release_id)
    if not isinstance(manifest, dict) or not manifest:
        raise TaskpackValidationError(
            f"active runtime release manifest is missing: {release_id}"
        )
    return {
        "release_id": release_id,
        "source_commit": (
            manifest.get("source_commit")
            or manifest.get("source_git_commit")
            or active.get("source_commit")
            or active.get("source_git_commit")
        ),
    }


def _generate_taskpack_blueprint(
    blueprint,
    *,
    project_root,
    blueprint_relative_path,
    taskpack_dir,
    context,
    freeze_eligible,
    approval_diagnostics,
):
    taskpack_dir.mkdir(parents=True, exist_ok=False)
    taskpack_declaration = blueprint["taskpack"]
    taskpack_id = taskpack_declaration["taskpack_id"]
    taskpack = {
        "taskpack_schema_version": TASKPACK_SCHEMA_VERSION,
        "taskpack_id": taskpack_id,
        "status": "draft",
        "semantic_contract_version": TASKPACK_SEMANTIC_CONTRACT_VERSION,
        "authoring_mode": "blueprint_materialized",
        "project_root": str(project_root),
        "goal": taskpack_declaration["goal"],
        "original_goal": taskpack_declaration.get(
            "original_goal",
            taskpack_declaration["goal"],
        ),
        "goal_kind": taskpack_declaration["goal_kind"],
        "risk_target": taskpack_declaration["overall_risk"],
        "context": dict(context),
        "runtime": {
            "default_backend": "codex",
            "codex": {},
        },
        "policy": dict(blueprint["policy"]),
        "files": {
            "agent_pool": "agent_pool.json",
            "backlog": "backlog.json",
            "verification": "verification.json",
        },
    }
    for field_name in (
        "milestone",
        "integration_policy",
        "execution_mode",
    ):
        if field_name in taskpack_declaration:
            taskpack[field_name] = taskpack_declaration[field_name]
    if "decision_contract" in blueprint:
        taskpack["decision_contract"] = copy.deepcopy(
            blueprint["decision_contract"]
        )
    if "post_backlog_gates" in blueprint:
        gates, authority_snapshot_files = (
            _snapshot_blueprint_controller_authority(
                blueprint["post_backlog_gates"],
                taskpack_dir=taskpack_dir,
                resolutions=context.get(
                    "materialized_authority_bindings",
                    [],
                ),
            )
        )
        taskpack["post_backlog_gates"] = gates
        if authority_snapshot_files:
            taskpack["files"]["controller_authority"] = (
                authority_snapshot_files
            )
        if context.get("materialized_authority_bindings"):
            context["materialized_authority_bindings_sha256"] = (
                _sha256_json(
                    context["materialized_authority_bindings"]
                )
            )
            taskpack["context"][
                "materialized_authority_bindings_sha256"
            ] = context["materialized_authority_bindings_sha256"]

    role_runtime_profiles = {}
    agents = []
    for declared_agent in blueprint["agents"]:
        role = declared_agent["role"]
        runtime_profile = dict(declared_agent["runtime_profile"])
        existing_profile = role_runtime_profiles.get(role)
        if existing_profile is not None and existing_profile != runtime_profile:
            raise TaskpackValidationError(
                f"agents for role {role} must use one runtime_profile"
            )
        role_runtime_profiles[role] = runtime_profile
        agents.append(
            {
                "agent_id": declared_agent["agent_id"],
                "role": role,
                "status": "idle",
                "inbox_path": f"mailboxes/{declared_agent['agent_id']}/inbox.jsonl",
                "outbox_path": f"mailboxes/{declared_agent['agent_id']}/outbox.jsonl",
            }
        )
    model_routing_policy = _blueprint_model_routing_policy(
        role_runtime_profiles
    )
    agent_pool = {
        "scheduler_agent_id": "agent-scheduler",
        "role_runtime_profiles": role_runtime_profiles,
        "agents": agents,
    }
    if model_routing_policy is not None:
        agent_pool["model_routing_policy"] = model_routing_policy

    items = []
    for blueprint_task in blueprint["tasks"]:
        item = {key: value for key, value in blueprint_task.items()}
        item["input_artifacts"] = list(blueprint_task["input_artifacts"])
        if blueprint_relative_path not in item["input_artifacts"]:
            item["input_artifacts"].append(blueprint_relative_path)
        items.append(item)
    backlog = {
        "backlog_id": f"BL-{taskpack_id}",
        "items": items,
    }
    for field in ("task_graph_schema_version", "requirement_delivery"):
        if field in blueprint:
            backlog[field] = copy.deepcopy(blueprint[field])
    verification = copy.deepcopy(blueprint["verification"])
    if "task_delta" in verification or "final_candidate" in verification:
        verification["verification_schema_version"] = (
            TASKPACK_PHASED_VERIFICATION_SCHEMA_VERSION
        )
    else:
        verification["verification_schema_version"] = (
            TASKPACK_VERIFICATION_SCHEMA_VERSION
        )
        verification["command"] = list(verification["command"])
        verification["success_criteria"] = list(
            verification.get(
                "success_criteria",
                [
                    "verification command exits with code 0",
                    "runtime validation accepts changed files inside declared write_scope",
                ],
            )
        )
    if "semantic_authority" in blueprint:
        taskpack["semantic_authority"] = copy.deepcopy(
            blueprint["semantic_authority"]
        )

    _write_json(taskpack_dir / "taskpack.yaml", taskpack)
    _write_json(taskpack_dir / "agent_pool.json", agent_pool)
    _write_json(taskpack_dir / "backlog.json", backlog)
    _write_json(taskpack_dir / "verification.json", verification)
    (taskpack_dir / "README.md").write_text(
        _render_readme(taskpack, backlog, verification),
        encoding="utf-8",
    )
    validation = validate_taskpack(taskpack_dir)

    artifact_digests = {
        relative_path.as_posix(): _sha256_file(source_path)
        for relative_path, source_path in (
            _build_taskpack_artifact_inventory(taskpack_dir)
        )
    }
    dependency_edges = [
        {
            "task_id": task["task_id"],
            "depends_on": dependency,
        }
        for task in blueprint["tasks"]
        for dependency in task["depends_on"]
    ]
    manifest = {
        "manifest_schema_version": "taskpack_blueprint_materialization.v1",
        "taskpack_id": taskpack_id,
        "blueprint_sha256": context["blueprint_sha256"],
        "source_plan_sha256": context["source_plan_sha256"],
        "artifact_digests": artifact_digests,
        "task_ids": [task["task_id"] for task in blueprint["tasks"]],
        "task_count": len(blueprint["tasks"]),
        "dependency_edges": dependency_edges,
        "dependency_edge_count": len(dependency_edges),
        "validation_status": validation["status"],
        "freeze_eligible": bool(freeze_eligible),
        "approval_diagnostics": list(approval_diagnostics),
    }
    if "decision_contract" in blueprint:
        manifest["root_decision_id"] = blueprint["decision_contract"][
            "root_decision_id"
        ]
        manifest["decision_contract_sha256"] = context[
            "decision_contract_sha256"
        ]
    if context.get("materialized_authority_bindings"):
        manifest["materialized_authority_bindings"] = context[
            "materialized_authority_bindings"
        ]
        manifest["materialized_authority_bindings_sha256"] = context[
            "materialized_authority_bindings_sha256"
        ]
    if context.get("materialized_registry_bindings"):
        manifest["materialized_registry_bindings"] = context[
            "materialized_registry_bindings"
        ]
        manifest["materialized_registry_bindings_sha256"] = context[
            "materialized_registry_bindings_sha256"
        ]
    return manifest


def _blueprint_model_routing_policy(role_runtime_profiles):
    codex_profiles = [
        profile
        for profile in role_runtime_profiles.values()
        if profile.get("adapter") == "codex"
    ]
    if not codex_profiles:
        return None
    for profile in codex_profiles:
        if profile.get("reasoning_profile") and not profile.get("model"):
            raise TaskpackValidationError(
                "blueprint Codex reasoning_profile requires an explicit model"
            )
    explicit_model = [bool(profile.get("model")) for profile in codex_profiles]
    if any(explicit_model) and not all(explicit_model):
        raise TaskpackValidationError(
            "blueprint Codex roles must all use explicit models or all use "
            "adaptive model routing"
        )
    if all(explicit_model):
        return None
    return default_model_routing_policy()


def _git_output(project_root, *arguments):
    completed = subprocess.run(
        ["git", *arguments],
        cwd=project_root,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        detail = completed.stderr.strip() or completed.stdout.strip()
        raise TaskpackValidationError(
            f"git {' '.join(arguments)} failed: {detail or 'unknown error'}"
        )
    value = completed.stdout.strip()
    if not value:
        raise TaskpackValidationError(
            f"git {' '.join(arguments)} returned an empty value"
        )
    return value


def _require_git_tracked_path(project_root, relative_path, field_name):
    completed = subprocess.run(
        ["git", "ls-files", "--error-unmatch", "--", relative_path],
        cwd=project_root,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        raise TaskpackValidationError(
            f"{field_name} must be a tracked repository path: {relative_path}"
        )


def _require_blueprint_authority_matches_head(
    project_root,
    blueprint,
    blueprint_relative_path,
):
    paths = [
        ("blueprint_path", blueprint_relative_path),
        ("source_plan", blueprint["source_plan"]),
        ("approval.schema_path", blueprint["approval"]["schema_path"]),
        ("approval.record_path", blueprint["approval"]["record_path"]),
    ]
    if blueprint.get("research_authority"):
        paths.append(("research_authority", blueprint["research_authority"]))
    for schema_path in blueprint.get("schema_inventory", []):
        paths.append(("schema_inventory", schema_path))
    for gate in blueprint.get("post_backlog_gates", []):
        for field_name in (
            "evidence_schema",
            "operator_authorization_schema",
            "operator_approval_schema",
        ):
            relative_path = gate.get(field_name)
            if relative_path and (project_root / relative_path).is_file():
                paths.append(
                    (f"{gate['gate_id']}.{field_name}", relative_path)
                )
    seen_paths = set()
    for field_name, relative_path in paths:
        if relative_path in seen_paths:
            continue
        seen_paths.add(relative_path)
        _require_git_tracked_path(project_root, relative_path, field_name)
        committed = subprocess.run(
            ["git", "cat-file", "-e", f"HEAD:{relative_path}"],
            cwd=project_root,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )
        differs = subprocess.run(
            ["git", "diff", "--quiet", "HEAD", "--", relative_path],
            cwd=project_root,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )
        if committed.returncode != 0 or differs.returncode != 0:
            raise TaskpackValidationError(
                f"{field_name} must match the committed HEAD bytes: {relative_path}"
            )


def _sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _sha256_json(value):
    payload = json.dumps(
        value,
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def derive_semantic_task_from_skeleton(skeleton_taskpack_dir):
    skeleton_taskpack_dir = Path(skeleton_taskpack_dir).resolve()
    loaded = load_taskpack(skeleton_taskpack_dir)
    _require_semantic_skeleton(loaded)
    return _derive_semantic_task_from_loaded_skeleton(loaded)


def auto_materialize_semantic_taskpack(
    skeleton_taskpack_dir,
    output_root,
    taskpack_id=None,
):
    skeleton_taskpack_dir = Path(skeleton_taskpack_dir).resolve()
    semantic_task = derive_semantic_task_from_skeleton(skeleton_taskpack_dir)
    materialized = materialize_semantic_taskpack(
        skeleton_taskpack_dir,
        output_root=output_root,
        semantic_task=semantic_task,
        taskpack_id=taskpack_id,
    )
    taskpack_dir = Path(materialized["taskpack_dir"])
    loaded = load_taskpack(taskpack_dir)
    taskpack = loaded["taskpack"]
    backlog = loaded["backlog"]
    verification = loaded["verification"]

    taskpack["semantic_completion"] = {
        "completion_schema_version": "taskpack_semantic_completion.v1",
        "authority": "automatic_deterministic",
        "operator_semantic_json_required": False,
        "source": "deterministic_skeleton_context_refs",
        "semantic_task_fields": sorted(semantic_task),
    }
    if _is_agentteam_target_project(taskpack.get("project_root")):
        policy = taskpack.get("policy") if isinstance(taskpack.get("policy"), dict) else {}
        policy["allow_merge"] = False
        policy["operator_review_required"] = True
        policy["merge_requires_verified_integration"] = True
        policy["source_control_restrictions"] = [
            "no_merge",
            "no_push",
            "no_release_activation",
        ]
        taskpack["policy"] = policy

    items = backlog.get("items") if isinstance(backlog, dict) else []
    if isinstance(items, list) and items and isinstance(items[0], dict):
        materialization = items[0].get("semantic_materialization")
        if not isinstance(materialization, dict):
            materialization = {}
        materialization["completion_authority"] = "automatic_deterministic"
        materialization["operator_semantic_json_required"] = False
        items[0]["semantic_materialization"] = materialization

    files = taskpack.get("files") if isinstance(taskpack.get("files"), dict) else {}
    backlog_path = _resolve_companion_artifact_path(
        taskpack_dir,
        files.get("backlog", "backlog.json"),
        "files.backlog",
    )
    _write_json(taskpack_dir / "taskpack.yaml", taskpack)
    _write_json(backlog_path, backlog)
    (taskpack_dir / "README.md").write_text(_render_readme(taskpack, backlog, verification), encoding="utf-8")
    validation = validate_taskpack(taskpack_dir)
    materialized["validation"] = validation
    materialized["semantic_task"] = semantic_task
    return materialized


def materialize_deterministic_taskpack_skeleton(
    skeleton_taskpack_dir,
    output_root,
    taskpack_id=None,
):
    return auto_materialize_semantic_taskpack(
        skeleton_taskpack_dir,
        output_root=output_root,
        taskpack_id=taskpack_id,
    )


def load_taskpack(taskpack_dir):
    taskpack_dir = Path(taskpack_dir).resolve()
    taskpack = _read_json(taskpack_dir / "taskpack.yaml")
    if not isinstance(taskpack, dict):
        raise TaskpackValidationError("taskpack must be an object")
    files = taskpack.get("files", {})
    if not isinstance(files, dict):
        raise TaskpackValidationError("taskpack files must be an object")
    return {
        "taskpack_dir": str(taskpack_dir),
        "taskpack": taskpack,
        "agent_pool": _read_json(
            _resolve_companion_artifact_path(
                taskpack_dir, files.get("agent_pool", "agent_pool.json"), "files.agent_pool"
            )
        ),
        "backlog": _read_json(
            _resolve_companion_artifact_path(taskpack_dir, files.get("backlog", "backlog.json"), "files.backlog")
        ),
        "verification": _read_json(
            _resolve_companion_artifact_path(
                taskpack_dir, files.get("verification", "verification.json"), "files.verification"
            )
        ),
    }


def validate_taskpack(taskpack_dir):
    try:
        loaded = load_taskpack(taskpack_dir)
    except FileNotFoundError as exc:
        missing_path = Path(exc.filename).name if exc.filename else "taskpack artifact"
        raise TaskpackValidationError(f"missing taskpack artifact: {missing_path}") from exc

    errors = []
    taskpack = loaded["taskpack"]
    agent_pool = loaded["agent_pool"]
    backlog = loaded["backlog"]
    verification = loaded["verification"]
    project_root_value = taskpack.get("project_root")
    project_root = None
    taskpack_id = None

    if taskpack.get("taskpack_schema_version") != TASKPACK_SCHEMA_VERSION:
        errors.append("taskpack_schema_version must be taskpack.v1")
    try:
        taskpack_id = _validate_existing_taskpack_id(taskpack.get("taskpack_id"))
    except TaskpackValidationError as exc:
        errors.append(str(exc))
    if not isinstance(project_root_value, str) or not project_root_value:
        errors.append("project_root must be a non-empty string")
    else:
        project_root = Path(project_root_value)
        if not project_root.exists():
            errors.append("project_root does not exist")
        elif not project_root.is_dir():
            errors.append("project_root must be a directory or git repository")
        elif not _is_git_repo(project_root):
            errors.append("project_root must be a git repository")
    if taskpack.get("status") not in {"draft", "frozen"}:
        errors.append("status must be draft or frozen")
    if not _is_non_empty_string(taskpack.get("goal")):
        errors.append("goal must be a non-empty string")
    semantic_contract = taskpack.get("semantic_contract_version")
    if semantic_contract is not None and semantic_contract != TASKPACK_SEMANTIC_CONTRACT_VERSION:
        errors.append("semantic_contract_version must be task_semantics.v1")
    semantic_contract_enabled = semantic_contract == TASKPACK_SEMANTIC_CONTRACT_VERSION
    if semantic_contract_enabled and not _is_non_empty_string(taskpack.get("original_goal")):
        errors.append("original_goal must be a non-empty string")
    effective_goal = taskpack.get("original_goal") or taskpack.get("goal") or ""
    classified_goal_kind = classify_goal_kind(effective_goal)
    goal_kind = taskpack.get("goal_kind")
    if semantic_contract_enabled:
        if goal_kind is None:
            goal_kind = classified_goal_kind
        elif not _is_non_empty_string(goal_kind):
            errors.append("goal_kind must be a non-empty string")
            goal_kind = classified_goal_kind
        elif goal_kind not in TASKPACK_GOAL_KINDS:
            errors.append(f"goal_kind must be one of: {', '.join(sorted(TASKPACK_GOAL_KINDS))}")
        elif classified_goal_kind != "implementation" and goal_kind != classified_goal_kind:
            errors.append(f"goal_kind must match original_goal classification: {classified_goal_kind}")
            goal_kind = classified_goal_kind
    try:
        _validate_taskpack_runtime_backend(taskpack.get("runtime"))
    except TaskpackValidationError as exc:
        errors.append(str(exc))

    declared_items = (
        backlog.get("items")
        if isinstance(backlog, dict)
        else None
    )
    if isinstance(declared_items, list):
        try:
            validate_work_units(declared_items)
        except ValueError as exc:
            errors.append(str(exc))
    decision_contract = taskpack.get("decision_contract")
    if decision_contract is not None:
        try:
            validate_taskpack_decision_contract(
                decision_contract,
                task_ids=[
                    item.get("task_id")
                    for item in (declared_items or [])
                    if isinstance(item, dict) and item.get("task_id")
                ],
            )
        except DecisionRuntimeError as exc:
            errors.append(str(exc))
    post_backlog_gates = taskpack.get("post_backlog_gates")
    controller_only = (
        taskpack.get("execution_mode") == "controller_only"
        and declared_items == []
        and isinstance(post_backlog_gates, list)
        and bool(post_backlog_gates)
    )
    if taskpack.get("execution_mode") == "controller_only":
        if not controller_only:
            errors.append(
                "controller-only taskpack requires an empty backlog and "
                "non-empty post_backlog_gates"
            )
        if taskpack.get("authoring_mode") != "blueprint_materialized":
            errors.append(
                "controller-only taskpack must be blueprint_materialized"
            )
        agents = (
            agent_pool.get("agents")
            if isinstance(agent_pool, dict)
            else None
        )
        if agents != []:
            errors.append(
                "controller-only taskpack must not declare model agents"
            )
        if isinstance(agent_pool, dict):
            for field_name in (
                "role_runtime_profiles",
                "role_prompt_contracts",
                "role_context_packages",
                "model_routing_policy",
            ):
                value = agent_pool.get(field_name)
                if value is not None and value != {}:
                    errors.append(
                        "controller-only taskpack must not declare "
                        + field_name
                    )
        release_context = (
            taskpack.get("context")
            if isinstance(taskpack.get("context"), dict)
            else {}
        )
        for field_name in (
            "runtime_release_id",
            "runtime_release_source_commit",
        ):
            if not _is_non_empty_string(release_context.get(field_name)):
                errors.append(
                    "controller-only taskpack requires context."
                    + field_name
                )
        for gate in (
            post_backlog_gates
            if isinstance(post_backlog_gates, list)
            else []
        ):
            try:
                from .experiment_gates import (
                    Phase2GateError,
                    resolve_gate_spec,
                )

                resolve_gate_spec(gate)
            except (ImportError, Phase2GateError) as exc:
                gate_id = (
                    gate.get("gate_id")
                    if isinstance(gate, dict)
                    else "<unknown>"
                )
                errors.append(
                    f"{gate_id} controller registry validation failed: {exc}"
                )
        try:
            from .experiment_gates import (
                Phase2GateError,
                validate_controller_gate_graph,
            )

            validate_controller_gate_graph(post_backlog_gates)
        except (ImportError, Phase2GateError) as exc:
            errors.append(
                f"controller gate graph validation failed: {exc}"
            )
    elif taskpack.get("execution_mode") not in {
        None,
        "model_workers",
        BENCHMARK_EXPERIMENT_EXECUTION_MODE,
    }:
        errors.append(
            "execution_mode must be model_workers, benchmark_experiment, "
            "or controller_only"
        )
    idle_agent_roles = _validate_agent_pool(
        agent_pool,
        errors,
        allow_empty=controller_only,
    )

    if not isinstance(backlog, dict):
        errors.append("backlog must be an object")
        items = []
    else:
        items = backlog.get("items", [])
        if not isinstance(items, list):
            errors.append("backlog.items must be a list")
            items = []
        elif not items and not controller_only:
            errors.append("backlog must contain at least one task")
    seen_task_ids = set()
    dependency_graph = {}
    expected_output_producers = {}
    has_optimization_code_item = False
    is_long_running_followup = (
        semantic_contract_enabled
        and goal_kind == "implementation"
        and _is_long_running_followup_goal(effective_goal)
    )
    is_broad_framework_goal = (
        semantic_contract_enabled
        and goal_kind == "implementation"
        and _is_broad_framework_goal(effective_goal)
    )
    semantic_authoring_required = bool(taskpack.get("semantic_authoring_required"))
    has_followup_quality_item = False
    has_broad_framework_quality_item = False
    repo_map_task_ids = _repo_map_task_ids(items)
    repo_map_handoff_paths = _repo_map_handoff_paths(items)
    for item in items:
        if not isinstance(item, dict):
            errors.append("backlog.items entries must be objects")
            continue
        task_id = item.get("task_id")
        if not isinstance(task_id, str) or not task_id:
            errors.append("task_id must be a non-empty string")
            task_id_label = "<unknown>"
        else:
            task_id_label = task_id
            if task_id in seen_task_ids:
                errors.append(f"duplicate task_id: {task_id}")
            seen_task_ids.add(task_id)
            dependency_graph.setdefault(task_id, [])
        required_role = item.get("required_role")
        if not _is_non_empty_string(item.get("objective")):
            errors.append(f"{task_id_label} objective must be a non-empty string")
        work_type = item.get("work_type")
        if semantic_contract_enabled and work_type is not None and not _is_non_empty_string(work_type):
            errors.append(f"{task_id_label} work_type must be a non-empty string")
        if semantic_contract_enabled and not _is_non_empty_string(item.get("goal_alignment")):
            errors.append(f"{task_id_label} goal_alignment must be a non-empty string")
        deliverables = item.get("required_deliverables")
        if semantic_contract_enabled and (not isinstance(deliverables, list) or not deliverables):
            errors.append(f"{task_id_label} required_deliverables must be a non-empty list")
        elif semantic_contract_enabled and not all(_is_non_empty_string(deliverable) for deliverable in deliverables):
            errors.append(f"{task_id_label} required_deliverables entries must be non-empty strings")
        if semantic_contract_enabled and goal_kind == "optimization" and _is_optimization_code_item(item):
            has_optimization_code_item = True
            if not _optimization_item_preserves_goal_intent(item):
                errors.append(f"{task_id_label} optimization task must preserve optimization intent")
            if not _optimization_item_preserves_decomposition_intent(item):
                errors.append(
                    f"{task_id_label} optimization task must include "
                    "baseline/profile/candidate/metric decomposition intent"
                )
            missing = _missing_optimization_deliverables(deliverables)
            if missing:
                errors.append(
                    f"{task_id_label} optimization required_deliverables missing: {', '.join(missing)}"
                )
        if semantic_contract_enabled and is_long_running_followup and _is_followup_code_item(item):
            has_followup_quality_item = True
            if not _followup_objective_uses_previous_evidence(item):
                errors.append(f"{task_id_label} long-running follow-up task must tie objective to previous evidence")
            if not _followup_objective_names_concrete_previous_evidence(item):
                errors.append(
                    f"{task_id_label} long-running follow-up task must tie objective "
                    "to concrete previous evidence"
                )
            if not _followup_objective_has_measurable_next_step(item):
                errors.append(
                    f"{task_id_label} long-running follow-up task must define "
                    "a measurable next-step implementation objective"
                )
            missing = _missing_followup_deliverables(deliverables)
            if missing:
                errors.append(
                    f"{task_id_label} long-running follow-up required_deliverables missing: "
                    f"{', '.join(missing)}"
                )
        if semantic_contract_enabled and is_broad_framework_goal and _is_broad_framework_code_item(item):
            has_broad_framework_quality_item = True
            missing = _missing_broad_framework_deliverables(deliverables)
            if missing:
                errors.append(
                    f"{task_id_label} broad framework required_deliverables missing: "
                    f"{', '.join(missing)}"
                )
        if not _is_non_empty_string(required_role):
            errors.append(f"{task_id_label} required_role must be a non-empty string")
        elif required_role not in idle_agent_roles:
            errors.append(f"{task_id_label} required_role has no idle agent: {required_role}")
        read_scope = item.get("read_scope")
        if not isinstance(read_scope, list) or not read_scope:
            errors.append(f"{task_id_label} read_scope must be a non-empty list")
        elif not all(isinstance(scope, str) for scope in read_scope):
            errors.append(f"{task_id_label} read_scope entries must be strings")
        task_delta_command = item.get("task_delta_verification_command")
        if task_delta_command is not None:
            _validate_verification_phase_command(
                task_delta_command,
                f"{task_id_label} task_delta_verification_command",
                taskpack.get("project_root"),
                errors,
                controller_only=controller_only,
            )
        if not _is_non_empty_string(item.get("backlog_status")):
            errors.append(f"{task_id_label} backlog_status must be a non-empty string")
        blockers = item.get("blockers")
        if not isinstance(blockers, list):
            errors.append(f"{task_id_label} blockers must be a list")
        elif not all(isinstance(blocker, str) for blocker in blockers):
            errors.append(f"{task_id_label} blockers entries must be strings")
        _validate_risk_target_repo_map_routing(
            item,
            task_id_label,
            goal_kind=goal_kind,
            repo_map_task_ids=repo_map_task_ids,
            repo_map_handoff_paths=repo_map_handoff_paths,
            semantic_contract_enabled=semantic_contract_enabled,
            errors=errors,
        )
        _validate_optional_artifact_paths(
            item.get("input_artifacts"),
            f"{task_id_label} input_artifacts",
            errors,
        )
        _validate_optional_artifact_paths(
            item.get("expected_output_artifacts"),
            f"{task_id_label} expected_output_artifacts",
            errors,
            allow_whitespace=False,
        )
        _validate_expected_output_artifact_files(
            item.get("expected_output_artifacts"),
            task_id_label,
            project_root,
            errors,
        )
        expected_output_artifacts = item.get("expected_output_artifacts")
        if isinstance(expected_output_artifacts, list):
            for artifact_path in expected_output_artifacts:
                if isinstance(artifact_path, str) and artifact_path:
                    expected_output_producers.setdefault(artifact_path, []).append(
                        task_id_label
                    )
        write_scope = item.get("write_scope", [])
        benchmark_repository_scope = (
            taskpack.get("execution_mode")
            == BENCHMARK_EXPERIMENT_EXECUTION_MODE
        )
        if not isinstance(write_scope, list) or not write_scope:
            errors.append(f"{task_id_label} write_scope must be a non-empty list")
        else:
            for scope in write_scope:
                if not isinstance(scope, str):
                    errors.append(f"{task_id_label} write_scope entries must be strings")
                    continue
                if scope == BENCHMARK_REPOSITORY_WRITE_SCOPE:
                    if not benchmark_repository_scope:
                        errors.append(
                            f"{task_id_label} benchmark repository write scope "
                            "requires benchmark_experiment execution mode"
                        )
                    continue
                if scope in {"", "*", "**", "/"}:
                    errors.append("write_scope must not include repository root")
                    continue
                scope_path = Path(scope)
                if scope_path.is_absolute():
                    errors.append(f"{task_id_label} write_scope must be repository-relative: {scope}")
                elif _write_scope_is_repository_root(scope_path):
                    errors.append("write_scope must not include repository root")
                elif _write_scope_is_root_wide_glob(scope_path):
                    errors.append(f"{task_id_label} write_scope must not include repository-wide glob: {scope}")
                elif _write_scope_has_root_prefix_wildcard(scope_path):
                    errors.append(f"{task_id_label} write_scope must not use root-prefix wildcard: {scope}")
                elif _write_scope_escapes_repository(scope_path):
                    errors.append(f"{task_id_label} write_scope must stay inside repository: {scope}")
        depends_on = item.get("depends_on", [])
        if not isinstance(depends_on, list):
            errors.append(f"{task_id_label} depends_on must be a list")
        else:
            for dependency in depends_on:
                if not isinstance(dependency, str):
                    errors.append(f"{task_id_label} depends_on entries must be strings")
                    continue
                if dependency == task_id:
                    errors.append(f"{task_id_label} must not depend on itself")
                if task_id in dependency_graph:
                    dependency_graph[task_id].append(dependency)

    for artifact_path, producers in expected_output_producers.items():
        if len(producers) > 1:
            errors.append(
                "expected_output_artifacts must have one producer: "
                f"{artifact_path} declared by {', '.join(producers)}"
            )

    _validate_dependency_graph(dependency_graph, seen_task_ids, errors)
    _validate_semantic_authority_contract(
        taskpack.get("semantic_authority"),
        items,
        errors,
        required=(
            isinstance(verification, dict)
            and verification.get("verification_schema_version")
            == TASKPACK_PHASED_VERIFICATION_SCHEMA_VERSION
        ),
    )
    _validate_taskpack_task_graph(backlog, taskpack, errors)
    review_mode = _taskpack_independent_review_mode(taskpack, errors)
    _validate_independent_review_tasks(items, errors, review_mode=review_mode)
    if semantic_contract_enabled and goal_kind == "optimization" and not has_optimization_code_item:
        errors.append(
            "optimization taskpack requires at least one ready code-facing backlog item "
            "with work_type code_implementation or code_investigation and non-document write_scope"
        )
    if (
        semantic_contract_enabled
        and is_long_running_followup
        and not semantic_authoring_required
        and not _goal_requests_documentation(effective_goal)
        and not has_followup_quality_item
    ):
        errors.append(
            "long-running follow-up taskpack requires at least one ready code-facing backlog item "
            "unless the operator asked for documentation"
        )
    if (
        semantic_contract_enabled
        and is_broad_framework_goal
        and not semantic_authoring_required
        and not _goal_requests_documentation(effective_goal)
        and not has_broad_framework_quality_item
    ):
        errors.append(
            "broad framework taskpack requires at least one ready code-facing backlog item "
            "unless the operator asked for documentation"
        )

    _validate_taskpack_verification_contract(
        verification,
        taskpack.get("project_root"),
        errors,
        controller_only=controller_only,
    )

    if errors:
        raise TaskpackValidationError("; ".join(errors))
    return {"status": "accepted", "taskpack_id": taskpack_id, "errors": []}


def _validate_taskpack_verification_contract(
    verification,
    project_root,
    errors,
    *,
    controller_only=False,
):
    if not isinstance(verification, dict):
        errors.append("verification must be an object")
        return
    schema_version = verification.get(
        "verification_schema_version",
        TASKPACK_VERIFICATION_SCHEMA_VERSION,
    )
    if schema_version == TASKPACK_PHASED_VERIFICATION_SCHEMA_VERSION:
        if "command" in verification:
            errors.append(
                "verification.command is not allowed with taskpack_verification.v2"
            )
        for phase in ("task_delta", "final_candidate"):
            phase_contract = verification.get(phase)
            if not isinstance(phase_contract, dict):
                errors.append(f"verification.{phase} must be an object")
                continue
            _validate_verification_phase_command(
                phase_contract.get("command"),
                f"verification.{phase}.command",
                project_root,
                errors,
                controller_only=controller_only,
            )
            criteria = phase_contract.get("success_criteria")
            if criteria is not None and (
                not isinstance(criteria, list)
                or not criteria
                or not all(_is_non_empty_string(item) for item in criteria)
            ):
                errors.append(
                    f"verification.{phase}.success_criteria must be a non-empty string array"
                )
        return
    if schema_version != TASKPACK_VERIFICATION_SCHEMA_VERSION:
        errors.append(
            "verification_schema_version must be taskpack_verification.v1 or taskpack_verification.v2"
        )
        return
    _validate_verification_phase_command(
        verification.get("command"),
        "verification.command",
        project_root,
        errors,
        controller_only=controller_only,
    )


def _validate_verification_phase_command(
    command,
    field_name,
    project_root,
    errors,
    *,
    controller_only=False,
):
    if (
        not isinstance(command, list)
        or not command
        or not all(_is_non_empty_string(part) for part in command)
    ):
        errors.append(f"{field_name} must be a non-empty string array")
        return
    if not (
        _verification_command_allowed(command[0], project_root)
        or (
            controller_only
            and _controller_verification_command_allowed(command)
        )
    ):
        errors.append(f"verification command is not allowed: {command[0]}")
    elif controller_only and not _controller_verification_command_allowed(
        command
    ):
        errors.append(
            "controller-only verification command must use "
            "python -m unittest discover"
        )


def _validate_taskpack_task_graph(backlog, taskpack, errors):
    if not isinstance(backlog, dict):
        return
    version = backlog.get("task_graph_schema_version", "task_graph.v1")
    if version not in ("task_graph.v1", TASKPACK_TASK_GRAPH_SCHEMA_VERSION):
        errors.append("backlog.task_graph_schema_version must be task_graph.v1 or task_graph.v2")
        return
    if version != TASKPACK_TASK_GRAPH_SCHEMA_VERSION:
        if "requirement_delivery" in backlog:
            errors.append("backlog.requirement_delivery requires task_graph.v2")
        return
    if "requirement_delivery" not in backlog:
        errors.append("task_graph.v2 requires backlog.requirement_delivery (use [] for a partial plan)")
    authority = taskpack.get("semantic_authority")
    if not isinstance(authority, dict):
        errors.append("task_graph.v2 requires taskpack.semantic_authority")
        return
    if not isinstance(backlog.get("items"), list):
        return
    if errors:
        return
    try:
        TaskGraph(backlog, contract=task_graph_contract(backlog, taskpack))
    except TaskGraphError as exc:
        errors.append(str(exc))


def _validate_semantic_authority_contract(authority, items, errors, *, required):
    if authority is None:
        if required:
            errors.append(
                "taskpack_verification.v2 requires taskpack.semantic_authority"
            )
        return
    if not isinstance(authority, dict):
        errors.append("semantic_authority must be an object")
        return
    if authority.get("schema_version") != TASKPACK_SEMANTIC_AUTHORITY_SCHEMA_VERSION:
        errors.append(
            "semantic_authority.schema_version must be taskpack_semantic_authority.v1"
        )
    requirements = authority.get("requirements")
    if not isinstance(requirements, list) or not requirements:
        errors.append("semantic_authority.requirements must be a non-empty list")
        requirements = []
    requirement_ids = set()
    for index, requirement in enumerate(requirements):
        label = f"semantic_authority.requirements[{index}]"
        if not isinstance(requirement, dict):
            errors.append(f"{label} must be an object")
            continue
        requirement_id = requirement.get("requirement_id")
        if not _is_non_empty_string(requirement_id):
            errors.append(f"{label}.requirement_id must be a non-empty string")
        elif requirement_id in requirement_ids:
            errors.append(f"duplicate semantic requirement_id: {requirement_id}")
        else:
            requirement_ids.add(requirement_id)
        if not _is_non_empty_string(requirement.get("statement")):
            errors.append(f"{label}.statement must be a non-empty string")
        source_refs = requirement.get("source_refs")
        if (
            not isinstance(source_refs, list)
            or not source_refs
            or not all(_is_non_empty_string(ref) for ref in source_refs)
        ):
            errors.append(f"{label}.source_refs must be a non-empty string array")

    gaps = authority.get("semantic_gaps", [])
    if not isinstance(gaps, list):
        errors.append("semantic_authority.semantic_gaps must be a list")
        gaps = []
    gap_ids = set()
    for index, gap in enumerate(gaps):
        label = f"semantic_authority.semantic_gaps[{index}]"
        if not isinstance(gap, dict):
            errors.append(f"{label} must be an object")
            continue
        gap_id = gap.get("gap_id")
        if not _is_non_empty_string(gap_id):
            errors.append(f"{label}.gap_id must be a non-empty string")
        elif gap_id in gap_ids:
            errors.append(f"duplicate semantic gap_id: {gap_id}")
        else:
            gap_ids.add(gap_id)
        if not _is_non_empty_string(gap.get("statement")):
            errors.append(f"{label}.statement must be a non-empty string")
        status = gap.get("status")
        if status not in {"open", "resolved"}:
            errors.append(f"{label}.status must be open or resolved")
        evidence = gap.get("resolution_evidence", [])
        if not isinstance(evidence, list) or not all(
            _is_non_empty_string(ref) for ref in evidence
        ):
            errors.append(f"{label}.resolution_evidence must be a string array")
        if status == "resolved":
            if not evidence:
                errors.append(
                    f"{label} resolved semantic gap requires resolution_evidence"
                )
            if gap.get("resolved_by_role") not in {
                "semantic_architecture_agent",
                "operator",
            }:
                errors.append(
                    f"{label}.resolved_by_role must be semantic_architecture_agent or operator"
                )
        elif gap.get("resolved_by_role") is not None:
            errors.append(f"{label} open semantic gap cannot declare resolved_by_role")

    for item in items:
        if not isinstance(item, dict):
            continue
        task_id = item.get("task_id") or "<unknown>"
        bound_requirements = item.get("requirement_ids")
        if not isinstance(bound_requirements, list) or not bound_requirements:
            errors.append(f"{task_id} requirement_ids must be a non-empty list")
            bound_requirements = []
        for requirement_id in bound_requirements:
            if not _is_non_empty_string(requirement_id) or requirement_id not in requirement_ids:
                errors.append(
                    f"{task_id} references unknown requirement_id: {requirement_id}"
                )
        criteria = item.get("acceptance_criteria")
        bindings = item.get("acceptance_bindings")
        if not isinstance(criteria, list) or not criteria or not all(_is_non_empty_string(value) for value in criteria):
            errors.append(f"{task_id} acceptance_criteria must be a non-empty list of strings")
            criteria = []
        if not isinstance(bindings, list) or not bindings:
            errors.append(f"{task_id} acceptance_bindings must be a non-empty list")
            bindings = []
        bound_criteria = set()
        for index, binding in enumerate(bindings):
            label = f"{task_id} acceptance_bindings[{index}]"
            if not isinstance(binding, dict):
                errors.append(f"{label} must be an object")
                continue
            criterion = binding.get("criterion")
            if not _is_non_empty_string(criterion) or criterion not in criteria:
                errors.append(f"{label}.criterion must match acceptance_criteria")
            else:
                bound_criteria.add(criterion)
            refs = binding.get("requirement_ids")
            if not isinstance(refs, list) or not refs:
                errors.append(f"{label}.requirement_ids must be a non-empty list")
                continue
            for requirement_id in refs:
                if not _is_non_empty_string(requirement_id) or requirement_id not in requirement_ids:
                    errors.append(
                        f"{label} references unknown requirement_id: {requirement_id}"
                    )
        for criterion in criteria:
            if criterion not in bound_criteria:
                errors.append(
                    f"{task_id} acceptance criterion lacks requirement binding: {criterion}"
                )


def _validate_semantic_authority_for_freeze(loaded):
    taskpack = loaded.get("taskpack") if isinstance(loaded, dict) else None
    authority = (
        taskpack.get("semantic_authority")
        if isinstance(taskpack, dict)
        else None
    )
    if not isinstance(authority, dict):
        return
    open_gaps = [
        gap.get("gap_id")
        for gap in authority.get("semantic_gaps", [])
        if isinstance(gap, dict) and gap.get("status") == "open"
    ]
    if not open_gaps:
        return
    backlog = loaded.get("backlog") if isinstance(loaded, dict) else None
    items = backlog.get("items", []) if isinstance(backlog, dict) else []
    non_semantic_tasks = [
        item.get("task_id") or "<unknown>"
        for item in items
        if isinstance(item, dict)
        and item.get("required_role") != "semantic_architecture_agent"
    ]
    if non_semantic_tasks:
        raise TaskpackValidationError(
            "cannot freeze implementation tasks with open semantic gaps: "
            + ", ".join(sorted(str(gap_id) for gap_id in open_gaps))
        )


def _taskpack_independent_review_mode(taskpack, errors):
    policy = taskpack.get("policy")
    if not isinstance(policy, dict):
        return "task"
    mode = policy.get("independent_review_mode")
    if mode is None:
        return "task"
    if mode not in INDEPENDENT_REVIEW_MODES:
        errors.append(
            "policy.independent_review_mode must be task or milestone"
        )
        return "task"
    return mode


def _validate_independent_review_tasks(items, errors, *, review_mode="task"):
    """Validate legacy task review or one aggregate review per milestone."""
    by_id = {
        item.get("task_id"): item
        for item in items
        if isinstance(item, dict) and isinstance(item.get("task_id"), str)
    }
    review_items = []
    for item in by_id.values():
        role = item.get("required_role")
        work_type = item.get("work_type")
        if role not in REVIEWER_ROLE_ALIASES and work_type not in REVIEW_WORK_TYPES:
            continue
        review_items.append(item)
        if role != CANONICAL_REVIEWER_ROLE:
            errors.append(
                f"{item['task_id']} independent reviewer must use canonical role reviewer"
            )
        implementation_dependencies = [
            dependency_id
            for dependency_id in item.get("depends_on", [])
            if by_id.get(dependency_id, {}).get("required_role")
            in {"implementation_worker", "repair_worker"}
        ]
        if review_mode == "task":
            if item.get("review_scope") not in (None, "task"):
                errors.append(
                    f"{item['task_id']} task reviewer review_scope must be task"
                )
            if len(implementation_dependencies) != 1:
                errors.append(
                    f"{item['task_id']} independent reviewer must depend on exactly "
                    "one implementation_worker or repair_worker task"
                )
        else:
            _validate_milestone_review_dependencies(
                item,
                by_id,
                implementation_dependencies,
                errors,
            )
        if work_type not in REVIEW_WORK_TYPES:
            errors.append(
                f"{item['task_id']} reviewer work_type must be semantic_review or code_review"
            )
        if item.get("backlog_status") != "ready":
            errors.append(f"{item['task_id']} independent reviewer must be ready")
        if item.get("blockers") != []:
            errors.append(
                f"{item['task_id']} independent reviewer must use depends_on instead of blockers"
            )
        if item.get("expected_output_artifacts") not in (None, []):
            errors.append(
                f"{item['task_id']} independent reviewer output is controller-persisted; "
                "expected_output_artifacts must be empty"
            )

    if review_mode == "milestone":
        reviewers_by_milestone = {}
        for item in review_items:
            reviewers_by_milestone.setdefault(item.get("milestone_id"), []).append(
                item["task_id"]
            )
        for milestone_id, reviewer_ids in reviewers_by_milestone.items():
            if len(reviewer_ids) > 1:
                errors.append(
                    f"milestone {milestone_id or '<missing>'} must have at most one "
                    "independent reviewer: {', '.join(sorted(reviewer_ids))}"
                )


def _validate_milestone_review_dependencies(
    review_item,
    by_id,
    implementation_dependencies,
    errors,
):
    task_id = review_item["task_id"]
    milestone_id = review_item.get("milestone_id")
    if not isinstance(milestone_id, str) or not milestone_id:
        errors.append(f"{task_id} milestone reviewer requires milestone_id")
        return
    if review_item.get("review_scope") != "milestone":
        errors.append(f"{task_id} milestone reviewer review_scope must be milestone")

    reviewed_items = [
        item
        for item in by_id.values()
        if item.get("milestone_id") == milestone_id
        and item.get("required_role") in {"implementation_worker", "repair_worker"}
        and not _task_transitively_depends_on(item, task_id, by_id)
    ]
    expected_dependencies = {item["task_id"] for item in reviewed_items}
    actual_dependencies = set(implementation_dependencies)
    declared_dependencies = set(review_item.get("depends_on", []))
    if not expected_dependencies:
        errors.append(
            f"{task_id} milestone reviewer requires at least one pre-review "
            "implementation task"
        )
    elif (
        actual_dependencies != expected_dependencies
        or declared_dependencies != expected_dependencies
    ):
        errors.append(
            f"{task_id} milestone reviewer must depend on every pre-review "
            f"implementation task in {milestone_id}"
        )
    if reviewed_items and not any(
        _effective_task_risk_target(item) in {"L2", "L3"}
        for item in reviewed_items
    ):
        errors.append(
            f"{task_id} milestone reviewer is not allowed for an L0/L1-only milestone"
        )


def _task_transitively_depends_on(item, target_task_id, by_id):
    pending = list(item.get("depends_on", []))
    visited = set()
    while pending:
        dependency_id = pending.pop()
        if dependency_id == target_task_id:
            return True
        if dependency_id in visited:
            continue
        visited.add(dependency_id)
        dependency = by_id.get(dependency_id)
        if isinstance(dependency, dict):
            pending.extend(dependency.get("depends_on", []))
    return False


def _validate_expected_output_artifact_files(
    artifacts,
    task_id_label,
    project_root,
    errors,
):
    if not isinstance(artifacts, list):
        return
    for artifact in artifacts:
        if not isinstance(artifact, str) or not artifact:
            continue
        path = Path(artifact)
        if path.is_absolute() or _write_scope_escapes_repository(path):
            continue
        if artifact.endswith("/") or (
            project_root is not None and (project_root / path).is_dir()
        ):
            errors.append(
                f"{task_id_label} expected_output_artifacts must reference files, "
                f"not directories: {artifact}"
            )


def _verification_command_allowed(executable, project_root):
    if executable in {"python3", "python", "/bin/bash", "bash", "make"}:
        return True
    if not project_root:
        return False
    project_root_path = Path(os.path.abspath(project_root))
    executable_path = Path(executable)
    if not executable_path.is_absolute():
        executable_path = project_root_path / executable_path
    try:
        relative = Path(os.path.abspath(executable_path)).relative_to(project_root_path)
    except ValueError:
        return False
    return relative.as_posix() in {".venv/bin/python", "venv/bin/python"} and executable_path.is_file()


def _controller_verification_command_allowed(command):
    if not isinstance(command, list) or len(command) < 4:
        return False
    python_index = 0
    if command[0] == "env":
        if len(command) < 6 or not _controller_pythonpath_allowed(
            command[1]
        ):
            return False
        python_index = 2
    executable = Path(command[python_index]).name
    if not (
        executable in {"python", "python3"}
        or (
            executable.startswith("python3.")
            and all(
                part.isdigit()
                for part in executable.removeprefix("python").split(".")
            )
        )
    ):
        return False
    return (
        command[python_index + 1 : python_index + 3]
        == ["-m", "unittest"]
        and command[python_index + 3] == "discover"
        and "-c" not in command[python_index + 1 :]
    )


def _controller_pythonpath_allowed(assignment):
    prefix = "PYTHONPATH="
    if not isinstance(assignment, str) or not assignment.startswith(prefix):
        return False
    value = assignment[len(prefix) :]
    path = Path(value)
    return bool(value) and not (
        path.is_absolute()
        or value in {".", ".."}
        or ".." in path.parts
        or os.pathsep in value
    )


def _normalize_taskpack_verification_profile(profile=None, project_root=None):
    profile = profile if isinstance(profile, dict) else {}
    correctness = profile.get("correctness") if isinstance(profile.get("correctness"), dict) else {}
    performance = profile.get("performance") if isinstance(profile.get("performance"), dict) else {}
    correctness_command = _profile_command_or_default(
        correctness.get("command"),
        DEFAULT_VERIFICATION_COMMAND,
        "verification_profile.correctness.command",
    )
    correctness_command = _canonical_taskpack_verification_command(
        correctness_command,
        project_root,
    )
    performance_command = performance.get("command")
    if performance_command is not None:
        performance_command = _profile_command_or_default(
            performance_command,
            None,
            "verification_profile.performance.command",
        )
        performance_command = _canonical_taskpack_verification_command(
            performance_command,
            project_root,
        )
    metrics = performance.get("metrics", [])
    if not isinstance(metrics, list) or not all(isinstance(metric, str) and metric for metric in metrics):
        raise TaskpackValidationError("verification_profile.performance.metrics must be a string array")
    return {
        "verification_profile_schema_version": TASKPACK_VERIFICATION_PROFILE_SCHEMA_VERSION,
        "correctness": {"command": correctness_command},
        "performance": {
            "command": performance_command,
            "metrics": list(metrics),
        },
    }


def _canonical_taskpack_verification_command(command, project_root=None):
    if not isinstance(command, list) or not all(isinstance(part, str) for part in command):
        return command
    if not command:
        return []
    project_python = _project_verification_python(project_root)
    python_executable = str(project_python) if project_python is not None else "python3"
    python_index = _verification_python_command_index(command)
    if python_index is None:
        return list(command)
    if Path(command[0]).name == "env":
        return [python_executable, *command[python_index + 1 :]]
    canonical = list(command)
    if python_index == 0 or project_python is not None:
        canonical[python_index] = python_executable
    return canonical


def _project_verification_python(project_root):
    if not project_root:
        return None
    root = Path(project_root)
    candidates = [
        root / ".venv" / "bin" / "python",
        root / "venv" / "bin" / "python",
    ]
    for candidate in candidates:
        if candidate.exists() and candidate.is_file():
            return candidate
    return None


def _verification_python_command_index(command):
    for index, part in enumerate(command):
        if _is_verification_python_command(part):
            return index
    return None


def _is_verification_python_command(value):
    path = Path(value)
    name = path.name
    if value in {".venv/bin/python", "venv/bin/python"}:
        return True
    return bool(re.fullmatch(r"python(?:3(?:\.\d+)?)?", name))


def _profile_command_or_default(command, default, field_name):
    if command is None:
        if default is None:
            return None
        return list(default)
    if not isinstance(command, list) or not command or not all(isinstance(part, str) for part in command):
        raise TaskpackValidationError(f"{field_name} must be a non-empty string array")
    return list(command)


def _default_goal_alignment(goal):
    if classify_goal_kind(goal) == "implementation" and _is_long_running_followup_goal(goal):
        return (
            "This long-running follow-up task must preserve taskpack.original_goal, "
            "use the previous report, verification results, blockers, or goal-memory "
            "evidence, and select a measurable next-step implementation objective "
            "instead of generic safe-but-trivial work for: "
            f"{goal}"
        )
    if classify_goal_kind(goal) == "implementation" and _is_broad_framework_goal(goal):
        return (
            "This broad framework enhancement task must preserve taskpack.original_goal, "
            "identify evidence paths, candidate changes, non-goals, and review gates, "
            "then execute a measurable code-facing or evidence-backed repository step "
            "instead of tiny documentation-only work for: "
            f"{goal}"
        )
    if classify_goal_kind(goal) == "optimization":
        return (
            "This optimization task must preserve the original goal, establish "
            "baseline or current behavior, identify optimization candidates and "
            "metrics, then either implement an evidence-backed repository change "
            "or explain why no safe in-repo change is justified for: "
            f"{goal}"
        )
    return (
        "This task must preserve the original goal and either implement an "
        "evidence-backed repository change or explain why no safe in-repo "
        f"change is justified for: {goal}"
    )


def classify_goal_kind(goal):
    normalized = str(goal or "").lower()
    semantic_audit_markers = [
        "semantic architecture preflight",
        "semantic preflight",
        "read-only semantic",
        "requirements clarification",
    ]
    audit_markers = [
        "audit",
        "review",
        "inspect",
        "check",
        "检查",
        "审计",
        "评估",
    ]
    if any(marker in normalized for marker in semantic_audit_markers):
        return "audit"
    intent_text = re.sub(
        r"\b(?:do not|without|never)\b[^.;\n]{0,160}\bbenchmark(?:[- ]gold)?\b",
        "",
        normalized,
    )
    if any(marker in intent_text for marker in OPTIMIZATION_INTENT_MARKERS):
        return "optimization"
    if re.match(
        r"^\s*(?:implement|add|fix|repair|recover|build|create|change|update|modify)\b",
        intent_text,
    ):
        return "implementation"
    if any(marker in intent_text for marker in audit_markers):
        return "audit"
    return "implementation"


def _default_work_type(goal_kind):
    if goal_kind == "audit":
        return "audit"
    return "code_implementation"


def _default_required_deliverables(goal):
    goal_kind = classify_goal_kind(goal)
    if goal_kind == "optimization":
        return [
            "repository_understanding_summary",
            "baseline_or_current_behavior",
            "optimization_candidate_matrix",
            "evidence_paths",
            "non_goals",
            "implemented_changes_or_no_safe_change_rationale",
            "metric_delta_or_no_safe_change_evidence",
            "verification_summary",
            "review_gate",
            "recommended_next_implementation_tasks",
        ]
    if _is_long_running_followup_goal(goal):
        return list(ROADMAP_FOLLOWUP_REQUIRED_DELIVERABLES)
    if _is_broad_framework_goal(goal):
        return list(BROAD_FRAMEWORK_REQUIRED_DELIVERABLES)
    if goal_kind == "audit":
        return [
            "repository_understanding_summary",
            "evidence_paths",
            "audit_findings",
            "implemented_changes_or_no_safe_change_rationale",
            "verification_summary",
            "recommended_next_implementation_tasks",
        ]
    return [
        "goal_alignment_summary",
        "implemented_changes_or_no_safe_change_rationale",
        "verification_summary",
        "next_steps",
    ]


def _default_role_runtime_profiles(
    worker_runtime_profile,
    goal_kind,
    role_routing=True,
    implementation_risk_target=None,
):
    profiles = {DEFAULT_WORKER_ROLE: dict(worker_runtime_profile)}
    if _should_route_through_repo_map(goal_kind, role_routing, implementation_risk_target):
        profiles[REPO_MAP_ROLE] = dict(worker_runtime_profile)
    return profiles


def _default_agent_pool_agents(goal_kind, role_routing=True, implementation_risk_target=None):
    agents = []
    if _should_route_through_repo_map(goal_kind, role_routing, implementation_risk_target):
        agents.append(
            {
                "agent_id": "agent-repo-map-1",
                "role": REPO_MAP_ROLE,
                "status": "idle",
                "inbox_path": "mailboxes/agent-repo-map-1/inbox.jsonl",
                "outbox_path": "mailboxes/agent-repo-map-1/outbox.jsonl",
            }
        )
    agents.append(
        {
            "agent_id": "agent-implementation-worker-1",
            "role": DEFAULT_WORKER_ROLE,
            "status": "idle",
            "inbox_path": "mailboxes/agent-implementation-worker-1/inbox.jsonl",
            "outbox_path": "mailboxes/agent-implementation-worker-1/outbox.jsonl",
        }
    )
    return agents


def _default_semantic_authority(goal):
    # Preserve the supplied goal verbatim; this is not repository semantic analysis.
    return {
        "schema_version": TASKPACK_SEMANTIC_AUTHORITY_SCHEMA_VERSION,
        "requirements": [{
            "requirement_id": "REQ-001",
            "statement": goal,
            "source_refs": ["taskpack.original_goal"],
        }],
        "semantic_gaps": [],
    }


def _default_task_requirement_binding(task_id, *, repository_mapping=False):
    criterion = (
        "The handoff cites inspected files, relevant entry points, verification candidates "
        "and unresolved questions for the original goal; it does not claim full delivery."
        if repository_mapping else
        "Report focused verification evidence against the original goal on the inspected "
        "code state, including remaining gaps; verified existing behavior needs no code change."
    )
    return {
        "work_unit_id": task_id,
        "requirement_ids": ["REQ-001"],
        "acceptance_criteria": [criterion],
        "acceptance_bindings": [{"criterion": criterion, "requirement_ids": ["REQ-001"]}],
    }


def _default_backlog_items(
    goal,
    goal_kind,
    task_id,
    repo_map_task_id,
    read_scope,
    write_scope,
    role_routing=True,
    implementation_risk_target=None,
):
    implementation_risk_target = _default_implementation_risk_target(
        goal_kind,
        role_routing=role_routing,
        risk_target=implementation_risk_target,
    )
    implementation_item = {
        "task_id": task_id,
        **_default_task_requirement_binding(task_id),
        "milestone_id": "TASKPACK-M0",
        "objective": _default_task_objective(goal, goal_kind),
        "work_type": _default_work_type(goal_kind),
        "goal_alignment": _default_goal_alignment(goal),
        "required_deliverables": _implementation_required_deliverables(
            goal,
            goal_kind,
            role_routing,
            implementation_risk_target,
        ),
        "backlog_status": "ready",
        "risk_target": implementation_risk_target,
        "depends_on": [],
        "read_scope": read_scope,
        "write_scope": write_scope,
        "required_role": DEFAULT_WORKER_ROLE,
        "blockers": [],
    }
    if not _should_route_through_repo_map(goal_kind, role_routing, implementation_risk_target):
        return [implementation_item]

    repo_map_item = {
        "task_id": repo_map_task_id,
        **_default_task_requirement_binding(repo_map_task_id, repository_mapping=True),
        "milestone_id": "TASKPACK-M0",
        "objective": (
            "Map repository structure, identify relevant files and entry points, "
            f"and produce a compact repo_map_handoff for: {goal}"
        ),
        "work_type": "repository_mapping",
        "goal_alignment": (
            "This repo mapping task reduces downstream context load by locating "
            "the files, symbols, tests, risks, and verification commands needed "
            f"to implement the original goal: {goal}"
        ),
        "required_deliverables": [
            "repository_understanding_summary",
            "relevant_files_and_entry_points",
            "repo_map_handoff",
            "verification_candidates",
            "implementation_risks",
        ],
        "backlog_status": "ready",
        "risk_target": "L0",
        "depends_on": [],
        "read_scope": read_scope,
        "write_scope": [".agentteam/generated/"],
        "expected_output_artifacts": [REPO_MAP_HANDOFF_PATH],
        "required_role": REPO_MAP_ROLE,
        "blockers": [],
    }
    implementation_item["depends_on"] = [repo_map_task_id]
    implementation_item["input_artifacts"] = [REPO_MAP_HANDOFF_PATH]
    return [repo_map_item, implementation_item]


def _implementation_required_deliverables(goal, goal_kind, role_routing=True, implementation_risk_target=None):
    deliverables = list(_default_required_deliverables(goal))
    if (
        _should_route_through_repo_map(goal_kind, role_routing, implementation_risk_target)
        and "repo_map_handoff" not in deliverables
    ):
        deliverables.insert(0, "repo_map_handoff")
    return deliverables


def _should_route_through_repo_map(goal_kind, role_routing=True, risk_target=None):
    return bool(
        role_routing
        and goal_kind in {"implementation", "optimization"}
        and _effective_task_risk_target({"risk_target": risk_target}) in REPO_MAP_REQUIRED_RISK_TARGETS
    )


def _default_implementation_risk_target(goal_kind, role_routing=True, risk_target=None):
    if risk_target is not None:
        return _effective_task_risk_target({"risk_target": risk_target})
    if role_routing and goal_kind in {"implementation", "optimization"}:
        return "L2"
    return "L1"


def _is_repo_map_backlog_item(item):
    expected_output_artifacts = item.get("expected_output_artifacts")
    if not isinstance(expected_output_artifacts, list):
        expected_output_artifacts = []
    return (
        item.get("required_role") == REPO_MAP_ROLE
        or item.get("work_type") == "repository_mapping"
        or REPO_MAP_HANDOFF_PATH in expected_output_artifacts
    )


def _repo_map_task_ids(items):
    if not isinstance(items, list):
        return set()
    return {
        item.get("task_id")
        for item in items
        if isinstance(item, dict)
        and _is_non_empty_string(item.get("task_id"))
        and _is_repo_map_backlog_item(item)
    }


def _repo_map_handoff_paths(items):
    paths = {REPO_MAP_HANDOFF_PATH}
    if not isinstance(items, list):
        return paths
    for item in items:
        if not isinstance(item, dict) or not _is_repo_map_backlog_item(item):
            continue
        for path in item.get("expected_output_artifacts", []):
            if _is_non_empty_string(path):
                paths.add(path)
    return paths


def _effective_task_risk_target(item):
    value = item.get("risk_target") if isinstance(item, dict) else None
    if isinstance(value, str) and value.strip() in TASK_RISK_TARGETS:
        return value.strip()
    return "L2"


def _validate_risk_target_repo_map_routing(
    item,
    task_id_label,
    *,
    goal_kind,
    repo_map_task_ids,
    repo_map_handoff_paths,
    semantic_contract_enabled,
    errors,
):
    if not semantic_contract_enabled or goal_kind not in {"implementation", "optimization"}:
        return
    if not _is_repo_map_policy_worker_item(item):
        return
    risk_target = _effective_task_risk_target(item)
    if risk_target in DIRECT_IMPLEMENTATION_RISK_TARGETS:
        if _has_repo_map_handoff_input(
            item,
            repo_map_handoff_paths,
        ) or _depends_on_repo_map_task(item, repo_map_task_ids):
            errors.append(
                f"{task_id_label} L0/L1 tasks must not require repo_map_handoff; "
                "route directly to implementation_worker"
            )
        return
    if risk_target in REPO_MAP_REQUIRED_RISK_TARGETS:
        if not _has_repo_map_handoff_input(item, repo_map_handoff_paths):
            errors.append(
                f"{task_id_label} L2 tasks must consume repo_map_handoff "
                "from a repo_map_agent task or a reused integration baseline artifact"
            )
        return
    if risk_target in SEMANTIC_GATE_RISK_TARGETS and not _item_requires_semantic_authoring(item):
        errors.append(
            f"{task_id_label} L3 tasks require semantic_authoring_required "
            "before implementation_worker execution"
        )


def _is_repo_map_policy_worker_item(item):
    return (
        isinstance(item, dict)
        and item.get("required_role") == DEFAULT_WORKER_ROLE
        and not _is_repo_map_backlog_item(item)
    )


def _has_repo_map_handoff_input(item, repo_map_handoff_paths):
    input_artifacts = item.get("input_artifacts")
    return isinstance(input_artifacts, list) and any(
        path in repo_map_handoff_paths for path in input_artifacts
    )


def _depends_on_repo_map_task(item, repo_map_task_ids):
    depends_on = item.get("depends_on")
    return isinstance(depends_on, list) and any(dependency in repo_map_task_ids for dependency in depends_on)


def _append_unique_string(mapping, key, value):
    current = mapping.get(key)
    if not isinstance(current, list):
        current = []
    if value not in current:
        current.append(value)
    mapping[key] = current


def _default_task_objective(goal, goal_kind):
    if goal_kind == "implementation" and _is_long_running_followup_goal(goal):
        return (
            "Implement the next measurable follow-up step using previous report "
            f"evidence and verification context for: {goal}"
        )
    if goal_kind == "implementation" and _is_broad_framework_goal(goal):
        return (
            "Implement a measurable code-facing or evidence-backed framework "
            f"enhancement for: {goal}"
        )
    return goal


def _is_optimization_code_item(item):
    if _item_requires_semantic_authoring(item):
        return False
    if item.get("backlog_status") not in {None, "ready", "in_progress"}:
        return False
    if item.get("work_type") not in OPTIMIZATION_CODE_WORK_TYPES:
        return False
    write_scope = item.get("write_scope")
    if not isinstance(write_scope, list) or not write_scope:
        return False
    return not _write_scope_is_document_only(write_scope)


def _optimization_item_preserves_goal_intent(item):
    text = " ".join(
        str(value or "")
        for value in [
            item.get("objective"),
            item.get("goal_alignment"),
        ]
    ).lower()
    return any(marker in text for marker in OPTIMIZATION_INTENT_MARKERS)


def _optimization_item_preserves_decomposition_intent(item):
    text = " ".join(
        str(value or "")
        for value in [
            item.get("objective"),
            item.get("goal_alignment"),
        ]
    ).lower()
    return any(marker in text for marker in OPTIMIZATION_DECOMPOSITION_MARKERS)


def _missing_optimization_deliverables(deliverables):
    if not isinstance(deliverables, list):
        return _default_required_deliverables("optimization")
    present = set(deliverables)
    return [
        deliverable
        for deliverable in _default_required_deliverables("optimization")
        if deliverable not in present
    ]


def _is_long_running_followup_goal(goal):
    text = str(goal or "").lower()
    return any(marker in text for marker in LONG_RUNNING_FOLLOWUP_MARKERS)


def _is_followup_code_item(item):
    if _item_requires_semantic_authoring(item):
        return False
    if item.get("backlog_status") not in {None, "ready", "in_progress"}:
        return False
    if item.get("work_type") not in OPTIMIZATION_CODE_WORK_TYPES:
        return False
    write_scope = item.get("write_scope")
    if not isinstance(write_scope, list) or not write_scope:
        return False
    return not _write_scope_is_document_only(write_scope)


def _item_requires_semantic_authoring(item):
    if not isinstance(item, dict):
        return False
    blockers = item.get("blockers")
    has_semantic_blocker = isinstance(blockers, list) and "semantic_authoring_required" in blockers
    return bool(item.get("semantic_authoring_required") or has_semantic_blocker)


def _followup_objective_uses_previous_evidence(item):
    text = str(item.get("objective") or "").lower()
    return any(marker in text for marker in FOLLOWUP_PREVIOUS_EVIDENCE_MARKERS)


def _followup_objective_names_concrete_previous_evidence(item):
    text = str(item.get("objective") or "").lower()
    return any(marker in text for marker in FOLLOWUP_CONCRETE_PREVIOUS_EVIDENCE_MARKERS)


def _followup_objective_has_measurable_next_step(item):
    text = str(item.get("objective") or "").lower()
    return any(marker in text for marker in FOLLOWUP_MEASURABLE_NEXT_STEP_MARKERS)


def _missing_followup_deliverables(deliverables):
    if not isinstance(deliverables, list):
        return _default_required_deliverables("Follow-up goal: previous report")
    present = set(deliverables)
    return [
        deliverable
        for deliverable in _default_required_deliverables("Follow-up goal: previous report")
        if deliverable not in present
    ]


def _is_broad_framework_goal(goal):
    text = str(goal or "").lower()
    return (
        any(marker in text for marker in BROAD_FRAMEWORK_ACTION_MARKERS)
        and any(marker in text for marker in BROAD_FRAMEWORK_SCOPE_MARKERS)
    )


def _is_broad_framework_code_item(item):
    return _is_followup_code_item(item)


def _missing_broad_framework_deliverables(deliverables):
    if not isinstance(deliverables, list):
        return list(BROAD_FRAMEWORK_REQUIRED_DELIVERABLES)
    present = set(deliverables)
    return [
        deliverable
        for deliverable in BROAD_FRAMEWORK_REQUIRED_DELIVERABLES
        if deliverable not in present
    ]


def _goal_requests_documentation(goal):
    text = str(goal or "").lower()
    return any(marker in text for marker in DOCUMENTATION_INTENT_MARKERS)


def _write_scope_is_document_only(write_scope):
    document_scopes = [
        _write_scope_is_document_path(scope)
        for scope in write_scope
        if isinstance(scope, str)
    ]
    return bool(document_scopes) and all(document_scopes)


def _write_scope_is_document_path(scope):
    normalized = scope.strip().lstrip("./")
    if not normalized:
        return False
    lowered = normalized.lower()
    if lowered in {"readme", "readme.md", "readme.rst"}:
        return True
    if lowered.startswith(("docs/", "doc/", "documentation/")):
        return True
    return Path(lowered).suffix in {".md", ".rst", ".txt", ".adoc"}


def freeze_taskpack(
    taskpack_dir,
    frozen_root,
    *,
    expected_authoring_mode,
):
    taskpack_dir = Path(taskpack_dir).resolve()
    validation = validate_taskpack(taskpack_dir)
    loaded = load_taskpack(taskpack_dir)
    _validate_semantic_authority_for_freeze(loaded)
    if (
        loaded["taskpack"].get("execution_mode")
        == "controller_only"
    ):
        _validate_controller_action_authority(
            Path(loaded["taskpack"]["project_root"]).resolve(),
            loaded["taskpack"].get("post_backlog_gates", []),
            taskpack_root=taskpack_dir,
        )
    taskpack_id = validation["taskpack_id"]
    frozen_root = Path(frozen_root).resolve()
    frozen_dir = (frozen_root / taskpack_id).resolve()
    _require_contained_path(frozen_dir, frozen_root, "frozen_taskpack_dir")
    if frozen_dir.exists():
        raise TaskpackValidationError(f"frozen taskpack already exists: {frozen_dir}")
    frozen_root.mkdir(parents=True, exist_ok=True)
    materialization_manifest_source = None
    if (
        loaded["taskpack"].get("authoring_mode")
        == "blueprint_materialized"
    ):
        materialization_manifest_source = (
            taskpack_dir.parent
            / f"{taskpack_dir.name}.materialization_manifest.json"
        )
        if (
            materialization_manifest_source.is_symlink()
            or not materialization_manifest_source.is_file()
        ):
            raise TaskpackValidationError(
                "blueprint materialization manifest is required before freeze"
            )

    with tempfile.TemporaryDirectory(
        prefix="agentteam-freeze-source-"
    ) as verification_root:
        source_taskpack_dir = _blueprint_taskpack_freeze_source(
            taskpack_dir,
            loaded,
            Path(verification_root),
            expected_authoring_mode=expected_authoring_mode,
        )
        inventory = _build_taskpack_artifact_inventory(source_taskpack_dir)
        _validate_taskpack_artifact_inventory(source_taskpack_dir, inventory)
        staging_root = Path(
            tempfile.mkdtemp(
                prefix=f".{taskpack_id}.freezing-",
                dir=frozen_root,
            )
        )
        staged_frozen_dir = staging_root / taskpack_id
        try:
            for relative_path, source_path in inventory:
                destination_path = staged_frozen_dir / relative_path
                destination_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source_path, destination_path)

            validate_taskpack(staged_frozen_dir)
            frozen_taskpack = _read_json(
                staged_frozen_dir / "taskpack.yaml"
            )
            frozen_taskpack["status"] = "frozen"
            _write_json(
                staged_frozen_dir / "taskpack.yaml",
                frozen_taskpack,
            )
            if materialization_manifest_source is not None:
                shutil.copy2(
                    materialization_manifest_source,
                    staged_frozen_dir / "materialization_manifest.json",
                )

            frozen_inventory = _build_taskpack_artifact_inventory(
                staged_frozen_dir
            )
            _validate_frozen_taskpack_inventory(
                staged_frozen_dir,
                frozen_inventory,
            )
            digest = _digest_taskpack_files(
                staged_frozen_dir,
                [
                    relative_path
                    for relative_path, _source_path in frozen_inventory
                ],
            )
            manifest = {
                "manifest_schema_version": "taskpack_manifest.v1",
                "taskpack_id": taskpack_id,
                "status": "frozen",
                "digest_sha256": digest,
                "source_taskpack_dir": str(taskpack_dir),
                "validation": validation,
            }
            if materialization_manifest_source is not None:
                manifest["materialization_manifest_sha256"] = (
                    _sha256_file(
                        staged_frozen_dir
                        / "materialization_manifest.json"
                    )
                )
            _write_json(staged_frozen_dir / "manifest.json", manifest)
            try:
                _rename_noreplace(staged_frozen_dir, frozen_dir)
            except AgentTeamReleaseError as exc:
                raise TaskpackValidationError(
                    f"frozen taskpack publication failed: {exc}"
                ) from exc
        finally:
            if staging_root.exists():
                shutil.rmtree(staging_root)
    return {"frozen_taskpack_dir": str(frozen_dir), "manifest": manifest}


def verify_frozen_taskpack_digest(
    frozen_taskpack_dir,
    expected_sha256,
):
    """Verify one frozen taskpack against its immutable preregistered digest."""
    taskpack_dir = Path(frozen_taskpack_dir).resolve()
    loaded = load_taskpack(taskpack_dir)
    if loaded["taskpack"].get("status") != "frozen":
        raise TaskpackValidationError(
            "direct experiment taskpack must be frozen"
        )
    validate_taskpack(taskpack_dir)
    manifest = _read_json(taskpack_dir / "manifest.json")
    if (
        not isinstance(manifest, dict)
        or manifest.get("status") != "frozen"
        or manifest.get("taskpack_id")
        != loaded["taskpack"].get("taskpack_id")
    ):
        raise TaskpackValidationError(
            "frozen taskpack manifest is invalid"
        )
    if loaded["taskpack"].get(
        "authoring_mode"
    ) == "blueprint_materialized":
        materialization_path = (
            taskpack_dir / "materialization_manifest.json"
        )
        if (
            materialization_path.is_symlink()
            or not materialization_path.is_file()
            or manifest.get("materialization_manifest_sha256")
            != _sha256_file(materialization_path)
        ):
            raise TaskpackValidationError(
                "frozen blueprint materialization authority is invalid"
            )
    inventory = _build_taskpack_artifact_inventory(taskpack_dir)
    _validate_frozen_taskpack_inventory(taskpack_dir, inventory)
    digest = _digest_taskpack_files(
        taskpack_dir,
        [relative_path for relative_path, _source in inventory],
    )
    if (
        manifest.get("digest_sha256") != digest
        or expected_sha256 != digest
    ):
        raise TaskpackValidationError(
            "frozen taskpack digest differs from preregistered authority"
        )
    return {
        "taskpack_id": manifest["taskpack_id"],
        "digest_sha256": digest,
        "frozen_taskpack_dir": str(taskpack_dir),
    }


def _blueprint_taskpack_freeze_source(
    taskpack_dir,
    loaded,
    verification_root,
    *,
    expected_authoring_mode,
):
    taskpack = loaded.get("taskpack") if isinstance(loaded, dict) else None
    taskpack = taskpack if isinstance(taskpack, dict) else {}
    if expected_authoring_mode not in TASKPACK_AUTHORING_MODES:
        raise TaskpackValidationError(
            "expected_authoring_mode must identify the trusted freeze route"
        )
    actual_authoring_mode = taskpack.get("authoring_mode")
    if actual_authoring_mode is None:
        actual_authoring_mode = "legacy_direct"
    if actual_authoring_mode != expected_authoring_mode:
        raise TaskpackValidationError(
            "taskpack authoring provenance changed before freeze: "
            f"expected {expected_authoring_mode}, found "
            f"{actual_authoring_mode}"
        )
    taskpack_id = taskpack.get("taskpack_id")
    manifest_path = (
        taskpack_dir.parent
        / f"{taskpack_dir.name}.materialization_manifest.json"
    )
    manifest_exists = manifest_path.is_file()
    is_blueprint = expected_authoring_mode == "blueprint_materialized"
    if not manifest_exists and not is_blueprint:
        return taskpack_dir
    if not manifest_exists:
        raise TaskpackValidationError(
            "blueprint materialization manifest is required before freeze"
        )
    bound_manifest = _read_json(manifest_path)
    if (
        bound_manifest.get("manifest_schema_version")
        != "taskpack_blueprint_materialization.v1"
        or bound_manifest.get("taskpack_id") != taskpack_id
        or bound_manifest.get("freeze_eligible") is not True
    ):
        raise TaskpackValidationError(
            "blueprint materialization manifest is invalid before freeze"
        )
    if not is_blueprint:
        raise TaskpackValidationError(
            "blueprint materialization provenance changed before freeze"
        )
    project_root = Path(taskpack.get("project_root") or "").resolve()
    context = taskpack.get("context")
    if not isinstance(context, dict):
        raise TaskpackValidationError(
            "blueprint-materialized taskpack context is required before freeze"
        )
    blueprint_relative_path = context.get("blueprint_path")
    if not _is_non_empty_string(blueprint_relative_path):
        raise TaskpackValidationError(
            "blueprint-materialized taskpack context.blueprint_path is required before freeze"
        )
    blueprint_path = (project_root / blueprint_relative_path).resolve()
    _require_contained_path(blueprint_path, project_root, "context.blueprint_path")
    source_blueprint = _read_json(blueprint_path)
    _validate_taskpack_blueprint_schema(source_blueprint)
    blueprint, authority_resolutions, registry_resolutions = (
        _resolve_blueprint_controller_action_inputs(
            source_blueprint,
            project_root=project_root,
        )
    )
    current_context = _taskpack_blueprint_context(
        source_blueprint,
        project_root=project_root,
        blueprint_path=blueprint_path,
        blueprint_relative_path=blueprint_relative_path,
    )
    if authority_resolutions:
        current_context["materialized_authority_bindings"] = (
            authority_resolutions
        )
        current_context["materialized_authority_bindings_sha256"] = (
            _sha256_json(authority_resolutions)
        )
    if registry_resolutions:
        current_context["materialized_registry_bindings"] = (
            registry_resolutions
        )
        current_context["materialized_registry_bindings_sha256"] = (
            _sha256_json(registry_resolutions)
        )
    approval_context = _validate_taskpack_blueprint_approval(
        source_blueprint,
        project_root=project_root,
        context=current_context,
    )
    current_context.update(approval_context)
    expected_dir = (
        verification_root / blueprint["taskpack"]["taskpack_id"]
    )
    expected_manifest = _generate_taskpack_blueprint(
        blueprint,
        project_root=project_root,
        blueprint_relative_path=blueprint_relative_path,
        taskpack_dir=expected_dir,
        context=current_context,
        freeze_eligible=True,
        approval_diagnostics=[],
    )
    for field_name, value in current_context.items():
        if context.get(field_name) != value:
            raise TaskpackValidationError(
                "blueprint-materialized taskpack context changed "
                f"before freeze: {field_name}"
            )
    if bound_manifest != expected_manifest:
        raise TaskpackValidationError(
            "blueprint materialization manifest changed before freeze"
        )
    for artifact_name in TASKPACK_BLUEPRINT_ARTIFACT_NAMES:
        actual_path = taskpack_dir / artifact_name
        expected_path = expected_dir / artifact_name
        if actual_path.read_bytes() != expected_path.read_bytes():
            raise TaskpackValidationError(
                "blueprint-materialized taskpack artifact changed before "
                f"freeze: {artifact_name}"
            )
    return expected_dir


def build_taskpack_runtime_args(
    frozen_taskpack_dir,
    run_root,
    daemon=True,
    max_inflight=2,
    max_attempts=1,
    max_steps=DEFAULT_DAEMON_MAX_STEPS,
    commit_verified_integration=False,
    initial_integration_base_ref=None,
    trusted_project_root=None,
    trusted_model=None,
    trusted_codex_timeout_seconds=None,
    trusted_verification_command=None,
    trusted_verification_timeout_seconds=None,
    trusted_codex_command=None,
    worker_max_restart_count=None,
):
    taskpack_dir = Path(frozen_taskpack_dir).resolve()
    loaded = load_taskpack(taskpack_dir)
    taskpack = loaded["taskpack"]
    if taskpack.get("status") != "frozen":
        raise TaskpackValidationError("taskpack must be frozen before runtime launch")
    validate_taskpack(taskpack_dir)
    _raise_if_semantic_authoring_required_for_runtime(loaded)

    taskpack_id = _validate_existing_taskpack_id(taskpack.get("taskpack_id"))
    files = taskpack.get("files", {})
    if not isinstance(files, dict):
        raise TaskpackValidationError("taskpack files must be an object")
    agent_pool_path = _resolve_companion_artifact_path(
        taskpack_dir,
        files.get("agent_pool", "agent_pool.json"),
        "files.agent_pool",
    )
    backlog_path = _resolve_companion_artifact_path(
        taskpack_dir,
        files.get("backlog", "backlog.json"),
        "files.backlog",
    )
    runtime_backend = _validate_taskpack_runtime_backend(taskpack.get("runtime"))
    codex_timeout_seconds = (
        _taskpack_codex_timeout_seconds(taskpack)
        if runtime_backend == "codex"
        else None
    )
    codex_model = (
        _taskpack_codex_model(taskpack)
        if runtime_backend == "codex"
        else None
    )
    if trusted_model is not None:
        if (
            runtime_backend != "codex"
            or not isinstance(trusted_model, str)
            or not trusted_model.strip()
        ):
            raise TaskpackValidationError(
                "trusted model requires a Codex taskpack"
            )
        codex_model = trusted_model.strip()
    if trusted_codex_timeout_seconds is not None:
        if (
            runtime_backend != "codex"
            or not isinstance(trusted_codex_timeout_seconds, int)
            or isinstance(trusted_codex_timeout_seconds, bool)
            or not 1 <= trusted_codex_timeout_seconds <= 86400
        ):
            raise TaskpackValidationError(
                "trusted Codex timeout must be an integer from 1 to 86400"
            )
        codex_timeout_seconds = trusted_codex_timeout_seconds
    if trusted_codex_command is not None:
        if (
            runtime_backend != "codex"
            or not isinstance(trusted_codex_command, list)
            or not trusted_codex_command
            or not all(
                isinstance(part, str) and part
                for part in trusted_codex_command
            )
        ):
            raise TaskpackValidationError(
                "trusted Codex command must be a non-empty string array"
            )
    declared_project_root = taskpack.get("project_root")
    if not isinstance(declared_project_root, str) or not declared_project_root:
        raise TaskpackValidationError("project_root must be a non-empty string")
    project_root = (
        str(_validated_trusted_project_root(trusted_project_root))
        if trusted_project_root is not None
        else declared_project_root
    )
    if trusted_verification_command is not None:
        if trusted_project_root is None:
            raise TaskpackValidationError(
                "trusted verification command requires a trusted project root"
            )
        if (
            not isinstance(trusted_verification_command, list)
            or not trusted_verification_command
            or not all(
                isinstance(part, str) and part
                for part in trusted_verification_command
            )
        ):
            raise TaskpackValidationError(
                "trusted verification command must be a non-empty string array"
            )
        verification_command = list(trusted_verification_command)
    else:
        verification_commands = _taskpack_verification_commands(
            loaded.get("verification")
        )
        verification_command = verification_commands["task_delta"]
        final_candidate_verification_command = verification_commands[
            "final_candidate"
        ]
        if trusted_project_root is not None:
            verification_command = _rebase_taskpack_command(
                verification_command,
                declared_project_root,
                project_root,
            )
            if final_candidate_verification_command is not None:
                final_candidate_verification_command = _rebase_taskpack_command(
                    final_candidate_verification_command,
                    declared_project_root,
                    project_root,
                )
    if trusted_verification_command is not None:
        final_candidate_verification_command = None
    command_json = json.dumps(verification_command)
    if trusted_verification_timeout_seconds is not None:
        if (
            not isinstance(trusted_verification_timeout_seconds, int)
            or isinstance(trusted_verification_timeout_seconds, bool)
            or not 1 <= trusted_verification_timeout_seconds <= 86400
        ):
            raise TaskpackValidationError(
                "trusted verification timeout must be an integer from 1 to 86400"
            )

    run_root = Path(run_root).resolve()
    run_dir = (run_root / taskpack_id).resolve()
    _require_contained_path(run_dir, run_root, "run_dir")
    run_dir.mkdir(parents=True, exist_ok=True)

    args = [
        "--agent-pool",
        str(agent_pool_path),
        "--backlog",
        str(backlog_path),
        "--output-dir",
        str(run_dir),
        "--project-root",
        project_root,
    ]
    if daemon:
        args.extend(["--daemon-run-until-idle", "--daemon-two-phase-worker-pool"])
        args.extend(["--max-inflight", str(max_inflight), "--max-attempts", str(max_attempts)])
        args.extend(["--max-steps", str(max_steps)])
        if worker_max_restart_count is not None:
            if (
                not isinstance(worker_max_restart_count, int)
                or isinstance(worker_max_restart_count, bool)
                or worker_max_restart_count < 0
            ):
                raise TaskpackValidationError(
                    "worker_max_restart_count must be a non-negative integer"
                )
            args.extend(
                ["--worker-max-restart-count", str(worker_max_restart_count)]
            )
        if codex_timeout_seconds is not None:
            args.extend(
                [
                    "--lease-timeout-seconds",
                    str(codex_timeout_seconds + DEFAULT_LEASE_TIMEOUT_GRACE_SECONDS),
                ]
            )
    else:
        args.append("--run-until-idle")
    args.extend(["--runtime", runtime_backend])
    if codex_timeout_seconds is not None:
        args.extend(["--codex-timeout-seconds", str(codex_timeout_seconds)])
    if codex_model:
        args.extend(["--codex-model", codex_model])
    args.append("--integrate-accepted-patch")
    args.extend(["--integration-verification-command-json", command_json])
    if final_candidate_verification_command is not None:
        args.extend(
            [
                "--final-candidate-verification-command-json",
                json.dumps(final_candidate_verification_command),
            ]
        )
    if trusted_verification_timeout_seconds is not None:
        args.extend(
            [
                "--integration-verification-timeout-seconds",
                str(trusted_verification_timeout_seconds),
            ]
        )
    if daemon and initial_integration_base_ref:
        args.extend(["--initial-integration-base-ref", str(initial_integration_base_ref)])
    if commit_verified_integration:
        args.append("--commit-verified-integration")
    if trusted_codex_command is not None:
        args.extend(["--codex-command", *trusted_codex_command])
    return args


def _raise_if_semantic_authoring_required_for_runtime(loaded):
    taskpack = loaded.get("taskpack") if isinstance(loaded, dict) else {}
    backlog = loaded.get("backlog") if isinstance(loaded, dict) else {}
    items = backlog.get("items") if isinstance(backlog, dict) else []
    semantic_execution = (
        isinstance(items, list)
        and bool(items)
        and all(
            isinstance(item, dict)
            and item.get("required_role") == "semantic_architecture_agent"
            for item in items
        )
    )
    if (
        isinstance(taskpack, dict)
        and taskpack.get("semantic_authoring_required")
        and not semantic_execution
    ):
        taskpack_id = taskpack.get("taskpack_id") or "unknown"
        raise TaskpackValidationError(
            "semantic authoring required before runtime launch "
            f"for taskpack {taskpack_id}; materialize an executable taskpack first"
        )
    if not isinstance(items, list):
        return
    for item in items:
        if not isinstance(item, dict):
            continue
        if item.get("required_role") == "semantic_architecture_agent":
            continue
        blockers = item.get("blockers")
        has_semantic_blocker = isinstance(blockers, list) and "semantic_authoring_required" in blockers
        if item.get("semantic_authoring_required") or has_semantic_blocker:
            task_id = item.get("task_id") or "unknown"
            raise TaskpackValidationError(
                "semantic authoring required before runtime launch "
                f"for backlog item {task_id}; materialize an executable taskpack first"
            )


def _taskpack_codex_timeout_seconds(taskpack):
    runtime = taskpack.get("runtime")
    codex = runtime.get("codex") if isinstance(runtime, dict) else None
    if not isinstance(codex, dict) or "timeout_seconds" not in codex:
        return DEFAULT_CODEX_RUNTIME_TIMEOUT_SECONDS
    timeout_seconds = codex.get("timeout_seconds")
    if not isinstance(timeout_seconds, int) or timeout_seconds < 1:
        raise TaskpackValidationError("runtime.codex.timeout_seconds must be an integer >= 1")
    return timeout_seconds


def _taskpack_codex_model(taskpack):
    runtime = taskpack.get("runtime")
    codex = runtime.get("codex") if isinstance(runtime, dict) else None
    if not isinstance(codex, dict):
        return None
    model = codex.get("model")
    if model is None:
        return None
    if not isinstance(model, str) or not model.strip():
        raise TaskpackValidationError("runtime.codex.model must be a non-empty string")
    return model.strip()


def _normalize_taskpack_id(taskpack_id, goal):
    if taskpack_id is None:
        taskpack_id = _slugify(goal)
    elif not isinstance(taskpack_id, str):
        raise TaskpackValidationError("taskpack_id must be a string")

    if not TASKPACK_ID_PATTERN.fullmatch(taskpack_id):
        raise TaskpackValidationError(
            "taskpack_id must be a safe lowercase slug containing only letters, numbers, and hyphens"
        )
    return taskpack_id


def _resolve_materialized_taskpack_id(taskpack_id, source_taskpack_id, output_root):
    output_root = Path(output_root)
    base_id = taskpack_id
    if base_id is None:
        base_id = f"{source_taskpack_id}-executable"
    return _resolve_draft_taskpack_id(base_id, base_id, output_root)


def _resolve_draft_taskpack_id(taskpack_id, goal, draft_root, extra_reserved_path_templates=None):
    draft_root = Path(draft_root)
    explicit = taskpack_id is not None
    base_id = _normalize_taskpack_id(taskpack_id, goal)
    reserved_path_templates = list(extra_reserved_path_templates or [])
    if explicit:
        _raise_if_draft_id_reserved(base_id, draft_root, reserved_path_templates)
        return base_id

    for candidate in _candidate_taskpack_ids(base_id):
        if not _draft_id_reserved(candidate, draft_root, reserved_path_templates):
            return candidate
    raise TaskpackValidationError(f"could not find an available taskpack id for base: {base_id}")


def _candidate_taskpack_ids(base_id):
    yield base_id
    for index in range(2, 1000):
        suffix = f"-{index}"
        head = base_id[: 80 - len(suffix)].rstrip("-") or "taskpack"
        yield f"{head}{suffix}"


def _raise_if_draft_id_reserved(taskpack_id, draft_root, reserved_path_templates):
    if _draft_id_reserved(taskpack_id, draft_root, reserved_path_templates):
        raise TaskpackValidationError(f"taskpack draft already exists: {taskpack_id}")


def _draft_id_reserved(taskpack_id, draft_root, reserved_path_templates):
    if (draft_root / taskpack_id).exists():
        return True
    for template in reserved_path_templates:
        if (draft_root / template.format(taskpack_id=taskpack_id)).exists():
            return True
    return False


def _validate_existing_taskpack_id(taskpack_id):
    if not isinstance(taskpack_id, str) or not taskpack_id:
        raise TaskpackValidationError("taskpack_id must be a non-empty string")
    return _normalize_taskpack_id(taskpack_id, "")


def _validate_taskpack_runtime_backend(runtime):
    if not isinstance(runtime, dict):
        raise TaskpackValidationError("runtime must be an object")

    backend = runtime.get("default_backend")
    if backend not in TASKPACK_TRANSLATABLE_RUNTIME_BACKENDS:
        raise TaskpackValidationError("runtime.default_backend must be fake or codex")
    codex = runtime.get("codex")
    if codex is not None:
        if not isinstance(codex, dict):
            raise TaskpackValidationError("runtime.codex must be an object")
        timeout_seconds = codex.get("timeout_seconds")
        if timeout_seconds is not None and (
            not isinstance(timeout_seconds, int) or timeout_seconds < 1
        ):
            raise TaskpackValidationError("runtime.codex.timeout_seconds must be an integer >= 1")
        model = codex.get("model")
        if model is not None and (not isinstance(model, str) or not model.strip()):
            raise TaskpackValidationError("runtime.codex.model must be a non-empty string")
    return backend


def _validate_taskpack_verification_command(verification):
    return _taskpack_verification_commands(verification)["task_delta"]


def _taskpack_verification_commands(verification):
    if not isinstance(verification, dict):
        raise TaskpackValidationError("verification must be an object")
    schema_version = verification.get(
        "verification_schema_version",
        TASKPACK_VERIFICATION_SCHEMA_VERSION,
    )
    if schema_version == TASKPACK_PHASED_VERIFICATION_SCHEMA_VERSION:
        task_delta = verification.get("task_delta")
        final_candidate = verification.get("final_candidate")
        if not isinstance(task_delta, dict) or not isinstance(
            final_candidate,
            dict,
        ):
            raise TaskpackValidationError(
                "taskpack_verification.v2 requires task_delta and final_candidate"
            )
        commands = {
            "task_delta": task_delta.get("command"),
            "final_candidate": final_candidate.get("command"),
        }
    else:
        commands = {
            "task_delta": verification.get("command"),
            "final_candidate": None,
        }
    for phase, command in commands.items():
        if command is None and phase == "final_candidate":
            continue
        if (
            not isinstance(command, list)
            or not command
            or not all(_is_non_empty_string(part) for part in command)
        ):
            raise TaskpackValidationError(
                f"verification.{phase}.command must be a non-empty string array"
            )
    return commands


def _require_semantic_skeleton(loaded):
    if not isinstance(loaded, dict):
        raise TaskpackValidationError("taskpack load result must be an object")
    taskpack = loaded.get("taskpack")
    if not isinstance(taskpack, dict):
        raise TaskpackValidationError("taskpack must be an object")
    if not taskpack.get("semantic_authoring_required"):
        raise TaskpackValidationError("semantic materialization requires a taskpack with semantic_authoring_required")
    if taskpack.get("authoring_mode") != "deterministic_skeleton":
        raise TaskpackValidationError("semantic materialization requires a deterministic_skeleton taskpack")
    backlog = loaded.get("backlog")
    items = backlog.get("items") if isinstance(backlog, dict) else None
    if not isinstance(items, list) or not items:
        raise TaskpackValidationError("semantic skeleton backlog must contain at least one task")
    if not any(isinstance(item, dict) and item.get("semantic_authoring_required") for item in items):
        raise TaskpackValidationError("semantic skeleton must contain a semantic_authoring_required backlog item")


def _derive_semantic_task_from_loaded_skeleton(loaded):
    taskpack = loaded["taskpack"]
    backlog = loaded["backlog"]
    verification = loaded["verification"]
    items = backlog.get("items") if isinstance(backlog, dict) else []
    item = items[0] if isinstance(items, list) and items and isinstance(items[0], dict) else {}
    context_refs = _semantic_context_refs(taskpack, item)
    goal = taskpack.get("original_goal") or taskpack.get("goal") or item.get("objective") or "Complete taskpack goal."
    project_root = taskpack.get("project_root")
    agentteam_target = _is_agentteam_target_project(project_root)
    read_scope = _semantic_scope_from_context(
        context_refs,
        ["read_scope", "read_scopes", "read_scope_refinement"],
        item.get("read_scope") or ["."],
        "read_scope",
    )
    write_scope = _semantic_scope_from_context(
        context_refs,
        ["write_scope", "write_scopes", "write_scope_refinement"],
        item.get("write_scope") or [".agentteam/generated/"],
        "write_scope",
    )
    work_type = _semantic_context_text(context_refs, ["work_type"]) or _default_work_type(
        taskpack.get("goal_kind") or classify_goal_kind(goal)
    )
    if work_type == "audit" and write_scope and not _write_scope_is_document_only(write_scope):
        work_type = "code_implementation"
    required_deliverables = _semantic_required_deliverables(goal, context_refs, agentteam_target)
    evidence_paths = _semantic_evidence_paths(context_refs)
    return {
        "objective": _semantic_objective(goal, context_refs),
        "goal_alignment": _semantic_goal_alignment(goal, context_refs, agentteam_target),
        "read_scope": read_scope,
        "write_scope": write_scope,
        "work_type": work_type,
        "required_deliverables": required_deliverables,
        "required_role": item.get("required_role") or DEFAULT_WORKER_ROLE,
        "backlog_status": item.get("backlog_status") or "ready",
        "risk_target": item.get("risk_target") or "L1",
        "depends_on": item.get("depends_on") if isinstance(item.get("depends_on"), list) else [],
        "evidence_paths": evidence_paths,
        **{
            field: copy.deepcopy(item[field])
            for field in TASKPACK_TASK_GRAPH_TASK_FIELDS if field in item
        },
        "verification_command": _semantic_verification_command_from_context(
            context_refs,
            verification,
            project_root,
        ),
    }


def _semantic_context_refs(taskpack, item):
    refs = {}
    for source in [taskpack.get("context_refs"), item.get("context_refs")]:
        if not isinstance(source, dict):
            continue
        for key, value in source.items():
            if not isinstance(key, str) or value is None:
                continue
            text = str(value).strip()
            if text:
                refs[key] = text
    return refs


def _semantic_context_text(context_refs, keys):
    normalized = {
        str(key).lower(): str(value).strip()
        for key, value in (context_refs or {}).items()
        if isinstance(key, str) and str(value).strip()
    }
    for key in keys:
        value = normalized.get(str(key).lower())
        if value:
            return value
    return None


def _semantic_scope_from_context(context_refs, keys, default, field_name):
    value = _semantic_context_text(context_refs, keys)
    if value:
        items = _parse_semantic_ref_list(value, f"context_refs.{keys[0]}")
        if items:
            return items
    items = _string_list(default, [], field_name)
    return items or (["."] if field_name == "read_scope" else [".agentteam/generated/"])


def _parse_semantic_ref_list(value, field_name):
    text = str(value or "").strip()
    if not text:
        return []
    if text.startswith("["):
        try:
            decoded = json.loads(text)
        except json.JSONDecodeError as exc:
            raise TaskpackValidationError(f"{field_name} must be a JSON string array or delimited string") from exc
        if not isinstance(decoded, list) or not all(isinstance(item, str) and item.strip() for item in decoded):
            raise TaskpackValidationError(f"{field_name} must be a string array")
        return [item.strip() for item in decoded]

    values = []
    for part in re.split(r"[\n,;]+", text):
        item = part.strip()
        if item.startswith("- "):
            item = item[2:].strip()
        if item:
            values.append(item)
    return values


def _semantic_verification_command_from_context(context_refs, verification, project_root=None):
    default = _validate_taskpack_verification_command(verification)
    value = _semantic_context_text(
        context_refs,
        ["verification_command", "verification_plan_command", "correctness_command"],
    )
    if not value:
        candidate = _semantic_candidate_verification_command_from_context(context_refs)
        if candidate:
            return _canonical_taskpack_verification_command(candidate, project_root)
        return _canonical_taskpack_verification_command(list(default), project_root)
    if value.startswith("["):
        command = _parse_semantic_ref_list(value, "context_refs.verification_command")
    else:
        try:
            command = shlex.split(value)
        except ValueError as exc:
            raise TaskpackValidationError("context_refs.verification_command must be shell-splittable") from exc
    if not command or not all(isinstance(part, str) and part for part in command):
        raise TaskpackValidationError("context_refs.verification_command must be a non-empty string array")
    return _canonical_taskpack_verification_command(command, project_root)


def _semantic_candidate_verification_command_from_context(context_refs):
    value = _semantic_context_text(
        context_refs,
        [
            "repo_grounding_candidate_verification_commands",
            "candidate_verification_commands",
            "repo_candidate_verification_commands",
        ],
    )
    if not value:
        return None
    field_name = "context_refs.repo_grounding_candidate_verification_commands"
    candidates = _parse_semantic_candidate_verification_commands(value, field_name)
    for candidate in candidates:
        command = candidate.get("command") if isinstance(candidate, dict) else candidate
        command = _semantic_candidate_command_list(command, field_name)
        if command:
            return command
    raise TaskpackValidationError(f"{field_name} must contain at least one non-empty command")


def _parse_semantic_candidate_verification_commands(value, field_name):
    text = str(value or "").strip()
    if not text:
        return []
    if text.startswith("["):
        try:
            decoded = json.loads(text)
        except json.JSONDecodeError as exc:
            raise TaskpackValidationError(f"{field_name} must be a JSON array") from exc
        if not isinstance(decoded, list):
            raise TaskpackValidationError(f"{field_name} must be a JSON array")
        return decoded
    return _parse_semantic_ref_list(text, field_name)


def _semantic_candidate_command_list(command, field_name):
    if isinstance(command, list) and all(isinstance(part, str) and part for part in command):
        return list(command)
    if isinstance(command, str) and command.strip():
        try:
            parsed = shlex.split(command)
        except ValueError as exc:
            raise TaskpackValidationError(f"{field_name} command must be shell-splittable") from exc
        if parsed and all(isinstance(part, str) and part for part in parsed):
            return parsed
    return None


def _semantic_required_deliverables(goal, context_refs, agentteam_target):
    explicit = _semantic_context_text(context_refs, ["required_deliverables", "deliverables"])
    if explicit:
        deliverables = _parse_semantic_ref_list(explicit, "context_refs.required_deliverables")
    elif _is_roadmap_followup_context(goal, context_refs):
        deliverables = list(ROADMAP_FOLLOWUP_REQUIRED_DELIVERABLES)
    else:
        deliverables = list(_default_required_deliverables(goal))
    if agentteam_target and AGENTTEAM_TARGET_REVIEW_GATE_DELIVERABLE not in deliverables:
        deliverables.append(AGENTTEAM_TARGET_REVIEW_GATE_DELIVERABLE)
    return deliverables


def _semantic_evidence_paths(context_refs):
    evidence_paths = []
    seen = set()
    for key, value in (context_refs or {}).items():
        lowered = str(key).lower()
        if not (
            lowered.endswith("_path")
            or lowered.endswith("_paths")
            or lowered in {"source_report", "previous_report", "repo_context"}
        ):
            continue
        for path in _parse_semantic_ref_list(value, f"context_refs.{key}"):
            if path.lower() in {"not provided", "none", "n/a", "null"}:
                continue
            if path not in seen:
                seen.add(path)
                evidence_paths.append(path)
    return evidence_paths


def _semantic_objective(goal, context_refs):
    source_report_path = _semantic_context_text(context_refs, ["source_report_path"]) or "not provided"
    selected_next_goal = _semantic_context_text(
        context_refs,
        ["selected_next_goal", "queue_selected_next_goal", "next_goal"],
    )
    if selected_next_goal:
        return (
            "Implement and verify the measurable queue-selected next_goal from "
            f"source_report_path {source_report_path}: {selected_next_goal}"
        )
    return (
        "Implement and verify the measurable next step from "
        f"source_report_path {source_report_path} for taskpack.original_goal: {goal}"
    )


def _semantic_goal_alignment(goal, context_refs, agentteam_target):
    source_report_path = _semantic_context_text(context_refs, ["source_report_path"]) or "not provided"
    selected_next_goal = _semantic_context_text(
        context_refs,
        ["selected_next_goal", "queue_selected_next_goal", "next_goal"],
    ) or "not provided"
    non_goals = _semantic_context_text(context_refs, ["non_goals", "non-goals"]) or (
        "merge, push, and release activation" if agentteam_target else "unbounded repository changes"
    )
    alignment = (
        "Advances taskpack.original_goal by automatically completing deterministic "
        "semantic slots from context_refs without operator-written semantic JSON. "
        f"Previous evidence: source_report_path={source_report_path}; "
        f"queue-selected next_goal={selected_next_goal}. "
        f"Non-goals: {non_goals}. Original goal: {goal}"
    )
    if agentteam_target:
        alignment = (
            f"{alignment} AgentTeam-as-target review gate: do not merge, push, "
            "or activate releases; operator review is required."
        )
    return alignment


def _is_roadmap_followup_context(goal, context_refs):
    text = " ".join(
        [str(goal or "")]
        + [
            f"{key} {value}"
            for key, value in (context_refs or {}).items()
            if isinstance(key, str)
        ]
    ).lower()
    markers = [
        "source_report_path",
        "previous report",
        "previous taskpack",
        "goal_memory_path",
        "selected_next_goal",
        "next_goal",
        "queue-selected next_goal",
        "roadmap",
    ]
    return _is_long_running_followup_goal(goal) or any(marker in text for marker in markers)


def _is_agentteam_target_project(project_root):
    if not project_root:
        return False
    return (
        Path(project_root)
        / "experiments"
        / "native_agentteam_runtime"
        / "m0_runtime"
        / "agentteam_runtime"
    ).is_dir()


def _validate_semantic_task_materialization(semantic_task):
    if not isinstance(semantic_task, dict):
        raise TaskpackValidationError("semantic_task must be an object")
    result = {
        "objective": _required_non_empty_semantic_string(semantic_task, "objective"),
        "goal_alignment": _required_non_empty_semantic_string(semantic_task, "goal_alignment"),
        "read_scope": _required_non_empty_semantic_string_list(semantic_task, "read_scope"),
        "write_scope": _required_non_empty_semantic_string_list(semantic_task, "write_scope"),
        "required_deliverables": _required_non_empty_semantic_string_list(
            semantic_task,
            "required_deliverables",
        ),
        "work_type": _optional_non_empty_semantic_string(
            semantic_task,
            "work_type",
            "code_implementation",
        ),
        "required_role": _optional_non_empty_semantic_string(
            semantic_task,
            "required_role",
            DEFAULT_WORKER_ROLE,
        ),
        "backlog_status": _optional_non_empty_semantic_string(
            semantic_task,
            "backlog_status",
            "ready",
        ),
        "risk_target": _optional_non_empty_semantic_string(
            semantic_task,
            "risk_target",
            "L1",
        ),
        "depends_on": _optional_semantic_string_list(semantic_task, "depends_on", []),
        "evidence_paths": _optional_semantic_string_list(semantic_task, "evidence_paths", []),
        "verification_command": _optional_semantic_string_list(
            semantic_task,
            "verification_command",
            DEFAULT_VERIFICATION_COMMAND,
        ),
    }
    if not result["verification_command"]:
        raise TaskpackValidationError("semantic_task.verification_command must be a non-empty string array")
    for field in TASKPACK_TASK_GRAPH_TASK_FIELDS:
        if field in semantic_task:
            result[field] = copy.deepcopy(semantic_task[field])
    return result


def _required_non_empty_semantic_string(semantic_task, field_name):
    value = semantic_task.get(field_name)
    if not isinstance(value, str) or not value.strip():
        raise TaskpackValidationError(f"semantic_task.{field_name} must be a non-empty string")
    return value.strip()


def _optional_non_empty_semantic_string(semantic_task, field_name, default):
    value = semantic_task.get(field_name, default)
    if not isinstance(value, str) or not value.strip():
        raise TaskpackValidationError(f"semantic_task.{field_name} must be a non-empty string")
    return value.strip()


def _required_non_empty_semantic_string_list(semantic_task, field_name):
    values = _optional_semantic_string_list(semantic_task, field_name, None)
    if not values:
        raise TaskpackValidationError(f"semantic_task.{field_name} must be a non-empty string array")
    return values


def _optional_semantic_string_list(semantic_task, field_name, default):
    value = semantic_task.get(field_name, default)
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(item, str) and item.strip() for item in value):
        raise TaskpackValidationError(f"semantic_task.{field_name} must be a string array")
    return [item.strip() for item in value]


def _is_non_empty_string(value):
    return isinstance(value, str) and bool(value)


def _optional_non_empty_string(value, field_name):
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise TaskpackValidationError(f"{field_name} must be a non-empty string")
    return value.strip()


def _string_list(value, default, field_name):
    if value is None:
        return list(default)
    if isinstance(value, str):
        raise TaskpackValidationError(f"{field_name} must be a list or tuple of strings, not a bare string")
    if not isinstance(value, (list, tuple)):
        raise TaskpackValidationError(f"{field_name} must be a list or tuple of strings")

    items = list(value)
    for item in items:
        if not isinstance(item, str):
            raise TaskpackValidationError(f"{field_name} must contain only strings")
    return items


def _string_dict(value, field_name):
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise TaskpackValidationError(f"{field_name} must be an object")
    result = {}
    for key, item in value.items():
        if not isinstance(key, str) or not key:
            raise TaskpackValidationError(f"{field_name} keys must be non-empty strings")
        if item is None:
            continue
        text = str(item).strip()
        if text:
            result[key] = text
    return result


def _resolve_blueprint_controller_action_inputs(
    blueprint,
    *,
    project_root,
):
    resolved_blueprint = copy.deepcopy(blueprint)
    resolutions = []
    registry_resolutions = []
    roots = {}

    def authority_root(root_name):
        if root_name in roots:
            return roots[root_name]
        if root_name == "project_root":
            root = Path(project_root).resolve()
        elif root_name == "project_work_root":
            root = _blueprint_project_work_root(project_root)
        else:
            raise TaskpackValidationError(
                "late-bound controller authority root must be "
                "project_root or project_work_root"
            )
        if (
            _taskpack_path_contains_symlink(root)
            or not root.is_dir()
        ):
            raise TaskpackValidationError(
                f"late-bound controller authority root is unsafe: {root}"
            )
        roots[root_name] = root
        return root

    def resolve_binding(binding, *, gate_id, binding_name, directory):
        if not isinstance(binding, dict):
            return binding
        declaration = binding.get("resolve_at_materialization")
        if declaration is None:
            path_value = binding.get("path")
            if isinstance(path_value, str) and Path(
                path_value
            ).expanduser().is_absolute():
                resolved_path = Path(path_value).expanduser().resolve()
                if not _path_is_contained_by(
                    resolved_path,
                    project_root,
                ):
                    raise TaskpackValidationError(
                        f"{gate_id} {binding_name} external authority "
                        "must use resolve_at_materialization"
                    )
            return binding
        if set(binding) != {"resolve_at_materialization"}:
            raise TaskpackValidationError(
                f"{gate_id} {binding_name} late binding must not mix "
                "resolved fields"
            )
        if (
            not isinstance(declaration, dict)
            or set(declaration) != {
                "authority_root",
                "relative_path",
            }
        ):
            raise TaskpackValidationError(
                f"{gate_id} {binding_name} late binding is invalid"
            )
        root_name = declaration.get("authority_root")
        relative_value = declaration.get("relative_path")
        relative_path = Path(relative_value) if isinstance(
            relative_value,
            str,
        ) else None
        if (
            relative_path is None
            or relative_path.is_absolute()
            or not relative_path.parts
            or any(
                part in {"", ".", ".."}
                for part in relative_path.parts
            )
        ):
            raise TaskpackValidationError(
                f"{gate_id} {binding_name} late-bound path must be "
                "a normalized relative path"
            )
        root = authority_root(root_name)
        requested = root / relative_path
        if _taskpack_path_contains_symlink(requested):
            raise TaskpackValidationError(
                f"{gate_id} {binding_name} late-bound path is unsafe"
            )
        path = requested.resolve()
        _require_contained_path(
            path,
            root,
            f"{gate_id} {binding_name} late-bound path",
        )
        available = path.is_dir() if directory else path.is_file()
        if not available:
            raise TaskpackValidationError(
                f"{gate_id} {binding_name} late-bound artifact does "
                f"not exist: {path}"
            )
        if directory:
            manifest_path = path / "manifest.json"
            if (
                _taskpack_path_contains_symlink(manifest_path)
                or not manifest_path.is_file()
            ):
                raise TaskpackValidationError(
                    f"{gate_id} {binding_name} frozen taskpack "
                    "manifest is missing or unsafe"
                )
            manifest = _read_json(manifest_path)
            digest = manifest.get("digest_sha256")
            verify_frozen_taskpack_digest(path, digest)
            resolved = {
                "path": str(path),
                "digest_sha256": digest,
            }
            digest_field = "digest_sha256"
        else:
            digest = _sha256_file(path)
            resolved = {
                "path": str(path),
                "sha256": digest,
            }
            digest_field = "sha256"
        resolutions.append(
            {
                "gate_id": gate_id,
                "binding": binding_name,
                "authority_root": root_name,
                "relative_path": relative_path.as_posix(),
                "resolved_path": str(path),
                "digest_field": digest_field,
                "digest": digest,
            }
        )
        return resolved

    for gate in resolved_blueprint.get("post_backlog_gates", []):
        if not isinstance(gate, dict):
            continue
        gate_id = gate.get("gate_id") or "<unknown>"
        action_input = gate.get("controller_action_input")
        configuration = (
            action_input.get("configuration")
            if isinstance(action_input, dict)
            else None
        )
        if not isinstance(configuration, dict):
            continue
        bindings = configuration.get("authority_artifacts")
        if isinstance(bindings, dict):
            for name, binding in list(bindings.items()):
                bindings[name] = resolve_binding(
                    binding,
                    gate_id=gate_id,
                    binding_name=f"authority_artifacts.{name}",
                    directory=False,
                )
        if "direct_taskpack" in configuration:
            configuration["direct_taskpack"] = resolve_binding(
                configuration["direct_taskpack"],
                gate_id=gate_id,
                binding_name="direct_taskpack",
                directory=True,
            )
        if gate_id == "P2-08":
            contract = resolved_blueprint.get("contract")
            expected_protocol_sha256 = (
                contract.get("protocol_sha256")
                if isinstance(contract, dict)
                else None
            )
            protocol_binding = (
                bindings.get("protocol_template")
                if isinstance(bindings, dict)
                else None
            )
            protocol_path = (
                protocol_binding.get("path")
                if isinstance(protocol_binding, dict)
                else None
            )
            if (
                expected_protocol_sha256 is not None
                and isinstance(protocol_path, str)
            ):
                if (
                    not re.fullmatch(
                        r"[0-9a-f]{64}",
                        str(expected_protocol_sha256),
                    )
                    or _sha256_json(_read_json(protocol_path))
                    != expected_protocol_sha256
                ):
                    raise TaskpackValidationError(
                        "contract.protocol_sha256 does not match the "
                        "canonical protocol template"
                    )
        capability_evidence = configuration.get("capability_evidence")
        if (
            isinstance(capability_evidence, dict)
            and "resolve_from_registry" in capability_evidence
        ):
            if (
                gate_id != "P2-08"
                or not isinstance(action_input, dict)
                or action_input.get("action") != "promote_readiness"
                or set(capability_evidence) != {"resolve_from_registry"}
            ):
                raise TaskpackValidationError(
                    "capability evidence registry binding is only valid "
                    "for the P2-08 readiness promotion gate"
                )
            declaration = capability_evidence["resolve_from_registry"]
            from .experiment_gates import (
                Phase2GateError,
                READINESS_CAPABILITY_REGISTRY_VERSION,
                build_readiness_capability_evidence,
            )

            if (
                not isinstance(declaration, dict)
                or set(declaration) != {"registry_version"}
                or declaration.get("registry_version")
                != READINESS_CAPABILITY_REGISTRY_VERSION
            ):
                raise TaskpackValidationError(
                    "capability evidence registry binding is invalid"
                )
            contract = resolved_blueprint.get("contract")
            candidate_commit = (
                contract.get("candidate_source_commit")
                if isinstance(contract, dict)
                else None
            )
            if not isinstance(candidate_commit, str) or not candidate_commit:
                raise TaskpackValidationError(
                    "contract.candidate_source_commit is required for "
                    "capability evidence registry resolution"
                )
            try:
                generated_evidence = build_readiness_capability_evidence(
                    project_root,
                    candidate_commit,
                )
            except Phase2GateError as exc:
                raise TaskpackValidationError(
                    "capability evidence registry resolution failed: "
                    f"{exc}"
                ) from exc
            configuration["capability_evidence"] = generated_evidence
            registry_resolutions.append(
                {
                    "gate_id": gate_id,
                    "binding": "capability_evidence",
                    "registry_version": (
                        READINESS_CAPABILITY_REGISTRY_VERSION
                    ),
                    "candidate_source_commit": candidate_commit,
                    "capability_count": len(generated_evidence),
                    "test_count": sum(
                        len(entries)
                        for entries in generated_evidence.values()
                    ),
                    "evidence_sha256": _sha256_json(
                        generated_evidence
                    ),
                }
            )
    gates_by_id = {
        gate.get("gate_id"): gate
        for gate in resolved_blueprint.get("post_backlog_gates", [])
        if isinstance(gate, dict)
    }
    readiness_gate = gates_by_id.get("P2-08")
    live_gate = gates_by_id.get("P2-09")
    if isinstance(readiness_gate, dict) and isinstance(live_gate, dict):
        readiness_configuration = readiness_gate.get(
            "controller_action_input",
            {},
        ).get("configuration", {})
        live_configuration = live_gate.get(
            "controller_action_input",
            {},
        ).get("configuration", {})
        protocol_binding = readiness_configuration.get(
            "authority_artifacts",
            {},
        ).get("protocol_template")
        protocol_path = (
            protocol_binding.get("path")
            if isinstance(protocol_binding, dict)
            else None
        )
        if isinstance(protocol_path, str):
            from .experiment_gates import (
                Phase2GateError,
                expected_live_calibration_repeat_mode,
            )

            try:
                expected_repeat_mode = (
                    expected_live_calibration_repeat_mode(
                        _read_json(protocol_path)
                    )
                )
            except Phase2GateError as exc:
                raise TaskpackValidationError(str(exc)) from exc
            if live_configuration.get("repeat_mode") != expected_repeat_mode:
                raise TaskpackValidationError(
                    "P2-09 repeat_mode does not match the "
                    "counterbalanced protocol order"
                )
    return resolved_blueprint, sorted(
        resolutions,
        key=lambda item: (item["gate_id"], item["binding"]),
    ), sorted(
        registry_resolutions,
        key=lambda item: (item["gate_id"], item["binding"]),
    )


def _blueprint_project_work_root(project_root):
    project_root = Path(project_root).resolve()
    profile_path = project_root / ".agentteam" / "profile.json"
    if (
        _taskpack_path_contains_symlink(profile_path)
        or not profile_path.is_file()
    ):
        raise TaskpackValidationError(
            "project profile is required for project_work_root "
            "authority resolution"
        )
    profile = _read_json(profile_path)
    work_root = (
        profile.get("work_root")
        if isinstance(profile, dict)
        else None
    )
    if not isinstance(work_root, str) or not work_root.strip():
        raise TaskpackValidationError(
            "project profile work_root is required for authority resolution"
        )
    requested = Path(work_root).expanduser()
    if not requested.is_absolute():
        raise TaskpackValidationError(
            "project profile work_root must be absolute"
        )
    if _taskpack_path_contains_symlink(requested):
        raise TaskpackValidationError(
            "project profile work_root is unsafe"
        )
    return requested.resolve()


def _snapshot_blueprint_controller_authority(
    gates,
    *,
    taskpack_dir,
    resolutions,
):
    gates = copy.deepcopy(gates)
    if not resolutions:
        return gates, []
    gates_by_id = {
        gate.get("gate_id"): gate
        for gate in gates
        if isinstance(gate, dict)
    }
    snapshot_files = []
    for resolution in resolutions:
        gate_id = resolution["gate_id"]
        binding_name = resolution["binding"]
        gate = gates_by_id.get(gate_id)
        action_input = (
            gate.get("controller_action_input")
            if isinstance(gate, dict)
            else None
        )
        configuration = (
            action_input.get("configuration")
            if isinstance(action_input, dict)
            else None
        )
        if not isinstance(configuration, dict):
            raise TaskpackValidationError(
                f"{gate_id} controller authority snapshot is unavailable"
            )
        if binding_name == "direct_taskpack":
            binding = configuration.get("direct_taskpack")
            directory = True
        else:
            prefix = "authority_artifacts."
            if not binding_name.startswith(prefix):
                raise TaskpackValidationError(
                    f"{gate_id} controller authority binding is invalid"
                )
            authority_name = binding_name[len(prefix):]
            bindings = configuration.get("authority_artifacts")
            binding = (
                bindings.get(authority_name)
                if isinstance(bindings, dict)
                else None
            )
            directory = False
        if not isinstance(binding, dict):
            raise TaskpackValidationError(
                f"{gate_id} {binding_name} controller authority is invalid"
            )
        source_path = Path(binding["path"]).resolve()
        snapshot_key = hashlib.sha256(
            f"{gate_id}\0{binding_name}".encode("utf-8")
        ).hexdigest()[:24]
        snapshot_root = (
            Path(taskpack_dir)
            / "controller_authority"
            / snapshot_key
        )
        if (
            binding_name
            == "authority_artifacts.deterministic_calibration_request"
        ):
            closure_snapshot = (
                _snapshot_calibration_request_closure(
                    source_path,
                    snapshot_root,
                    binding["sha256"],
                )
            )
            if closure_snapshot is not None:
                snapshot_path, closure = closure_snapshot
                binding["path"] = snapshot_path.relative_to(
                    taskpack_dir
                ).as_posix()
                resolution["calibration_closure"] = closure
            else:
                snapshot_path = snapshot_root / "artifact"
                _copy_digest_verified_file(
                    source_path,
                    snapshot_path,
                    binding["sha256"],
                )
                binding["path"] = snapshot_path.relative_to(
                    taskpack_dir
                ).as_posix()
        elif directory:
            snapshot_path = snapshot_root / "taskpack"
            shutil.copytree(
                source_path,
                snapshot_path,
                symlinks=True,
            )
            verify_frozen_taskpack_digest(
                snapshot_path,
                binding["digest_sha256"],
            )
            binding["path"] = snapshot_path.relative_to(
                taskpack_dir
            ).as_posix()
        else:
            snapshot_path = snapshot_root / "artifact"
            _copy_digest_verified_file(
                source_path,
                snapshot_path,
                binding["sha256"],
            )
            binding["path"] = snapshot_path.relative_to(
                taskpack_dir
            ).as_posix()
        for path in snapshot_root.rglob("*"):
            if path.is_symlink():
                raise TaskpackValidationError(
                    f"{gate_id} {binding_name} authority snapshot "
                    "contains a symlink"
                )
            if path.is_file():
                snapshot_files.append(
                    path.relative_to(taskpack_dir).as_posix()
                )
    return gates, sorted(snapshot_files)


def _snapshot_calibration_request_closure(
    request_path,
    snapshot_root,
    expected_sha256,
):
    request_bytes = request_path.read_bytes()
    if hashlib.sha256(request_bytes).hexdigest() != expected_sha256:
        raise TaskpackValidationError(
            "deterministic calibration request changed before snapshot"
        )
    try:
        request = json.loads(request_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise TaskpackValidationError(
            "deterministic calibration request is invalid"
        ) from exc
    if (
        request.get("schema_version")
        != "phase2_deterministic_calibration_request.v1"
    ):
        return None
    authority_values = request.get("authority_roots")
    if not isinstance(authority_values, list) or not authority_values:
        raise TaskpackValidationError(
            "deterministic calibration authority roots are invalid"
        )
    source_roots = []
    for value in authority_values:
        source_root = _calibration_source_path(
            request_path.parent,
            value,
        )
        if (
            _taskpack_path_contains_symlink(source_root)
            or not source_root.is_dir()
            or _path_is_contained_by(snapshot_root, source_root)
            or _path_is_contained_by(source_root, snapshot_root)
        ):
            raise TaskpackValidationError(
                "deterministic calibration authority root is unsafe"
            )
        source_roots.append(source_root)
    required_paths = [
        request_path,
        _calibration_source_path(
            request_path.parent,
            request.get("protocol_path"),
        ),
        _calibration_source_path(
            request_path.parent,
            request.get("projection_root"),
        ),
    ]
    fixture_roots = request.get("fixture_roots")
    if not isinstance(fixture_roots, dict):
        raise TaskpackValidationError(
            "deterministic calibration fixture roots are invalid"
        )
    required_paths.extend(
        _calibration_source_path(request_path.parent, value)
        for value in fixture_roots.values()
    )
    mappings = []
    for index, source_root in enumerate(source_roots):
        destination_root = (
            snapshot_root / "calibration-closure" / f"root-{index}"
        )
        destination_root.mkdir(parents=True, exist_ok=False)
        mappings.append(
            {
                "source_root": str(source_root),
                "snapshot_root": destination_root.relative_to(
                    snapshot_root.parent.parent
                ).as_posix(),
            }
        )
    for source in required_paths:
        if not any(
            _path_is_contained_by(source, root)
            for root in source_roots
        ):
            raise TaskpackValidationError(
                "deterministic calibration dependency is outside "
                "its authority roots"
            )
    for index, source_root in enumerate(source_roots):
        destination_root = (
            snapshot_root
            / "calibration-closure"
            / f"root-{index}"
        )
        _copy_calibration_dependency(
            source_root,
            destination_root,
        )
    for mapping in mappings:
        root = (
            snapshot_root.parent.parent
            / mapping["snapshot_root"]
        )
        mapping["tree_sha256"] = _digest_directory_tree(root)
    request_root_index = next(
        index
        for index, root in enumerate(source_roots)
        if _path_is_contained_by(request_path, root)
    )
    request_snapshot = (
        snapshot_root
        / "calibration-closure"
        / f"root-{request_root_index}"
        / request_path.relative_to(source_roots[request_root_index])
    )
    if _sha256_file(request_snapshot) != expected_sha256:
        raise TaskpackValidationError(
            "deterministic calibration request snapshot digest mismatch"
        )
    return request_snapshot, {
        "request_origin_path": str(request_path),
        "path_mappings": mappings,
    }


def _calibration_source_path(root, value):
    if not isinstance(value, str) or not value:
        raise TaskpackValidationError(
            "deterministic calibration dependency path is invalid"
        )
    requested = Path(value).expanduser()
    if not requested.is_absolute():
        requested = root / requested
    if _taskpack_path_contains_symlink(requested):
        raise TaskpackValidationError(
            "deterministic calibration dependency path is unsafe"
        )
    resolved = requested.resolve()
    if not resolved.exists():
        raise TaskpackValidationError(
            "deterministic calibration dependency is unavailable"
        )
    return resolved


def _copy_calibration_dependency(source, destination):
    if source.is_dir():
        shutil.copytree(
            source,
            destination,
            symlinks=True,
            dirs_exist_ok=True,
        )
    elif source.is_file():
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination, follow_symlinks=False)
    else:
        raise TaskpackValidationError(
            "deterministic calibration dependency is not regular"
        )
    inspected = destination if destination.is_dir() else destination.parent
    for path in inspected.rglob("*"):
        if path.is_symlink():
            raise TaskpackValidationError(
                "deterministic calibration closure contains a symlink"
            )


def _digest_directory_tree(root):
    root = Path(root)
    entries = []
    for path in sorted(root.rglob("*")):
        metadata = path.lstat()
        if stat.S_ISDIR(metadata.st_mode):
            continue
        elif stat.S_ISREG(metadata.st_mode):
            content_digest = hashlib.sha256()
            content_size = 0
            flags = os.O_RDONLY
            if hasattr(os, "O_NOFOLLOW"):
                flags |= os.O_NOFOLLOW
            try:
                descriptor = os.open(path, flags)
            except OSError as exc:
                raise TaskpackValidationError(
                    "deterministic calibration closure file is unsafe"
                ) from exc
            with os.fdopen(descriptor, "rb") as stream:
                opened = os.fstat(stream.fileno())
                if (
                    not stat.S_ISREG(opened.st_mode)
                    or opened.st_dev != metadata.st_dev
                    or opened.st_ino != metadata.st_ino
                ):
                    raise TaskpackValidationError(
                        "deterministic calibration closure changed "
                        "during digest"
                    )
                while True:
                    chunk = stream.read(1024 * 1024)
                    if not chunk:
                        break
                    content_size += len(chunk)
                    content_digest.update(chunk)
            entries.append(
                {
                    "path": path.relative_to(root).as_posix(),
                    "size": content_size,
                    "content_sha256": content_digest.hexdigest(),
                }
            )
        else:
            raise TaskpackValidationError(
                "deterministic calibration closure contains a symlink "
                "or special file"
            )
    return _sha256_json(
        {
            "schema_version": "calibration_closure_tree.v1",
            "entry_count": len(entries),
            "entries": entries,
        }
    )


def _copy_digest_verified_file(source_path, destination_path, expected_sha256):
    destination_path.parent.mkdir(parents=True, exist_ok=False)
    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    try:
        descriptor = os.open(source_path, flags)
    except OSError as exc:
        raise TaskpackValidationError(
            f"controller authority snapshot source is unsafe: {source_path}"
        ) from exc
    digest = hashlib.sha256()
    try:
        with os.fdopen(descriptor, "rb") as source, destination_path.open(
            "xb",
        ) as destination:
            while True:
                chunk = source.read(1024 * 1024)
                if not chunk:
                    break
                digest.update(chunk)
                destination.write(chunk)
    except Exception:
        destination_path.unlink(missing_ok=True)
        raise
    if digest.hexdigest() != expected_sha256:
        destination_path.unlink(missing_ok=True)
        raise TaskpackValidationError(
            "controller authority changed while creating its snapshot"
        )


def _resolve_companion_artifact_path(taskpack_dir, value, field_name):
    if not isinstance(value, str) or not value:
        raise TaskpackValidationError(f"{field_name} must be a relative path string")

    path = Path(value)
    if path.is_absolute():
        raise TaskpackValidationError(f"{field_name} must be relative to the taskpack directory")

    resolved = (taskpack_dir / path).resolve()
    _require_contained_path(resolved, taskpack_dir, field_name)
    return resolved


def _require_contained_path(path, root, field_name):
    try:
        path.relative_to(root)
    except ValueError as exc:
        raise TaskpackValidationError(f"{field_name} must stay inside {root}") from exc


def _path_is_contained_by(path, root):
    try:
        Path(path).relative_to(root)
    except ValueError:
        return False
    return True


def _validate_controller_action_authority(
    project_root,
    gates,
    *,
    taskpack_root=None,
):
    project_root = Path(project_root).resolve()
    allowed_roots = [project_root]
    if taskpack_root is not None:
        taskpack_root = Path(taskpack_root).resolve()
        allowed_roots.append(taskpack_root)
    else:
        try:
            work_root = _blueprint_project_work_root(project_root)
        except TaskpackValidationError:
            work_root = None
        if work_root is not None:
            allowed_roots.append(work_root)
    if not isinstance(gates, list):
        raise TaskpackValidationError(
            "controller action authority requires gate declarations"
        )

    def authority_path(value, label, *, directory=False):
        if not isinstance(value, str) or not value:
            raise TaskpackValidationError(
                f"{label} path must be non-empty"
            )
        requested = Path(value).expanduser()
        if not requested.is_absolute():
            requested = (taskpack_root or project_root) / requested
        if _taskpack_path_contains_symlink(requested):
            raise TaskpackValidationError(
                f"{label} path is unsafe"
            )
        resolved = requested.resolve()
        if not any(
            _path_is_contained_by(resolved, root)
            for root in allowed_roots
        ):
            raise TaskpackValidationError(
                f"{label} must stay inside an approved authority root"
            )
        available = (
            resolved.is_dir() if directory else resolved.is_file()
        )
        if not available:
            raise TaskpackValidationError(
                f"{label} does not exist: {resolved}"
            )
        return resolved

    for gate in gates:
        if not isinstance(gate, dict):
            raise TaskpackValidationError(
                "controller gate declaration must be an object"
            )
        gate_id = gate.get("gate_id") or "<unknown>"
        try:
            from .experiment_gates import resolve_gate_spec

            gate_spec = resolve_gate_spec(gate)
        except Exception as exc:
            raise TaskpackValidationError(
                f"{gate_id} controller registry validation failed: {exc}"
            ) from exc
        if not gate_spec.action_required:
            continue
        action_input = gate.get("controller_action_input")
        configuration = (
            action_input.get("configuration")
            if isinstance(action_input, dict)
            else None
        )
        if not isinstance(configuration, dict):
            raise TaskpackValidationError(
                f"{gate_id} controller action configuration is invalid"
            )
        bindings = configuration.get("authority_artifacts", {})
        if not isinstance(bindings, dict):
            raise TaskpackValidationError(
                f"{gate_id} authority artifact inventory is invalid"
            )
        for name, binding in bindings.items():
            if not isinstance(binding, dict):
                raise TaskpackValidationError(
                    f"{gate_id} {name} authority binding is invalid"
                )
            path = authority_path(
                binding.get("path"),
                f"{gate_id} {name} authority",
            )
            digest = binding.get("sha256")
            if (
                not isinstance(digest, str)
                or not re.fullmatch(r"[0-9a-f]{64}", digest)
                or hashlib.sha256(path.read_bytes()).hexdigest()
                != digest
            ):
                raise TaskpackValidationError(
                    f"{gate_id} {name} authority digest mismatch"
                )
        direct_taskpack = configuration.get("direct_taskpack")
        if direct_taskpack is not None:
            if not isinstance(direct_taskpack, dict):
                raise TaskpackValidationError(
                    f"{gate_id} direct taskpack binding is invalid"
                )
            path = authority_path(
                direct_taskpack.get("path"),
                f"{gate_id} direct taskpack",
                directory=True,
            )
            digest = direct_taskpack.get("digest_sha256")
            try:
                verify_frozen_taskpack_digest(path, digest)
            except TaskpackValidationError as exc:
                raise TaskpackValidationError(
                    f"{gate_id} direct taskpack digest mismatch: {exc}"
                ) from exc


def _taskpack_path_contains_symlink(path):
    path = Path(path).expanduser()
    if not path.is_absolute():
        path = Path.cwd() / path
    current = Path(path.anchor)
    for part in path.parts[1:]:
        current = current / part
        if current.is_symlink():
            return True
    return False


def _validate_agent_pool(agent_pool, errors, *, allow_empty=False):
    idle_agent_roles = set()
    if not isinstance(agent_pool, dict):
        errors.append("agent_pool must be an object")
        return idle_agent_roles

    if not _is_non_empty_string(agent_pool.get("scheduler_agent_id")):
        errors.append("agent_pool.scheduler_agent_id must be a non-empty string")

    agents = agent_pool.get("agents")
    if not isinstance(agents, list):
        errors.append("agent_pool.agents must be a non-empty list")
        return idle_agent_roles
    if not agents:
        if not allow_empty:
            errors.append("agent_pool.agents must be a non-empty list")
        return idle_agent_roles

    _validate_role_runtime_profiles(agent_pool.get("role_runtime_profiles"), errors)
    _validate_model_routing_policy(agent_pool.get("model_routing_policy"), errors)
    _validate_optional_role_object_map(agent_pool.get("role_prompt_contracts"), "role_prompt_contracts", errors)
    _validate_optional_role_object_map(agent_pool.get("role_context_packages"), "role_context_packages", errors)

    for index, agent in enumerate(agents):
        label = f"agent_pool.agents[{index}]"
        if not isinstance(agent, dict):
            errors.append(f"{label} must be an object")
            continue
        for field_name in ["agent_id", "role", "status", "inbox_path", "outbox_path"]:
            if not _is_non_empty_string(agent.get(field_name)):
                errors.append(f"{label}.{field_name} must be a non-empty string")
        if "runtime_profile" in agent:
            _validate_taskpack_runtime_profile(agent.get("runtime_profile"), f"{label}.runtime_profile", errors)
        if agent.get("status") == "idle" and _is_non_empty_string(agent.get("role")):
            idle_agent_roles.add(agent["role"])
    return idle_agent_roles


def _validate_role_runtime_profiles(role_runtime_profiles, errors):
    if role_runtime_profiles is None:
        return
    if not isinstance(role_runtime_profiles, dict):
        errors.append("role_runtime_profiles must be an object")
        return

    for role, profile in role_runtime_profiles.items():
        label = f"role_runtime_profiles[{role}]"
        if not isinstance(profile, dict):
            errors.append(f"{label} must be an object")
            continue

        _validate_taskpack_runtime_profile(profile, label, errors)


def _validate_model_routing_policy(policy, errors):
    if policy is None:
        return
    try:
        validate_model_routing_policy(policy)
    except ValueError as exc:
        errors.append(str(exc))


def _validate_taskpack_runtime_profile(profile, label, errors):
    if not isinstance(profile, dict):
        errors.append(f"{label} must be an object")
        return

    adapter = profile.get("adapter")
    if adapter is not None and adapter not in TASKPACK_TRANSLATABLE_RUNTIME_BACKENDS:
        errors.append(f"{label}.adapter must be fake or codex")

    if "command" in profile:
        errors.append(f"{label}.command is not allowed in taskpacks")

    timeout_seconds = profile.get("timeout_seconds")
    if timeout_seconds is not None:
        if not isinstance(timeout_seconds, int) or timeout_seconds < 1:
            errors.append(f"{label}.timeout_seconds must be an integer >= 1")

    model = profile.get("model")
    if model is not None and not _is_non_empty_string(model):
        errors.append(f"{label}.model must be a non-empty string")

    reasoning_profile = profile.get("reasoning_profile")
    if reasoning_profile is not None and not _is_non_empty_string(
        reasoning_profile
    ):
        errors.append(
            f"{label}.reasoning_profile must be a non-empty string"
        )

    sandbox = profile.get("sandbox")
    if sandbox is not None and not _is_non_empty_string(sandbox):
        errors.append(f"{label}.sandbox must be a non-empty string")


def _validate_optional_artifact_paths(
    value,
    field_name,
    errors,
    *,
    allow_whitespace=True,
):
    if value is None:
        return
    if not isinstance(value, list):
        errors.append(f"{field_name} must be a list")
        return
    for item in value:
        if not isinstance(item, str) or not item.strip():
            errors.append(f"{field_name} entries must be non-empty strings")
            continue
        if not allow_whitespace and any(
            character.isspace() for character in item
        ):
            errors.append(
                f"{field_name} entries must be artifact paths without whitespace: {item}"
            )
            continue
        path = Path(item)
        if path.is_absolute():
            errors.append(f"{field_name} entries must be repository-relative: {item}")
        elif _write_scope_escapes_repository(path):
            errors.append(f"{field_name} entries must stay inside repository: {item}")


def _normalize_repo_relative_artifact_path(value, field_name):
    path = _optional_non_empty_string(value, field_name)
    errors = []
    _validate_optional_artifact_paths([path], field_name, errors)
    if errors:
        raise TaskpackValidationError("; ".join(errors))
    return path


def _validate_optional_role_object_map(value, field_name, errors):
    if value is None:
        return
    if not isinstance(value, dict):
        errors.append(f"{field_name} must be an object")
        return

    for role, role_value in value.items():
        if not isinstance(role_value, dict):
            errors.append(f"{field_name}[{role}] must be an object")


def _build_taskpack_artifact_inventory(taskpack_dir):
    taskpack_dir = Path(taskpack_dir).resolve()
    taskpack_path = taskpack_dir / "taskpack.yaml"
    taskpack = _read_json(taskpack_path)
    if not isinstance(taskpack, dict):
        raise TaskpackValidationError("taskpack must be an object")
    files = taskpack.get("files", {})
    if not isinstance(files, dict):
        raise TaskpackValidationError("taskpack files must be an object")

    artifacts = [
        taskpack_path,
        _resolve_companion_artifact_path(
            taskpack_dir, files.get("agent_pool", "agent_pool.json"), "files.agent_pool"
        ),
        _resolve_companion_artifact_path(taskpack_dir, files.get("backlog", "backlog.json"), "files.backlog"),
        _resolve_companion_artifact_path(
            taskpack_dir, files.get("verification", "verification.json"), "files.verification"
        ),
        taskpack_dir / "README.md",
    ]
    materialization_manifest = (
        taskpack_dir / "materialization_manifest.json"
    )
    if materialization_manifest.exists() or materialization_manifest.is_symlink():
        artifacts.append(materialization_manifest)
    controller_authority = files.get("controller_authority", [])
    if not isinstance(controller_authority, list) or any(
        not isinstance(item, str) or not item
        for item in controller_authority
    ):
        raise TaskpackValidationError(
            "files.controller_authority must be a list of relative paths"
        )
    artifacts.extend(
        _resolve_companion_artifact_path(
            taskpack_dir,
            item,
            "files.controller_authority",
        )
        for item in controller_authority
    )

    inventory = []
    seen_relative_paths = set()
    for source_path in artifacts:
        source_path = Path(source_path)
        try:
            unresolved_relative_path = source_path.relative_to(taskpack_dir)
        except ValueError as exc:
            raise TaskpackValidationError(f"taskpack artifact must stay inside taskpack: {source_path}") from exc
        if source_path.is_symlink():
            raise TaskpackValidationError(
                f"taskpack artifact must not be a symlink: {unresolved_relative_path.as_posix()}"
            )
        relative_path = source_path.resolve().relative_to(taskpack_dir)
        if relative_path in seen_relative_paths:
            raise TaskpackValidationError(f"duplicate taskpack artifact path: {relative_path.as_posix()}")
        seen_relative_paths.add(relative_path)
        inventory.append((relative_path, source_path))
    return inventory


def _validate_taskpack_artifact_inventory(taskpack_dir, inventory):
    taskpack_dir = Path(taskpack_dir).resolve()
    inventory_paths = {relative_path for relative_path, _source_path in inventory}

    for relative_path, source_path in inventory:
        if not source_path.exists():
            raise TaskpackValidationError(f"taskpack artifact is missing: {relative_path.as_posix()}")
        if source_path.is_symlink():
            raise TaskpackValidationError(f"taskpack artifact must not be a symlink: {relative_path.as_posix()}")
        if not source_path.is_file():
            raise TaskpackValidationError(f"taskpack artifact must be a regular file: {relative_path.as_posix()}")

    for path in taskpack_dir.rglob("*"):
        relative_path = path.relative_to(taskpack_dir)
        if path.is_symlink():
            raise TaskpackValidationError(f"taskpack directory must not contain symlinks: {relative_path.as_posix()}")
        if path.is_file() and relative_path not in inventory_paths:
            raise TaskpackValidationError(f"unexpected taskpack artifact: {relative_path.as_posix()}")


def _validate_frozen_taskpack_inventory(taskpack_dir, inventory):
    taskpack_dir = Path(taskpack_dir).resolve()
    expected = {
        relative_path for relative_path, _source_path in inventory
    } | {Path("manifest.json")}
    for path in taskpack_dir.rglob("*"):
        relative_path = path.relative_to(taskpack_dir)
        if path.is_symlink():
            raise TaskpackValidationError(
                "frozen taskpack directory must not contain symlinks: "
                f"{relative_path.as_posix()}"
            )
        if path.is_file() and relative_path not in expected:
            raise TaskpackValidationError(
                "unexpected frozen taskpack artifact: "
                f"{relative_path.as_posix()}"
            )


def _validated_trusted_project_root(project_root):
    root = Path(project_root).resolve(strict=True)
    if not root.is_dir() or not _is_git_repo(root):
        raise TaskpackValidationError(
            "trusted project root must be a git repository"
        )
    return root


def _rebase_taskpack_command(command, source_root, target_root):
    source_root = Path(source_root).resolve()
    target_root = Path(target_root).resolve()
    rebased = []
    for argument in command:
        candidate = Path(argument)
        if not candidate.is_absolute():
            rebased.append(argument)
            continue
        try:
            relative = candidate.resolve(strict=False).relative_to(
                source_root
            )
        except ValueError:
            rebased.append(argument)
        else:
            rebased.append(str(target_root / relative))
    return rebased


def _write_scope_is_repository_root(scope_path):
    return scope_path == Path(".") or not scope_path.parts


def _write_scope_is_root_wide_glob(scope_path):
    parts = tuple(part for part in scope_path.parts if part != ".")
    return parts in {("*",), ("**",), ("**", "*")}


def _write_scope_has_root_prefix_wildcard(scope_path):
    parts = tuple(part for part in scope_path.parts if part != ".")
    return bool(parts) and ("*" in parts[0] or "?" in parts[0])


def _write_scope_escapes_repository(scope_path):
    if any(part == ".." for part in scope_path.parts):
        return True

    repository_root = Path("/__agentteam_repository_root__").resolve()
    try:
        (repository_root / scope_path).resolve().relative_to(repository_root)
    except ValueError:
        return True
    return False


def _is_git_repo(path):
    completed = subprocess.run(
        ["git", "rev-parse", "--is-inside-work-tree"],
        cwd=path,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    return completed.returncode == 0 and completed.stdout.strip() == "true"


def _validate_dependency_graph(dependency_graph, task_ids, errors):
    for task_id, dependencies in dependency_graph.items():
        for dependency in dependencies:
            if dependency not in task_ids:
                errors.append(f"{task_id} depends_on references unknown task_id: {dependency}")

    cycle = _find_dependency_cycle(dependency_graph, task_ids)
    if cycle:
        errors.append(f"depends_on cycle detected: {' -> '.join(cycle)}")


def _find_dependency_cycle(dependency_graph, task_ids):
    visiting = set()
    visited = set()
    stack = []

    def visit(task_id):
        if task_id in visiting:
            return stack[stack.index(task_id) :] + [task_id]
        if task_id in visited:
            return None

        visiting.add(task_id)
        stack.append(task_id)
        for dependency in dependency_graph.get(task_id, []):
            if dependency in task_ids:
                cycle = visit(dependency)
                if cycle:
                    return cycle
        stack.pop()
        visiting.remove(task_id)
        visited.add(task_id)
        return None

    for task_id in dependency_graph:
        cycle = visit(task_id)
        if cycle:
            return cycle
    return None


def _digest_taskpack_files(taskpack_dir, relative_paths):
    hasher = hashlib.sha256()
    for relative_path in relative_paths:
        path = Path(taskpack_dir) / relative_path
        path_key = relative_path.as_posix()
        hasher.update(path_key.encode("utf-8"))
        hasher.update(b"\0")
        hasher.update(path.read_bytes())
        hasher.update(b"\0")
    return hasher.hexdigest()


def _slugify(value):
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug[:80].strip("-") or "taskpack"


def _write_json(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _read_json(path):
    path = Path(path)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise TaskpackValidationError(f"invalid json in {path.name}: {exc.msg}") from exc


def _render_readme(taskpack, backlog, verification):
    lines = [
        f"# {taskpack['taskpack_id']}",
        "",
        f"Goal: {taskpack['goal']}",
        "",
        f"Original goal: {taskpack.get('original_goal') or taskpack['goal']}",
        "",
        f"Goal kind: `{taskpack.get('goal_kind') or classify_goal_kind(taskpack.get('original_goal') or taskpack['goal'])}`",
        "",
        f"Project root: `{taskpack['project_root']}`",
        "",
    ]
    for task in backlog["items"]:
        lines.extend(
            [
                f"Task: `{task['task_id']}`",
                "",
                f"Role: `{task.get('required_role') or 'not specified'}`",
                "",
                f"Depends on: `{json.dumps(task.get('depends_on', []), sort_keys=True)}`",
                "",
                f"Work type: `{task.get('work_type') or 'not specified'}`",
                "",
                f"Goal alignment: {task.get('goal_alignment') or 'not specified'}",
                "",
                f"Required deliverables: `{json.dumps(task.get('required_deliverables', []), sort_keys=True)}`",
                "",
                f"Read scope: `{json.dumps(task['read_scope'], sort_keys=True)}`",
                "",
                f"Write scope: `{json.dumps(task['write_scope'], sort_keys=True)}`",
                "",
            ]
        )
    post_backlog_gates = taskpack.get("post_backlog_gates")
    if isinstance(post_backlog_gates, list) and post_backlog_gates:
        lines.extend(["Post-backlog gates (declared, not yet passed):", ""])
        for gate in post_backlog_gates:
            lines.extend(
                [
                    f"Gate: `{gate.get('gate_id') or 'unknown'}`",
                    "",
                    f"Depends on: `{json.dumps(gate.get('depends_on', []), sort_keys=True)}`",
                    "",
                ]
            )
    verification_commands = _taskpack_verification_commands(verification)
    final_candidate_command = verification_commands["final_candidate"]
    if final_candidate_command is None:
        lines.extend(
            [
                f"Verification: `{json.dumps(verification_commands['task_delta'])}`",
                "",
            ]
        )
    else:
        lines.extend(
            [
                "Task-delta verification: "
                f"`{json.dumps(verification_commands['task_delta'])}`",
                "",
                "Final-candidate verification: "
                f"`{json.dumps(final_candidate_command)}`",
                "",
            ]
        )
    return "\n".join(lines)
