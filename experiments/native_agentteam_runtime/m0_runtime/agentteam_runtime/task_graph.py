"""Rebuildable execution and goal views over the existing backlog authority."""

import json
from copy import deepcopy
from graphlib import CycleError, TopologicalSorter
from pathlib import Path

from .experiment_contract import canonical_json_sha256
from .work_units import WORK_UNIT_FIELDS, validate_work_units

TASK_GRAPH_V2 = "task_graph.v2"


_PLAN_FIELDS = (
    "objective",
    "milestone_id",
    "required_role",
    "risk_target",
    "read_scope",
    "write_scope",
    "goal_alignment",
    "acceptance_criteria",
    "acceptance_bindings",
    "input_artifacts",
    "expected_output_artifacts",
    "required_deliverables",
    "task_kind",
    *WORK_UNIT_FIELDS,
)

_V2_EXECUTION_FIELDS = (
    "task_delta_verification_command", "work_type", "review_scope",
)


class TaskGraphError(ValueError):
    pass


def task_graph_contract(backlog, taskpack=None):
    taskpack = taskpack or {}
    authority = taskpack.get("semantic_authority") or {}
    requirements = authority.get("requirements", [])
    contract = {
        "goal": (
            taskpack.get("original_goal") or taskpack.get("goal")
            or backlog.get("goal")
        ),
        "requirements": deepcopy(requirements),
    }
    version = backlog.get("task_graph_schema_version", "task_graph.v1")
    if not isinstance(version, str) or version not in {"task_graph.v1", TASK_GRAPH_V2}:
        raise TaskGraphError("unsupported task_graph_schema_version")
    if version == TASK_GRAPH_V2:
        contract["schema_version"] = version
        contract["semantic_gaps"] = deepcopy(authority.get("semantic_gaps", []))
    elif "requirement_delivery" in backlog:
        raise TaskGraphError("requirement_delivery requires task_graph.v2")
    return contract


def _delivery_rows(rows):
    if not isinstance(rows, list):
        raise TaskGraphError("requirement_delivery must be a list")
    normalized = {}
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"requirement_id", "task_ids", "rationale"}:
            raise TaskGraphError("delivery requires requirement_id, task_ids and rationale")
        identifier, rationale = row["requirement_id"], row["rationale"]
        if not isinstance(identifier, str) or not identifier.strip():
            raise TaskGraphError("delivery requirement_id must be a non-empty string")
        if identifier in normalized:
            raise TaskGraphError(f"duplicate delivery requirement_id: {identifier}")
        if not isinstance(rationale, str) or not rationale.strip() or len(rationale) > 2000:
            raise TaskGraphError("delivery rationale must contain 1-2000 characters")
        members = row["task_ids"]
        if not isinstance(members, list) or not members or not all(
            isinstance(member, str) and member.strip() for member in members
        ) or len(set(members)) != len(members):
            raise TaskGraphError("delivery task_ids must be unique non-empty strings")
        normalized[identifier] = {**deepcopy(row), "task_ids": sorted(members)}
    return normalized


def apply_requirement_delivery(backlog, updates):
    """Apply explicit additive responsibility updates, without mutating the plan."""
    if backlog.get("task_graph_schema_version") != TASK_GRAPH_V2:
        raise TaskGraphError("requirement_delivery requires task_graph.v2")
    current = _delivery_rows(backlog.get("requirement_delivery"))
    for identifier, row in _delivery_rows(updates).items():
        previous = current.get(identifier)
        if previous is not None and not set(previous["task_ids"]).issubset(row["task_ids"]):
            raise TaskGraphError("delivery revision may not remove existing task_ids")
        current[identifier] = row
    candidate = deepcopy(backlog)
    candidate["requirement_delivery"] = [current[key] for key in sorted(current)]
    return candidate


def load_task_graph_contract(backlog_path, backlog):
    backlog_path = Path(backlog_path).resolve()
    for directory in backlog_path.parents:
        path = directory / "taskpack.yaml"
        if not path.is_file():
            continue
        taskpack = json.loads(path.read_text(encoding="utf-8"))
        declared = taskpack.get("files", {}).get("backlog", "backlog.json")
        if (directory / declared).resolve() == backlog_path:
            return task_graph_contract(backlog, taskpack)
    return task_graph_contract(backlog)


class TaskGraph:
    """Scheduling dependencies and requirement contributions are distinct edges."""

    def __init__(self, backlog, *, contract=None, inflight_task_ids=(), decision_ids=None):
        self.contract = deepcopy(contract or task_graph_contract(backlog))
        self.version = self.contract.get("schema_version", "task_graph.v1")
        if not isinstance(self.version, str) or self.version not in {"task_graph.v1", TASK_GRAPH_V2}:
            raise TaskGraphError("unsupported task graph contract version")
        if backlog.get("task_graph_schema_version", "task_graph.v1") != self.version:
            raise TaskGraphError("task graph version conflicts with retained contract")
        self.explicit_delivery = self.version == TASK_GRAPH_V2
        if not self.explicit_delivery and "requirement_delivery" in backlog:
            raise TaskGraphError("requirement_delivery requires task_graph.v2")
        self.requirements = {}
        for requirement in self.contract.get("requirements", []):
            if not isinstance(requirement, dict):
                raise TaskGraphError("task graph requirement must be an object")
            identifier = requirement.get("requirement_id")
            if not isinstance(identifier, str) or not identifier:
                raise TaskGraphError("task graph requirement_id must be a string")
            if identifier in self.requirements:
                raise TaskGraphError(f"duplicate requirement_id: {identifier}")
            self.requirements[identifier] = requirement
        if self.explicit_delivery and not self.requirements:
            raise TaskGraphError("task_graph.v2 requires authorized requirements")
        self.semantic_gaps = deepcopy(self.contract.get("semantic_gaps", []))
        if not isinstance(self.semantic_gaps, list):
            raise TaskGraphError("semantic_gaps must be a list")
        gap_ids = set()
        for gap in self.semantic_gaps:
            if not isinstance(gap, dict) or not isinstance(gap.get("gap_id"), str) or not gap["gap_id"].strip():
                raise TaskGraphError("semantic gap requires gap_id")
            if gap["gap_id"] in gap_ids or gap.get("status") not in {"open", "resolved"}:
                raise TaskGraphError("semantic gap IDs must be unique with open/resolved status")
            gap_ids.add(gap["gap_id"])
            evidence = gap.get("resolution_evidence", [])
            if not isinstance(evidence, list) or not all(isinstance(ref, str) and ref.strip() for ref in evidence):
                raise TaskGraphError("semantic gap resolution_evidence must be a string list")
            if gap["status"] == "open" and gap.get("resolved_by_role") is not None:
                raise TaskGraphError("open semantic gap cannot declare resolved_by_role")
            if gap["status"] == "resolved" and (
                gap.get("resolved_by_role") not in {"operator", "semantic_architecture_agent"}
                or not isinstance(gap.get("resolution_evidence"), list)
                or not gap["resolution_evidence"]
                or not all(isinstance(ref, str) and ref.strip() for ref in gap["resolution_evidence"])
            ):
                raise TaskGraphError("resolved semantic gap requires authorized resolution evidence")
        self.tasks = {}
        for task in backlog.get("items", []):
            if not isinstance(task, dict):
                raise TaskGraphError("task graph task must be an object")
            task_id = task.get("task_id")
            if not isinstance(task_id, str) or not task_id:
                raise TaskGraphError("task graph task_id must be a string")
            if task_id in self.tasks:
                raise TaskGraphError(f"duplicate task_id: {task_id}")
            self.tasks[task_id] = task
        try:
            validate_work_units(list(self.tasks.values()))
        except ValueError as exc:
            raise TaskGraphError(str(exc)) from exc
        self.dependencies = {
            task_id: _references(task, "depends_on")
            for task_id, task in self.tasks.items()
        }
        self.contributions = {
            task_id: _references(task, "requirement_ids")
            for task_id, task in self.tasks.items()
        }
        for task_id, dependencies in self.dependencies.items():
            unknown = set(dependencies).difference(self.tasks)
            if unknown:
                raise TaskGraphError(f"{task_id} unknown dependency: {sorted(unknown)[0]}")
            if self.requirements:
                unknown = set(self.contributions[task_id]).difference(self.requirements)
                if unknown:
                    raise TaskGraphError(
                        f"{task_id} unknown requirement_id: {sorted(unknown)[0]}"
                    )
            if self.explicit_delivery and self.tasks[task_id].get("task_kind") != "decompose_backlog":
                _validate_contribution_bindings(self.tasks[task_id], self.contributions[task_id])
        self.delivery = _delivery_rows(backlog.get("requirement_delivery")) if self.explicit_delivery else {}
        for identifier, row in self.delivery.items():
            if identifier not in self.requirements:
                raise TaskGraphError(f"unknown delivery requirement_id: {identifier}")
            for task_id in row["task_ids"]:
                task = self.tasks.get(task_id)
                if task is None or task.get("task_kind") == "decompose_backlog":
                    raise TaskGraphError(f"unknown or control delivery task: {task_id}")
                if identifier not in self.contributions[task_id] or not any(
                    isinstance(binding, dict)
                    and binding.get("criterion") in task.get("acceptance_criteria", [])
                    and isinstance(binding.get("requirement_ids"), list)
                    and identifier in binding["requirement_ids"]
                    for binding in task.get("acceptance_bindings", [])
                ):
                    raise TaskGraphError(f"{task_id} delivery requires matching requirement and acceptance binding")
        try:
            self.order = list(TopologicalSorter(self.dependencies).static_order())
        except CycleError as exc:
            raise TaskGraphError(f"task dependency cycle: {exc.args[1]}") from exc
        self.decision_ids = decision_ids or {}
        self.inflight = set(inflight_task_ids)
        if self.explicit_delivery and self.inflight.difference(self.tasks):
            raise TaskGraphError("inflight task is absent from the adopted graph")
        self.statuses = {}
        self.unmet_dependencies = {}
        for task_id in self.order:
            task = self.tasks[task_id]
            unmet = [
                dep for dep in self.dependencies[task_id]
                if self.statuses[dep] != "done"
            ]
            self.unmet_dependencies[task_id] = unmet
            if task_id in self.inflight:
                status = "inflight"
            elif task.get("backlog_status") == "done":
                status = "done"
            elif task.get("backlog_status") == "blocked" or task.get("blockers"):
                status = "blocked"
            elif any(
                self.statuses[dep] in {"blocked", "dependency_blocked"}
                for dep in unmet
            ):
                status = "dependency_blocked"
            elif unmet or task.get("backlog_status") != "ready":
                status = "waiting"
            else:
                status = "ready"
            self.statuses[task_id] = status
        # Planner invocations are control work, not revisions to the adopted plan.
        plan = {
            "contract": self.contract,
            "tasks": [
                task_plan_node(self.tasks[task_id], include_execution_contract=self.explicit_delivery)
                for task_id in sorted(self.tasks)
                if self.tasks[task_id].get("task_kind") != "decompose_backlog"
            ],
        }
        if self.explicit_delivery:
            plan["requirement_delivery"] = [self.delivery[key] for key in sorted(self.delivery)]
        self.plan_sha256 = canonical_json_sha256(plan)

    @property
    def open_semantic_gap_ids(self):
        return [gap["gap_id"] for gap in self.semantic_gaps if gap["status"] == "open"]

    @property
    def ready_task_ids(self):
        return [task_id for task_id in self.tasks if self.statuses[task_id] == "ready"
                and (not self.open_semantic_gap_ids
                     or self.tasks[task_id].get("required_role") == "semantic_architecture_agent")]

    @property
    def unassigned_requirement_ids(self):
        if self.explicit_delivery:
            return sorted(set(self.requirements).difference(self.delivery))
        assigned = {
            ref for task_id, refs in self.contributions.items()
            if self.tasks[task_id].get("task_kind") != "decompose_backlog"
            for ref in refs
        }
        return sorted(set(self.requirements).difference(assigned))

    def summary(self):
        counts = {
            status: sum(value == status for value in self.statuses.values())
            for status in ("ready", "waiting", "inflight", "blocked", "dependency_blocked", "done")
        }
        work = [
            task_id for task_id, task in self.tasks.items()
            if task.get("task_kind") != "decompose_backlog"
        ]
        if self.open_semantic_gap_ids:
            goal_status = "blocked"
        elif not work or self.unassigned_requirement_ids:
            goal_status = "planning_gap"
        elif any(self.statuses[item] in {"blocked", "dependency_blocked"} for item in work):
            goal_status = "blocked"
        elif self.explicit_delivery and self.inflight:
            goal_status = "in_progress"
        elif all(self.statuses[item] == "done" for item in work):
            goal_status = "awaiting_acceptance"
        else:
            goal_status = "in_progress"
        return {
            "schema_version": self.version,
            "coverage_mode": "explicit_delivery" if self.explicit_delivery else "legacy_contributions",
            "plan_sha256": self.plan_sha256,
            "task_count": len(self.tasks),
            "dependency_count": sum(map(len, self.dependencies.values())),
            "requirement_count": len(self.requirements),
            "unassigned_requirement_ids": self.unassigned_requirement_ids,
            "open_semantic_gap_ids": self.open_semantic_gap_ids,
            "goal_status": goal_status,
            "acceptance_source": "existing_final_verification_and_milestone_gates",
            "counts": counts,
        }

    def planner_view(self, *, max_nodes=48, excerpt_chars=320):
        if max_nodes < 1 or excerpt_chars < 1:
            raise ValueError("task graph context limits must be positive")
        priority = {
            "blocked": 0, "dependency_blocked": 1, "ready": 2,
            "waiting": 3, "inflight": 4, "done": 5,
        }
        selected = sorted(
            self.tasks, key=lambda item: (priority[self.statuses[item]], item)
        )[:max_nodes]
        requirements = []
        for requirement_id in sorted(self.requirements)[:max_nodes]:
            contributors = [
                task_id for task_id in self.tasks
                if requirement_id in self.contributions[task_id]
                and self.tasks[task_id].get("task_kind") != "decompose_backlog"
            ]
            delivery = self.delivery.get(requirement_id)
            responsible = delivery["task_ids"] if delivery else (
                [] if self.explicit_delivery else contributors
            )
            requirements.append({
                "requirement_id": requirement_id,
                "statement": str(self.requirements[requirement_id].get("statement", ""))[:excerpt_chars],
                "contributing_task_ids": contributors[:max_nodes],
                "omitted_contributor_count": max(0, len(contributors) - max_nodes),
                "delivery_task_ids": responsible[:max_nodes] if self.explicit_delivery else [],
                "omitted_delivery_task_count": max(0, len(responsible) - max_nodes) if self.explicit_delivery else 0,
                "delivery_rationale": delivery["rationale"][:excerpt_chars] if delivery else None,
                "work_status": "unassigned" if not responsible else (
                    "blocked" if self.open_semantic_gap_ids else
                    "awaiting_acceptance" if all(self.statuses[item] == "done" for item in responsible)
                    else "incomplete"
                ),
            })
        return {
            **self.summary(),
            "unassigned_requirement_ids": self.unassigned_requirement_ids[:max_nodes],
            "omitted_unassigned_requirement_count": max(0, len(self.unassigned_requirement_ids) - max_nodes),
            "open_semantic_gap_ids": self.open_semantic_gap_ids[:max_nodes],
            "omitted_open_semantic_gap_count": max(0, len(self.open_semantic_gap_ids) - max_nodes),
            "semantic_gaps": [{
                "gap_id": gap["gap_id"], "status": gap["status"],
                "statement": str(gap.get("statement", ""))[:excerpt_chars],
                "resolved_by_role": gap.get("resolved_by_role"),
                "resolution_evidence": [str(ref)[:excerpt_chars] for ref in gap.get("resolution_evidence", [])[:max_nodes]],
                "omitted_evidence_count": max(0, len(gap.get("resolution_evidence", [])) - max_nodes),
            } for gap in self.semantic_gaps[:max_nodes]],
            "omitted_semantic_gap_count": max(0, len(self.semantic_gaps) - max_nodes),
            "goal": str(self.contract.get("goal") or "")[:excerpt_chars],
            "nodes": [{
                "task_id": task_id,
                "objective": str(self.tasks[task_id].get("objective", ""))[:excerpt_chars],
                "status": self.statuses[task_id],
                "depends_on": self.dependencies[task_id][:max_nodes],
                "unmet_dependencies": self.unmet_dependencies[task_id][:max_nodes],
                "omitted_dependency_count": max(0, len(self.dependencies[task_id]) - max_nodes),
                "requirement_ids": self.contributions[task_id][:max_nodes],
                "omitted_requirement_count": max(0, len(self.contributions[task_id]) - max_nodes),
                "decision_id": self.decision_ids.get(task_id),
                **{field: self.tasks[task_id][field][:excerpt_chars]
                   for field in WORK_UNIT_FIELDS if field in self.tasks[task_id]},
            } for task_id in selected],
            "requirements": requirements,
            "omitted_task_count": len(self.tasks) - len(selected),
            "omitted_requirement_count": max(0, len(self.requirements) - max_nodes),
            "completion_rule": (
                "Requirement relevance is not complete delivery. Explicit delivery members must all finish; "
                "legacy contributions are not upgraded delivery evidence. "
                "Existing acceptance gates still apply."
            ),
        }


def _references(task, key):
    refs = task.get(key, [])
    if not isinstance(refs, list) or not all(isinstance(ref, str) and ref for ref in refs):
        raise TaskGraphError(f"{task['task_id']} {key} must be a list of non-empty strings")
    return list(dict.fromkeys(refs))


def _validate_contribution_bindings(task, requirements):
    criteria = task.get("acceptance_criteria")
    bindings = task.get("acceptance_bindings")
    if not requirements or not isinstance(criteria, list) or not criteria or not all(
        isinstance(criterion, str) and criterion.strip() for criterion in criteria
    ) or not isinstance(bindings, list) or not bindings:
        raise TaskGraphError(f"{task['task_id']} requires requirement_ids, criteria and acceptance bindings")
    bound_criteria, bound_requirements = set(), set()
    for binding in bindings:
        if not isinstance(binding, dict) or binding.get("criterion") not in criteria:
            raise TaskGraphError("acceptance binding must reference a task criterion")
        refs = binding.get("requirement_ids")
        if not isinstance(refs, list) or not refs or not all(
            isinstance(ref, str) and ref in requirements for ref in refs
        ):
            raise TaskGraphError("acceptance binding must reference task requirements")
        bound_criteria.add(binding["criterion"])
        bound_requirements.update(refs)
    if set(criteria) != bound_criteria or set(requirements) != bound_requirements:
        raise TaskGraphError("every task criterion and requirement needs an acceptance binding")


def task_plan_node(task, *, include_execution_contract=False):
    """Structural fields shared by plan hashing and decision-bound recovery."""
    return {
        "task_id": task["task_id"],
        "depends_on": sorted(_references(task, "depends_on")),
        "requirement_ids": sorted(_references(task, "requirement_ids")),
        **{key: deepcopy(task[key]) for key in _PLAN_FIELDS if key in task},
        **{key: deepcopy(task[key]) for key in _V2_EXECUTION_FIELDS
           if include_execution_contract and key in task},
    }
