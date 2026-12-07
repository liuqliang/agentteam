"""Runtime binding between frozen taskpacks and decision authority."""

from __future__ import annotations

import hashlib
import json
import os
from copy import deepcopy
from pathlib import Path

from . import task_graph
from .decision_ledger import (
    DecisionLedger,
    DecisionLedgerError,
    validate_decision_record,
)
from .experiment_contract import canonical_json_bytes
from .task_graph import task_plan_node


DECISION_CONTRACT_SCHEMA_VERSION = "taskpack_decision_contract.v1"
RUN_DECISION_BINDING_SCHEMA_VERSION = "run_decision_binding.v1"
RUN_DECISION_BINDING_PATH = Path("state/decision-binding.v1.json")


class DecisionRuntimeError(RuntimeError):
    """Raised when runtime decision inheritance cannot be proven."""


def validate_taskpack_decision_contract(contract, *, task_ids=None):
    if not isinstance(contract, dict):
        raise DecisionRuntimeError("decision_contract must be an object")
    required = {
        "schema_version",
        "root_decision_id",
        "decisions",
        "task_bindings",
    }
    if set(contract) != required:
        raise DecisionRuntimeError(
            "decision_contract fields must be exactly: "
            + ", ".join(sorted(required))
        )
    if contract["schema_version"] != DECISION_CONTRACT_SCHEMA_VERSION:
        raise DecisionRuntimeError(
            "decision_contract.schema_version must be "
            + DECISION_CONTRACT_SCHEMA_VERSION
        )
    decisions = contract["decisions"]
    if not isinstance(decisions, list) or not decisions:
        raise DecisionRuntimeError("decision_contract.decisions must be non-empty")
    if len(decisions) > 256:
        raise DecisionRuntimeError("decision_contract.decisions is too large")
    by_id = {}
    for record in decisions:
        try:
            validate_decision_record(record)
        except DecisionLedgerError as exc:
            raise DecisionRuntimeError(str(exc)) from exc
        decision_id = record["decision_id"]
        if decision_id in by_id:
            raise DecisionRuntimeError(
                f"decision_contract contains duplicate decision: {decision_id}"
            )
        if record["revision"] != 1 or record["status"] != "active":
            raise DecisionRuntimeError(
                "taskpack decisions must contain active first revisions"
            )
        if record["decision_kind"] == "acceptance":
            raise DecisionRuntimeError(
                "acceptance decisions must be created by the runtime controller"
            )
        if record["created_by"] == "agent-scheduler":
            raise DecisionRuntimeError(
                "scheduler cannot author taskpack direction or execution decisions"
            )
        by_id[decision_id] = record
    root_id = contract["root_decision_id"]
    root = by_id.get(root_id)
    if root is None:
        raise DecisionRuntimeError("root_decision_id is not declared")
    if root["decision_kind"] != "direction" or root["parent_decision_id"] is not None:
        raise DecisionRuntimeError(
            "root decision must be a parentless direction decision"
        )
    for record in decisions:
        parent = record["parent_decision_id"]
        if record["decision_id"] != root_id and parent not in by_id:
            raise DecisionRuntimeError(
                f"decision parent is outside the taskpack contract: {parent}"
            )
        current = record
        seen = set()
        while current["decision_id"] != root_id:
            current_id = current["decision_id"]
            if current_id in seen:
                raise DecisionRuntimeError("decision contract parent graph is cyclic")
            seen.add(current_id)
            parent_id = current["parent_decision_id"]
            if parent_id is None:
                raise DecisionRuntimeError(
                    "every taskpack decision must descend from root_decision_id"
                )
            current = by_id[parent_id]
    bindings = contract["task_bindings"]
    if not isinstance(bindings, dict):
        raise DecisionRuntimeError("decision_contract.task_bindings must be an object")
    known_tasks = set(task_ids or [])
    if known_tasks and set(bindings).difference(known_tasks):
        raise DecisionRuntimeError(
            "decision_contract.task_bindings contains an unknown task"
        )
    for task_id, decision_id in bindings.items():
        if not isinstance(task_id, str) or not task_id:
            raise DecisionRuntimeError("task binding key must be a non-empty task id")
        if decision_id not in by_id:
            raise DecisionRuntimeError(
                f"task binding references an unknown decision: {decision_id}"
            )
    return deepcopy(contract)


def publish_run_decision_binding(
    work_root,
    frozen_taskpack_dir,
    run_dir,
    taskpack,
    *,
    task_ids,
):
    contract = taskpack.get("decision_contract")
    if contract is None:
        return None
    contract = validate_taskpack_decision_contract(contract, task_ids=task_ids)
    work_root = Path(work_root).resolve()
    frozen_taskpack_dir = Path(frozen_taskpack_dir).resolve()
    run_dir = Path(run_dir).resolve()
    try:
        manifest_relative = (
            frozen_taskpack_dir / "manifest.json"
        ).relative_to(work_root)
    except ValueError as exc:
        raise DecisionRuntimeError(
            "decision-bound frozen taskpack must be inside the project work root"
        ) from exc
    manifest_path = frozen_taskpack_dir / "manifest.json"
    try:
        manifest_bytes = manifest_path.read_bytes()
        manifest = json.loads(manifest_bytes)
    except (OSError, json.JSONDecodeError) as exc:
        raise DecisionRuntimeError("frozen taskpack manifest is unreadable") from exc
    taskpack_digest = manifest.get("digest_sha256")
    if not isinstance(taskpack_digest, str) or len(taskpack_digest) != 64:
        raise DecisionRuntimeError("frozen taskpack manifest digest is invalid")

    ledger = DecisionLedger.create(work_root)
    pending = {record["decision_id"]: record for record in contract["decisions"]}
    while pending:
        published = False
        known = {item["decision_id"] for item in ledger.latest_decisions()}
        for decision_id, record in list(pending.items()):
            parent = record["parent_decision_id"]
            if parent is None or parent in known:
                ledger.append_decision(record)
                del pending[decision_id]
                published = True
        if not published:
            raise DecisionRuntimeError("decision contract parent graph is cyclic")
    root = contract["root_decision_id"]
    artifact_id = "ART-taskpack-" + taskpack_digest[:24]
    ledger.append_artifact_link(
        {
            "schema_version": "decision_artifact_link.v1",
            "artifact_id": artifact_id,
            "decision_id": root,
            "artifact_kind": "contract",
            "locator": "path:" + manifest_relative.as_posix(),
            "digest_algorithm": "sha256",
            "digest": hashlib.sha256(manifest_bytes).hexdigest(),
            "producer": "taskpack-freeze",
            "created_at": _root_created_at(contract),
        }
    )
    binding = {
        "schema_version": RUN_DECISION_BINDING_SCHEMA_VERSION,
        "taskpack_id": taskpack["taskpack_id"],
        "taskpack_digest_sha256": taskpack_digest,
        "work_root": str(work_root),
        "root_decision_id": root,
        "task_bindings": deepcopy(contract["task_bindings"]),
        "contract_artifact_id": artifact_id,
        "contract_sha256": hashlib.sha256(
            canonical_json_bytes(contract)
        ).hexdigest(),
    }
    path = run_dir / RUN_DECISION_BINDING_PATH
    _publish_idempotent_json(path, binding)
    return binding


def load_run_decision_binding(run_dir):
    path = Path(run_dir).resolve() / RUN_DECISION_BINDING_PATH
    if not path.exists():
        return None
    if path.is_symlink() or not path.is_file():
        raise DecisionRuntimeError("run decision binding is unsafe")
    try:
        binding = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DecisionRuntimeError("run decision binding is unreadable") from exc
    required = {
        "schema_version",
        "taskpack_id",
        "taskpack_digest_sha256",
        "work_root",
        "root_decision_id",
        "task_bindings",
        "contract_artifact_id",
        "contract_sha256",
    }
    if not isinstance(binding, dict) or set(binding) != required:
        raise DecisionRuntimeError("run decision binding shape is invalid")
    if binding["schema_version"] != RUN_DECISION_BINDING_SCHEMA_VERSION:
        raise DecisionRuntimeError("run decision binding schema is invalid")
    for field in ("taskpack_digest_sha256", "contract_sha256"):
        value = binding[field]
        if not isinstance(value, str) or len(value) != 64 or any(
            char not in "0123456789abcdef" for char in value
        ):
            raise DecisionRuntimeError(f"run decision binding {field} is invalid")
    if not isinstance(binding["task_bindings"], dict):
        raise DecisionRuntimeError("run decision task bindings are invalid")
    work_root = Path(binding["work_root"]).resolve()
    try:
        Path(run_dir).resolve().relative_to(work_root)
    except ValueError as exc:
        raise DecisionRuntimeError(
            "run decision binding work root does not contain the run"
        ) from exc
    ledger = DecisionLedger(work_root)
    active = {
        item["decision_id"]: item
        for item in ledger.latest_decisions(statuses={"active"})
    }
    inherited = {binding["root_decision_id"], *binding["task_bindings"].values()}
    missing = sorted(inherited.difference(active))
    if missing:
        raise DecisionRuntimeError(
            "run decision binding references inactive decisions: "
            + ", ".join(missing)
        )
    return binding


def inherited_decision_id(binding, task_id=None):
    if binding is None:
        return None
    if task_id is not None:
        return binding["task_bindings"].get(task_id, binding["root_decision_id"])
    return binding["root_decision_id"]


def require_active_inherited_decision(binding, task_id=None, *, check_ancestors=False):
    decision_id = inherited_decision_id(binding, task_id)
    if decision_id is None:
        return None
    records = {
        item["decision_id"]: item
        for item in DecisionLedger(binding["work_root"]).latest_decisions()
    }
    if records.get(decision_id, {}).get("status") != "active":
        raise DecisionRuntimeError(
            f"inherited decision is no longer active: {decision_id}"
        )
    if check_ancestors:
        _require_active_decision_chain(records, decision_id)
    return decision_id


def _require_active_decision_chain(records, decision_id):
    current, seen = decision_id, set()
    while current is not None:
        if current in seen:
            raise DecisionRuntimeError("inherited decision parent chain is cyclic")
        seen.add(current)
        record = records.get(current)
        if record is None or record["status"] != "active":
            raise DecisionRuntimeError(f"inherited decision ancestor is missing or inactive: {current}")
        current = record["parent_decision_id"]


def record_integration_acceptance(
    binding,
    *,
    run_id,
    task_id,
    attempt_id,
    created_at,
    evidence_refs,
):
    if binding is None:
        return None
    parent = require_active_inherited_decision(binding, task_id)
    identity = hashlib.sha256(
        canonical_json_bytes(
            {
                "run_id": run_id,
                "task_id": task_id,
                "attempt_id": attempt_id,
                "parent_decision_id": parent,
            }
        )
    ).hexdigest()[:24]
    decision_id = "DEC-accept-" + identity
    ledger = DecisionLedger(binding["work_root"])
    existing = {
        item["decision_id"]: item for item in ledger.latest_decisions()
    }.get(decision_id)
    if existing is not None:
        if (
            existing["decision_kind"] != "acceptance"
            or existing["parent_decision_id"] != parent
            or existing["subject"] != "integration"
        ):
            raise DecisionRuntimeError(
                "existing acceptance decision conflicts with attempt identity"
            )
        return existing
    refs = sorted(
        {
            str(item)[:500]
            for item in evidence_refs
            if isinstance(item, str) and item
        }
    )[:64]
    record = {
        "schema_version": "decision_record.v1",
        "decision_id": decision_id,
        "revision": 1,
        "decision_kind": "acceptance",
        "subject": "integration",
        "authority_level": "L2",
        "parent_decision_id": parent,
        "supersedes_decision_id": None,
        "statement": f"Admit validated attempt {attempt_id} to integration.",
        "selected_option": "admit_to_integration",
        "alternatives": [
            {
                "option": "reject_before_integration",
                "rejected_reason": (
                    "Runtime validation accepted the result and required "
                    "evidence was complete."
                ),
            }
        ],
        "rationale": (
            "The integration controller observed accepted validation and no "
            "blocking evidence gap."
        ),
        "scope": [f"run:{run_id}", f"task:{task_id}", f"attempt:{attempt_id}"],
        "expected_outcome": (
            "The attempt enters integration application and verification."
        ),
        "acceptance_refs": refs or [f"attempt:{attempt_id}:validation_accepted"],
        "status": "completed",
        "created_at": created_at,
        "created_by": "verification-integration-controller",
        "previous_revision_sha256": None,
    }
    ledger.append_decision(record)
    return record


def record_task_graph_revision(
    binding,
    *,
    run_dir,
    task_id,
    attempt_id,
    created_at,
    created_by,
    base_plan_sha256,
    plan_sha256,
    added_tasks,
    rationale,
    requirement_delivery=None,
):
    """Publish a ledger-bound revision, or an inline v2 structural replay delta.

    Unbound deltas carry no cryptographic decision provenance or new authority.
    """
    if binding is None and requirement_delivery is None:
        return None
    parent = require_active_inherited_decision(
        binding, task_id, check_ancestors=requirement_delivery is not None,
    )
    if not isinstance(rationale, str) or not rationale.strip():
        raise DecisionRuntimeError(
            "graph revision requires planner rationale"
        )
    contract = {
        "schema_version": "task_graph_revision.v1",
        "parent_decision_id": parent,
        "source_task_id": task_id,
        "attempt_id": attempt_id,
        "base_plan_sha256": base_plan_sha256,
        "plan_sha256": plan_sha256,
        "added_tasks": deepcopy(added_tasks),
        "rationale": rationale,
        "created_by": created_by,
    }
    if requirement_delivery is not None:
        contract["schema_version"] = "task_graph_revision.v2"
        contract["requirement_delivery"] = _revision_delivery_rows(requirement_delivery)
        _validate_graph_revision_contract(contract)
    if binding is None:
        return {
            "decision_id": None,
            "contract": contract,
            "base_plan_sha256": base_plan_sha256,
            "plan_sha256": plan_sha256,
            "added_task_ids": [task["task_id"] for task in added_tasks],
        }
    identity = hashlib.sha256(canonical_json_bytes(contract)).hexdigest()
    decision_id = "DEC-task-graph-" + identity[:24]
    ledger = DecisionLedger(binding["work_root"])
    existing = {
        item["decision_id"]: item for item in ledger.latest_decisions()
    }.get(decision_id)
    record = {
        "schema_version": "decision_record.v1",
        "decision_id": decision_id,
        "revision": 1,
        "decision_kind": "execution",
        "subject": "task_split",
        "authority_level": "L2",
        "parent_decision_id": parent,
        "supersedes_decision_id": None,
        "statement": "Adopt the planner's additive task-graph revision.",
        "selected_option": plan_sha256,
        "alternatives": [],
        "rationale": rationale,
        "scope": [f"task:{task_id}", f"attempt:{attempt_id}", f"graph:{plan_sha256}"],
        "expected_outcome": "Execute the added tasks without changing the authorized goal.",
        "acceptance_refs": [f"graph:{base_plan_sha256}"],
        "status": "active",
        "created_at": existing["created_at"] if existing else created_at,
        "created_by": created_by,
        "previous_revision_sha256": None,
    }
    validate_decision_record(record)
    if existing is not None and existing != record:
        raise DecisionRuntimeError("task-graph revision decision changed or is inactive")
    path = Path(run_dir).resolve() / "contracts" / "task_graph" / f"{identity}.json"
    locator = path.relative_to(Path(binding["work_root"]).resolve()).as_posix()
    _publish_idempotent_json(path, contract)
    ledger.append_decision(record)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    ledger.append_artifact_link({
        "schema_version": "decision_artifact_link.v1",
        "artifact_id": "ART-task-graph-" + identity[:24],
        "decision_id": decision_id,
        "artifact_kind": "contract",
        "locator": "path:" + locator,
        "digest_algorithm": "sha256",
        "digest": digest,
        "producer": created_by,
        "created_at": record["created_at"],
    })
    return {
        "decision_id": decision_id,
        "contract_path": str(path),
        "contract_sha256": digest,
        "base_plan_sha256": base_plan_sha256,
        "plan_sha256": plan_sha256,
        "added_task_ids": [task["task_id"] for task in added_tasks],
    }


def restore_task_graph_decisions(
    binding, revisions, *, backlog=None, initial_backlog=None, graph_contract=None,
):
    """Replay retained deltas without mutating the frozen taskpack or backlog.

    Inline unbound v2 deltas prove structural consistency only, not ledger-backed
    decision provenance. Bound runs must retain their ledger-linked contracts.
    """
    replay = _task_graph_replay_base(backlog, initial_backlog, graph_contract)
    if not revisions and replay is None:
        return binding
    if not isinstance(revisions, list):
        raise DecisionRuntimeError("task-graph revisions must be a list")
    binding = deepcopy(binding)
    ledger = DecisionLedger(binding["work_root"]) if binding is not None else None
    records = {item["decision_id"]: item for item in ledger.latest_decisions()} if ledger else {}
    tasks = (
        {item["task_id"]: item for item in backlog["items"]}
        if backlog is not None else None
    )
    for revision in revisions:
        if not isinstance(revision, dict) or not {
            "decision_id", "base_plan_sha256", "plan_sha256", "added_task_ids",
        }.issubset(revision):
            raise DecisionRuntimeError("task-graph revision state shape is invalid")
        if binding is None:
            if set(revision) != {
                "decision_id", "contract", "base_plan_sha256", "plan_sha256", "added_task_ids",
            } or revision["decision_id"] is not None:
                raise DecisionRuntimeError("task-graph decision revisions require decision authority")
            contract = revision["contract"]
        else:
            if not isinstance(revision["decision_id"], str) or "contract" in revision:
                raise DecisionRuntimeError("decision-bound task-graph revision requires ledger authority")
            contract = _read_graph_revision_contract(ledger, revision)
        _validate_graph_revision_contract(contract)
        is_v2 = contract["schema_version"] == "task_graph_revision.v2"
        if is_v2 != (replay is not None):
            raise DecisionRuntimeError(
                "v2 task-graph replay requires v2 backlog, initial_backlog and graph_contract; "
                "legacy revisions cannot migrate to v2"
            )
        if (
            revision["base_plan_sha256"] != contract["base_plan_sha256"]
            or revision["plan_sha256"] != contract["plan_sha256"]
            or revision["added_task_ids"] != [task["task_id"] for task in contract["added_tasks"]]
        ):
            raise DecisionRuntimeError("task-graph revision conflicts with retained contract")
        if binding is None and (not is_v2 or contract["parent_decision_id"] is not None):
            raise DecisionRuntimeError("task-graph decision revisions require decision authority")
        record = records.get(revision["decision_id"], {})
        if binding is not None and (
            record.get("status") != "active"
            or record.get("decision_kind") != "execution"
            or record.get("subject") != "task_split"
            or record.get("selected_option") != contract["plan_sha256"]
            or record.get("rationale") != contract["rationale"]
            or record.get("created_by") != contract["created_by"]
            or record.get("parent_decision_id") != contract["parent_decision_id"]
            or record.get("parent_decision_id") != inherited_decision_id(
                binding, contract["source_task_id"]
            )
        ):
            raise DecisionRuntimeError("task-graph revision conflicts with decision authority")
        if is_v2:
            identity = hashlib.sha256(canonical_json_bytes(contract)).hexdigest()
            if binding is not None and (
                record["decision_id"] != "DEC-task-graph-" + identity[:24]
                or record.get("acceptance_refs") != [f"graph:{contract['base_plan_sha256']}"]
                or record.get("scope") != [
                    f"task:{contract['source_task_id']}",
                    f"attempt:{contract['attempt_id']}",
                    f"graph:{contract['plan_sha256']}",
                ]
                or records.get(contract["parent_decision_id"], {}).get("status") != "active"
            ):
                raise DecisionRuntimeError("task-graph revision conflicts with decision authority")
            if binding is not None:
                _require_active_decision_chain(records, record["decision_id"])
            if _replay_plan_sha256(replay, graph_contract) != contract["base_plan_sha256"]:
                raise DecisionRuntimeError("task-graph revision base plan digest mismatch")
            # Replay deltas only; a published contract is not itself an adoption marker.
            replay["items"].extend(deepcopy(contract["added_tasks"]))
            try:
                replay = task_graph.apply_requirement_delivery(
                    replay, contract["requirement_delivery"],
                )
            except ValueError as exc:
                raise DecisionRuntimeError(f"task-graph revision delivery is invalid: {exc}") from exc
            if _replay_plan_sha256(replay, graph_contract) != contract["plan_sha256"]:
                raise DecisionRuntimeError("task-graph revision new plan digest mismatch")
        if tasks is not None:
            for added in contract["added_tasks"]:
                adopted = tasks.get(added["task_id"])
                if adopted is None or task_plan_node(adopted) != task_plan_node(added):
                    raise DecisionRuntimeError("task-graph backlog conflicts with adopted revision")
        for task_id in revision["added_task_ids"] if binding is not None else []:
            if (
                task_id in binding["task_bindings"]
                and binding["task_bindings"][task_id] != record["decision_id"]
            ):
                raise DecisionRuntimeError(
                    "task-graph revision cannot rebind an existing task"
                )
            binding["task_bindings"][task_id] = record["decision_id"]
    if replay is not None and (
        _replay_plan_sha256(replay, graph_contract)
        != _replay_plan_sha256(backlog, graph_contract)
    ):
        raise DecisionRuntimeError("task-graph backlog conflicts with replayed plan")
    return binding


def _revision_delivery_rows(updates):
    # An empty table canonicalizes only the supplied rows, not a graph snapshot.
    try:
        return task_graph.apply_requirement_delivery({
            "task_graph_schema_version": "task_graph.v2", "requirement_delivery": [],
        }, updates)["requirement_delivery"]
    except ValueError as exc:
        raise DecisionRuntimeError(f"revision requirement_delivery is invalid: {exc}") from exc


def _read_graph_revision_contract(ledger, revision):
    try:
        path = Path(revision["contract_path"])
        if path.is_symlink():
            raise DecisionRuntimeError("task-graph revision contract must not be a symlink")
        path = path.resolve()
        locator = "path:" + path.relative_to(ledger.work_root).as_posix()
        data = path.read_bytes()
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise DecisionRuntimeError("task-graph revision contract is unreadable or unsafe") from exc
    if hashlib.sha256(data).hexdigest() != revision.get("contract_sha256"):
        raise DecisionRuntimeError("task-graph revision contract digest mismatch")
    if not any(
        link["artifact_kind"] == "contract"
        and link["locator"] == locator
        and link["digest_algorithm"] == "sha256"
        and link["digest"] == revision["contract_sha256"]
        for link in ledger.artifact_links(decision_id=revision["decision_id"])
    ):
        raise DecisionRuntimeError("task-graph revision has no matching decision artifact")
    try:
        return json.loads(data)
    except (ValueError, UnicodeError) as exc:
        raise DecisionRuntimeError("task-graph revision contract is unreadable") from exc


def _validate_graph_revision_contract(contract):
    if not isinstance(contract, dict) or contract.get("schema_version") not in (
        "task_graph_revision.v1", "task_graph_revision.v2",
    ):
        raise DecisionRuntimeError("unsupported task-graph revision contract schema")
    fields = {
        "schema_version", "parent_decision_id", "source_task_id", "attempt_id",
        "base_plan_sha256", "plan_sha256", "added_tasks", "rationale", "created_by",
    }
    if contract["schema_version"] == "task_graph_revision.v2":
        fields.add("requirement_delivery")
    if set(contract) != fields or not isinstance(contract["added_tasks"], list):
        raise DecisionRuntimeError("task-graph revision contract shape is invalid")
    if any(
        not isinstance(task, dict)
        or not isinstance(task.get("task_id"), str) or not task["task_id"]
        for task in contract["added_tasks"]
    ):
        raise DecisionRuntimeError("task-graph revision added task is invalid")
    if "requirement_delivery" in fields:
        if any(
            not isinstance(contract[field], str) or not contract[field].strip()
            for field in ("source_task_id", "attempt_id", "rationale", "created_by")
        ) or (
            contract["parent_decision_id"] is not None
            and (not isinstance(contract["parent_decision_id"], str) or not contract["parent_decision_id"])
        ):
            raise DecisionRuntimeError("task-graph revision provenance fields are invalid")
        for field in ("base_plan_sha256", "plan_sha256"):
            value = contract[field]
            if not isinstance(value, str) or len(value) != 64 or any(
                char not in "0123456789abcdef" for char in value
            ):
                raise DecisionRuntimeError(f"task-graph revision {field} is invalid")
        _revision_delivery_rows(contract["requirement_delivery"])


def _task_graph_replay_base(backlog, initial_backlog, graph_contract):
    versions = [
        value.get(field) if isinstance(value, dict) else None
        for value, field in (
            (backlog, "task_graph_schema_version"),
            (initial_backlog, "task_graph_schema_version"),
            (graph_contract, "schema_version"),
        )
    ]
    if any(version not in (None, "task_graph.v1", "task_graph.v2") for version in versions):
        raise DecisionRuntimeError("unsupported task-graph schema for decision replay")
    if "task_graph.v2" not in versions:
        return None
    if versions != ["task_graph.v2"] * 3:
        raise DecisionRuntimeError(
            "v2 task-graph replay requires v2 backlog, initial_backlog and graph_contract; "
            "legacy state cannot migrate to v2"
        )
    _replay_plan_sha256(initial_backlog, graph_contract)
    _replay_plan_sha256(backlog, graph_contract)
    return deepcopy(initial_backlog)


def _replay_plan_sha256(backlog, graph_contract):
    try:
        return task_graph.TaskGraph(backlog, contract=graph_contract).plan_sha256
    except (ValueError, TypeError, KeyError) as exc:
        raise DecisionRuntimeError(f"task-graph replay structure is invalid: {exc}") from exc


def _root_created_at(contract):
    root_id = contract["root_decision_id"]
    return next(
        record["created_at"]
        for record in contract["decisions"]
        if record["decision_id"] == root_id
    )


def _publish_idempotent_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n"
    if path.exists():
        if path.is_symlink() or path.read_text(encoding="utf-8") != encoded:
            raise DecisionRuntimeError("run decision binding conflicts with existing state")
        return
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    descriptor = os.open(path, flags, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(encoded)
        handle.flush()
        os.fsync(handle.fileno())
