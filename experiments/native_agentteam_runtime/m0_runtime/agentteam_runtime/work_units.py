"""Agent-declared work cohesion; deterministic checks do not infer semantics."""

import hashlib
import json
import re
from pathlib import Path


WORK_UNIT_FIELDS = ("work_unit_id", "split_reason", "continuation_of")
IMPLEMENTATION_ROLES = {"implementation_worker", "repair_worker"}
WORK_UNIT_PROMPT = (
    "Keep repository reading, implementation and focused tests for one feature in the same worker task.",
    "Group changes sharing context and acceptance into one coherent work_unit_id. Do not split merely by read/code/test operation or file count.",
    "Split only for independent acceptance, useful parallelism, permission boundaries or an evidenced size limit. Give every task in a split work unit a concise split_reason.",
    "The Author owns the initial plan. A runtime Planner adds only uncovered or affected follow-up work; reuse the adopted graph and prior findings instead of repeating global planning.",
    "For a sequential follow-up in the same work unit, set continuation_of to its direct predecessor task_id. The controller resumes only compatible accepted context; otherwise it starts fresh with existing artifacts.",
    "Never continue an implementation session for independent review or semantic authorization. Session history is context, not authority, and still costs input tokens.",
)


def work_unit_fields(task):
    fields = {}
    for name in WORK_UNIT_FIELDS:
        if name not in task:
            continue
        value = task[name]
        limit = 1000 if name == "split_reason" else 200
        if not isinstance(value, str) or not value.strip() or len(value) > limit:
            raise ValueError(f"{name} must be a non-empty string of at most {limit} characters")
        fields[name] = value
    if ("continuation_of" in fields or "split_reason" in fields) and "work_unit_id" not in fields:
        raise ValueError("continuation_of and split_reason require work_unit_id")
    return fields


def validate_work_units(tasks):
    by_id = {}
    for task in tasks:
        if not isinstance(task, dict) or not isinstance(task.get("task_id"), str):
            raise ValueError("work unit task_id must be a string")
        by_id[task["task_id"]] = task
    groups, successors = {}, set()
    for task in by_id.values():
        fields = work_unit_fields(task)
        unit = fields.get("work_unit_id")
        if unit:
            groups.setdefault(unit, []).append(task)
        source_id = fields.get("continuation_of")
        if not source_id:
            continue
        source = by_id.get(source_id)
        dependencies = task.get("depends_on", [])
        if not isinstance(dependencies, list) or source is None or source_id == task["task_id"] or source_id not in dependencies:
            raise ValueError("continuation_of must name a direct predecessor task")
        if source.get("work_unit_id") != unit:
            raise ValueError("continuation_of must stay in the same work_unit_id")
        role = task.get("required_role")
        if role not in IMPLEMENTATION_ROLES or source.get("required_role") != role:
            raise ValueError("continuation_of requires the same implementation role; review must remain independent")
        if source_id in successors:
            raise ValueError("continuation_of may not fork a provider session")
        successors.add(source_id)
    for unit, members in groups.items():
        if len(members) > 1 and any(not task.get("split_reason") for task in members):
            raise ValueError(f"split work unit {unit} requires split_reason on each task")


def context_signature(task, profile, model_route):
    if not task.get("work_unit_id") or task.get("required_role") not in IMPLEMENTATION_ROLES:
        return None
    if not (model_route or {}).get("model") and not profile.get("model"):
        return None
    # Exact scope equality is deliberately conservative for the first pilot.
    value = {
        "work_unit_id": task["work_unit_id"], "role": task["required_role"],
        "read_scope": sorted(task.get("read_scope", [])),
        "write_scope": sorted(task.get("write_scope", [])),
        "runtime_profile": profile,
        "model": (model_route or {}).get("model"),
        "reasoning_profile": (model_route or {}).get("reasoning_profile"),
        "backend_account": task.get("provider_backend_account", "default"),
        "session_store": task.get("provider_session_store", "default"),
    }
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def select_continuation(task, *, signature, baseline_sha, steps, inflight):
    choice = {"mode": "new", "reason": "no_declared_continuation"}
    source_id = task.get("continuation_of")
    if not source_id:
        return choice
    choice["source_task_id"] = source_id
    source = next((step.get("result", {}) for step in reversed(steps)
                   if step.get("task_id") == source_id), {})
    if source.get("task_status") != "done" or source.get("validation_status") != "accepted":
        return {**choice, "reason": "source_not_accepted"}
    saved = source.get("continuation_context") or {}
    if not signature or saved.get("signature") != signature:
        return {**choice, "reason": "incompatible_model_role_or_scope"}
    if not baseline_sha or saved.get("accepted_head_sha") != baseline_sha:
        return {**choice, "reason": "integration_baseline_changed"}
    session = saved.get("provider_session_id")
    if not session or not saved.get("invocation_id"):
        return {**choice, "reason": "no_authoritative_provider_session"}
    for attempt in inflight:
        if (attempt.get("context_reuse") or {}).get("provider_session_id") == session:
            return {**choice, "reason": "provider_session_in_use"}
    if any((step.get("result", {}).get("context_reuse") or {}).get("source_task_id") == source_id
           for step in steps):
        return {**choice, "reason": "continuation_already_attempted"}
    return {**choice, "mode": "explicit", "reason": "compatible_work_unit_predecessor",
            "provider_session_id": session, "source_invocation_id": saved["invocation_id"]}


def accepted_continuation_context(inflight, result, *, accepted_head_sha):
    signature = inflight.get("context_signature")
    if not signature or not accepted_head_sha or result.get("task_status") != "done" or result.get("validation_status") != "accepted":
        return None
    invocation_id = (result.get("runtime_output", {}).get("model_invocation") or {}).get("invocation_id")
    if not isinstance(invocation_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", invocation_id):
        return None
    root = Path(inflight["model_invocation_authority_root"]) / "model_invocations" / invocation_id
    try:
        start_bytes = (root / "started.json").read_bytes()
        start = json.loads(start_bytes)
        terminal = json.loads((root / "terminal.json").read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(start, dict) or not isinstance(terminal, dict):
        return None
    if any(start.get(key) != inflight.get(key) for key in ("task_id", "attempt_id", "agent_id")):
        return None
    if start.get("lifecycle_owner_token") != inflight.get("lease_id"):
        return None
    if terminal.get("start_sha256") != hashlib.sha256(start_bytes).hexdigest() or terminal.get("terminal_status") != "completed":
        return None
    session = terminal.get("provider_session_id")
    if not isinstance(session, str) or not session:
        return None
    return {"signature": signature, "accepted_head_sha": accepted_head_sha,
            "provider_session_id": session, "invocation_id": invocation_id}
