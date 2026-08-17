import ast
import hashlib
import json
import posixpath
import re
import subprocess
from collections import Counter
from copy import deepcopy
from pathlib import Path


REPO_MAP_SCHEMA_VERSION = "repo_map.v1"
REPO_INVENTORY_SCHEMA_VERSION = "repo_inventory.v1"
REPO_CONTEXT_SCHEMA_VERSION = "repo_context.v1"
REPO_CONTEXT_WORKER_VIEW_SCHEMA_VERSION = "repo_context_worker_view.v1"
REPO_STRUCTURE_SCHEMA_VERSION = "repo_structure.v1"
REPO_SYMBOLS_SCHEMA_VERSION = "repo_symbols.v1"
REPO_MAP_HANDOFF_SCHEMA_VERSION = "repo_map_handoff.v1"
SYMBOL_EXTRACTION_VERSION = "python_ast_js_ts_regex.v1"
WORKER_CONTEXT_CANDIDATE_TEST_LIMIT = 12
WORKER_CONTEXT_SYMBOL_LIMITS = {
    "imports": 16,
    "functions": 24,
    "classes": 16,
}
CATEGORY_SORT_ORDER = {
    "source": 0,
    "test": 1,
    "docs": 2,
    "config": 3,
    "build": 4,
    "unknown": 5,
}

JAVASCRIPT_IMPORT_RE = re.compile(
    r"^\s*import(?:\s+type)?(?:\s+[^'\";]+?\s+from\s+)?[\"']([^\"']+)[\"']"
)
JAVASCRIPT_FUNCTION_RE = re.compile(
    r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\("
)
JAVASCRIPT_CLASS_RE = re.compile(
    r"^\s*(?:export\s+)?(?:default\s+)?class\s+([A-Za-z_$][\w$]*)\b"
)
JAVASCRIPT_METHOD_RE = re.compile(
    r"^\s*(?:async\s+)?([A-Za-z_$][\w$]*)\s*\([^)]*\)\s*\{?"
)
JAVASCRIPT_METHOD_SKIP_NAMES = {
    "catch",
    "constructor",
    "for",
    "if",
    "switch",
    "while",
}


def build_repository_map(project_root, output_dir, max_file_bytes=65536):
    project_root = Path(project_root)
    output_dir = Path(output_dir)
    repo_map_dir = output_dir / "state" / "repo_map"
    repo_map_dir.mkdir(parents=True, exist_ok=True)

    warnings = []
    inventory_path = repo_map_dir / "inventory.json"
    symbols_path = repo_map_dir / "symbols.json"
    manifest_path = repo_map_dir / "manifest.json"
    inventory_options = {
        "max_file_bytes": max_file_bytes,
    }
    repo_commit = _git_stdout(project_root, ["rev-parse", "HEAD"])
    working_tree_state, dirty_status = _working_tree_state(project_root)
    cached = _load_reusable_repo_map(
        project_root,
        manifest_path,
        inventory_path,
        symbols_path,
        repo_commit,
        working_tree_state,
        inventory_options,
    )
    if cached:
        return cached

    if working_tree_state == "dirty_or_unversioned":
        warnings.append(
            {
                "warning": "working_tree_dirty",
                "status_count": len(dirty_status),
                "status_sample": dirty_status[:20],
            }
        )

    tracked_files = _tracked_files(project_root, warnings)
    inventory = {
        "inventory_schema_version": REPO_INVENTORY_SCHEMA_VERSION,
        "project_root": str(project_root),
        "files": [
            _inventory_entry(project_root, relative_path, max_file_bytes, warnings)
            for relative_path in tracked_files
        ],
    }
    inventory["files"] = [
        entry for entry in inventory["files"] if entry is not None
    ]
    symbols = _build_symbols(project_root, inventory["files"], max_file_bytes, warnings)

    manifest = {
        "repo_map_schema_version": REPO_MAP_SCHEMA_VERSION,
        "project_root": str(project_root),
        "scan_status": "degraded" if warnings else "ok",
        "cache_status": "rebuilt",
        "repo_commit": repo_commit,
        "working_tree_state": working_tree_state,
        "warning_count": len(warnings),
        "warnings": warnings,
        "inventory_path": str(inventory_path),
        "symbols_path": str(symbols_path),
        "inventory_file_count": len(inventory["files"]),
        "symbol_file_count": len(symbols["files"]),
        "symbol_extraction_version": SYMBOL_EXTRACTION_VERSION,
        "inventory_options": inventory_options,
    }

    _write_json(inventory_path, inventory)
    _write_json(symbols_path, symbols)
    _write_json(manifest_path, manifest)

    return {
        "manifest": manifest,
        "inventory": inventory,
        "symbols": symbols,
        "paths": {
            "inventory_path": str(inventory_path),
            "symbols_path": str(symbols_path),
            "manifest_path": str(manifest_path),
        },
    }


def _load_reusable_repo_map(
    project_root,
    manifest_path,
    inventory_path,
    symbols_path,
    repo_commit,
    working_tree_state,
    inventory_options,
):
    if working_tree_state != "clean" or not repo_commit:
        return None
    if not manifest_path.exists() or not inventory_path.exists() or not symbols_path.exists():
        return None
    try:
        previous_manifest = _read_json(manifest_path)
        inventory = _read_json(inventory_path)
        symbols = _read_json(symbols_path)
    except (json.JSONDecodeError, OSError):
        return None
    if previous_manifest.get("repo_map_schema_version") != REPO_MAP_SCHEMA_VERSION:
        return None
    if previous_manifest.get("project_root") != str(project_root):
        return None
    if previous_manifest.get("repo_commit") != repo_commit:
        return None
    if previous_manifest.get("working_tree_state") != "clean":
        return None
    if previous_manifest.get("inventory_options") != inventory_options:
        return None
    if previous_manifest.get("symbol_extraction_version") != SYMBOL_EXTRACTION_VERSION:
        return None

    manifest = deepcopy(previous_manifest)
    manifest["cache_status"] = "reused"
    manifest["repo_commit"] = repo_commit
    manifest["working_tree_state"] = working_tree_state
    _write_json(manifest_path, manifest)
    return {
        "manifest": manifest,
        "inventory": inventory,
        "symbols": symbols,
        "paths": {
            "inventory_path": str(inventory_path),
            "symbols_path": str(symbols_path),
            "manifest_path": str(manifest_path),
        },
    }


def build_repo_context(
    project_root,
    output_dir,
    task,
    agent_role,
    max_files=8,
    max_file_bytes=65536,
    context_id=None,
):
    output_dir = Path(output_dir)
    repo_map = build_repository_map(
        project_root,
        output_dir,
        max_file_bytes=max_file_bytes,
    )
    task_id = str(task.get("task_id") or "unknown-task")
    context_name = _safe_context_name(context_id or task_id)
    role_name = _safe_context_name(agent_role or "unknown-role")
    context_path = output_dir / "repo_contexts" / f"{context_name}-{role_name}.json"
    context_path.parent.mkdir(parents=True, exist_ok=True)

    symbol_by_path = {
        file_symbols["path"]: file_symbols
        for file_symbols in repo_map["symbols"]["files"]
    }
    ranked = _rank_inventory_files(repo_map["inventory"]["files"], symbol_by_path, task)
    selected = ranked[:max_files]
    candidate_tests = _candidate_tests(
        repo_map["inventory"]["files"],
        symbol_by_path,
        selected,
        task,
    )
    context = {
        "repo_context_schema_version": REPO_CONTEXT_SCHEMA_VERSION,
        "repo_context_path": str(context_path),
        "task_id": task_id,
        "agent_role": agent_role,
        "repo_map_manifest_path": repo_map["paths"]["manifest_path"],
        "repo_map_inventory_path": repo_map["paths"]["inventory_path"],
        "repo_map_symbols_path": repo_map["paths"]["symbols_path"],
        "selected_files": [
            _context_file_entry(entry, symbol_by_path.get(entry["path"]), score, reasons)
            for score, reasons, entry in selected
        ],
        "candidate_tests": candidate_tests,
        "repository_structure": _repository_structure(
            repo_map["inventory"]["files"],
            task,
        ),
        "omitted_file_count": max(0, len(ranked) - len(selected)),
        "warnings": repo_map["manifest"]["warnings"],
    }
    _write_json(context_path, context)
    return context


def build_worker_repo_context_view(
    context,
    *,
    candidate_test_limit=WORKER_CONTEXT_CANDIDATE_TEST_LIMIT,
):
    """Write the bounded worker-facing projection of a full repo context."""

    if not isinstance(context, dict):
        raise ValueError("repo context must be an object")
    full_context_path = Path(context.get("repo_context_path") or "")
    if not full_context_path.is_file() or full_context_path.is_symlink():
        raise ValueError("full repo context path must be a regular file")
    if (
        not isinstance(candidate_test_limit, int)
        or isinstance(candidate_test_limit, bool)
        or candidate_test_limit < 1
    ):
        raise ValueError("candidate test limit must be a positive integer")

    candidate_tests = list(context.get("candidate_tests") or [])
    warnings = list(context.get("warnings") or [])
    structure = context.get("repository_structure") or {}
    view_path = full_context_path.with_name(
        f"{full_context_path.stem}-worker-view.json"
    )
    view = {
        "repo_context_schema_version": REPO_CONTEXT_WORKER_VIEW_SCHEMA_VERSION,
        "repo_context_path": str(view_path),
        "full_repo_context_path": str(full_context_path),
        "task_id": context.get("task_id"),
        "agent_role": context.get("agent_role"),
        "repo_map_manifest_path": context.get("repo_map_manifest_path"),
        "selected_files": [
            _compact_worker_context_file(entry)
            for entry in (context.get("selected_files") or [])
        ],
        "candidate_tests": deepcopy(candidate_tests[:candidate_test_limit]),
        "candidate_test_count": len(candidate_tests),
        "omitted_candidate_test_count": max(
            0,
            len(candidate_tests) - candidate_test_limit,
        ),
        "repository_structure": {
            field: deepcopy(structure[field])
            for field in (
                "structure_schema_version",
                "tracked_file_count",
                "category_counts",
                "language_counts",
                "task_scope_summaries",
            )
            if field in structure
        },
        "warning_summary": {
            "warning_count": len(warnings),
            "warning_kinds": sorted(
                {
                    warning.get("warning")
                    for warning in warnings
                    if (
                        isinstance(warning, dict)
                        and isinstance(warning.get("warning"), str)
                        and warning.get("warning")
                    )
                }
            ),
        },
    }
    view_path.write_text(
        json.dumps(view, separators=(",", ":"), sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return view


def _compact_worker_context_file(entry):
    compact = {
        field: deepcopy(entry[field])
        for field in (
            "path",
            "language",
            "category",
            "size_bytes",
            "selection_score",
            "selection_reasons",
            "sha256",
        )
        if field in entry
    }
    symbols = entry.get("symbols")
    if not isinstance(symbols, dict):
        return compact
    compact_symbols = {}
    omitted = {}
    for field, limit in WORKER_CONTEXT_SYMBOL_LIMITS.items():
        values = list(symbols.get(field) or [])
        compact_symbols[field] = deepcopy(values[:limit])
        omitted[field] = max(0, len(values) - limit)
    compact["symbols"] = compact_symbols
    if any(omitted.values()):
        compact["omitted_symbol_counts"] = omitted
    return compact


def build_deterministic_repo_map_handoff(
    project_root,
    output_dir,
    task,
    *,
    verification_commands=(),
    max_files=12,
):
    """Build a compact, deterministic controller-owned grounding handoff."""

    project_root = Path(project_root).resolve(strict=True)
    context = build_repo_context(
        project_root,
        output_dir,
        task,
        "implementation_worker",
        max_files=max_files,
        context_id="deterministic-grounding",
    )
    objective = str(task.get("objective") or "")
    selected_files = deepcopy(context["selected_files"])
    semantic_gaps = []
    if not selected_files:
        semantic_gaps.append("no_relevant_tracked_files_selected")
    return {
        "schema_version": REPO_MAP_HANDOFF_SCHEMA_VERSION,
        "grounding_authority": "deterministic_repo_context.v1",
        "repository": {
            "commit": _git_stdout(project_root, ["rev-parse", "HEAD"]),
            "tree": _git_stdout(project_root, ["rev-parse", "HEAD^{tree}"]),
        },
        "task_id": str(task.get("task_id") or "unknown-task"),
        "objective_sha256": hashlib.sha256(
            objective.encode("utf-8")
        ).hexdigest(),
        "selected_files": selected_files,
        "candidate_tests": deepcopy(context["candidate_tests"]),
        "repository_structure": deepcopy(context["repository_structure"]),
        "verification_commands": [
            list(command)
            for command in verification_commands
            if isinstance(command, (list, tuple))
            and all(isinstance(item, str) for item in command)
        ],
        "warnings": deepcopy(context["warnings"]),
        "semantic_gaps": semantic_gaps,
    }


def _tracked_files(project_root, warnings):
    completed = _run(["git", "-C", str(project_root), "ls-files"])
    if completed.returncode == 0:
        return sorted(
            path for path in completed.stdout.splitlines()
            if path and not _is_generated_or_vendor_path(path)
        )

    warnings.append(
        {
            "warning": "git_ls_files_failed",
            "stderr": completed.stderr.strip(),
        }
    )
    fallback = _run(["rg", "--files"], cwd=project_root)
    if fallback.returncode == 0:
        warnings.append({"warning": "used_rg_files_fallback"})
        return sorted(
            path for path in fallback.stdout.splitlines()
            if path and not _is_generated_or_vendor_path(path)
        )

    warnings.append(
        {
            "warning": "rg_files_fallback_failed",
            "stderr": fallback.stderr.strip(),
        }
    )
    return []


def _rank_inventory_files(inventory_files, symbol_by_path, task):
    read_scope = _string_list(task.get("read_scope"))
    write_scope = _string_list(task.get("write_scope"))
    objective_tokens = _objective_tokens(task.get("objective"))
    ranked = []
    for entry in inventory_files:
        score = 0
        reasons = []
        path = entry["path"]
        if _path_in_scopes(path, write_scope):
            score += 100
            reasons.append("write_scope")
        if _path_in_scopes(path, read_scope):
            score += 50
            reasons.append("read_scope")
        objective_score = _objective_match_score(
            path,
            symbol_by_path.get(path),
            objective_tokens,
        )
        if objective_score:
            score += objective_score
            reasons.append("objective")
        ranked.append((score, reasons, entry))
    ranked.sort(key=lambda item: (-item[0], item[2]["path"]))
    return ranked


def _context_file_entry(entry, symbols, score, reasons):
    context_entry = {
        "path": entry["path"],
        "language": entry["language"],
        "category": entry["category"],
        "size_bytes": entry["size_bytes"],
        "selection_score": score,
        "selection_reasons": reasons,
    }
    if "sha256" in entry:
        context_entry["sha256"] = entry["sha256"]
    if symbols:
        context_entry["symbols"] = {
            "imports": symbols["imports"],
            "functions": symbols["functions"],
            "classes": symbols["classes"],
        }
    return context_entry


def _candidate_tests(inventory_files, symbol_by_path, selected, task):
    selected_import_targets = _selected_import_targets(selected)
    selected_path_tokens = _selected_path_tokens(selected)
    objective_tokens = _objective_tokens(task.get("objective"))
    candidates = []
    for entry in inventory_files:
        if entry["category"] != "test":
            continue
        symbols = symbol_by_path.get(entry["path"], {})
        score = 0
        reasons = []
        if _test_imports_selected_module(
            entry["path"],
            symbols,
            selected_import_targets,
        ):
            score += 100
            reasons.append("imports_selected_module")
        if _test_path_matches_selected_source(entry["path"], selected_path_tokens):
            score += 20
            reasons.append("path_match")
        if _matches_objective(entry["path"], symbols, objective_tokens):
            score += 10
            reasons.append("objective")
        if score:
            candidates.append((score, entry, reasons))

    candidates.sort(key=lambda item: (-item[0], item[1]["path"]))
    return [
        {
            "path": entry["path"],
            "language": entry["language"],
            "selection_reasons": reasons,
        }
        for score, entry, reasons in candidates
    ]


def _repository_structure(inventory_files, task=None):
    entries = sorted(inventory_files, key=lambda entry: entry["path"])
    structure = {
        "structure_schema_version": REPO_STRUCTURE_SCHEMA_VERSION,
        "tracked_file_count": len(entries),
        "category_counts": _count_summary(entries, "category"),
        "language_counts": _count_summary(entries, "language"),
        "top_level_entries": _top_level_entries(entries),
    }
    if task is not None:
        structure["task_scope_summaries"] = _task_scope_summaries(entries, task)
    return structure


def _top_level_entries(inventory_files):
    groups = {}
    for entry in inventory_files:
        path_parts = Path(entry["path"]).parts
        if not path_parts:
            continue
        if len(path_parts) == 1:
            top_level_path = path_parts[0]
            entry_type = "file"
        else:
            top_level_path = f"{path_parts[0]}/"
            entry_type = "directory"
        group = groups.setdefault(
            top_level_path,
            {
                "path": top_level_path,
                "entry_type": entry_type,
                "files": [],
            },
        )
        group["files"].append(entry)

    return [
        {
            "path": group["path"],
            "entry_type": group["entry_type"],
            "file_count": len(group["files"]),
            "category_counts": _count_summary(group["files"], "category"),
            "language_counts": _count_summary(group["files"], "language"),
        }
        for group in sorted(groups.values(), key=lambda item: item["path"])
    ]


def _task_scope_summaries(inventory_files, task, sample_limit=5):
    summaries = []
    for scope_type, task_key in (("read", "read_scope"), ("write", "write_scope")):
        for scope in _string_list(task.get(task_key)):
            matched = [
                entry
                for entry in inventory_files
                if _path_in_scopes(entry["path"], [scope])
            ]
            summaries.append(
                {
                    "scope_type": scope_type,
                    "scope": _normalize_scope(scope) or ".",
                    "matched_file_count": len(matched),
                    "sample_paths": [
                        entry["path"] for entry in matched[:sample_limit]
                    ],
                    "category_counts": _count_summary(matched, "category"),
                    "language_counts": _count_summary(matched, "language"),
                }
            )
    return summaries


def _count_summary(inventory_files, field):
    counts = Counter(entry.get(field) or "unknown" for entry in inventory_files)
    return [
        {field: value, "file_count": counts[value]}
        for value in sorted(
            counts,
            key=lambda value: (
                -counts[value],
                _count_sort_order(field, value),
                value,
            ),
        )
    ]


def _count_sort_order(field, value):
    if field == "category":
        return CATEGORY_SORT_ORDER.get(value, len(CATEGORY_SORT_ORDER))
    return 0


def _selected_import_targets(selected):
    return {
        "python_modules": _selected_python_modules(selected),
        "module_paths": _selected_javascript_module_paths(selected),
    }


def _selected_python_modules(selected):
    modules = set()
    for score, reasons, entry in selected:
        if entry["language"] != "python" or entry["category"] == "test":
            continue
        modules.add(_python_module_name(entry["path"]))
    return modules


def _selected_javascript_module_paths(selected):
    module_paths = set()
    for score, reasons, entry in selected:
        if entry["language"] not in {"javascript", "typescript"}:
            continue
        if entry["category"] == "test":
            continue
        module_paths.add(_javascript_module_path(entry["path"]))
    return module_paths


def _selected_path_tokens(selected):
    tokens = set()
    for score, reasons, entry in selected:
        if entry["category"] == "test":
            continue
        tokens.update(_path_tokens(entry["path"]))
    return tokens


def _python_module_name(path):
    path_obj = Path(path)
    parts = list(path_obj.with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _path_tokens(path):
    tokens = set()
    for part in Path(path).with_suffix("").parts:
        tokens.update(token for token in re.split(r"[^A-Za-z0-9]+|_", part) if token)
    return {token.lower() for token in tokens}


def _test_imports_selected_module(test_path, symbols, selected_import_targets):
    python_modules = selected_import_targets["python_modules"]
    module_paths = selected_import_targets["module_paths"]
    if not python_modules and not module_paths:
        return False
    imports = symbols.get("imports", [])
    return any(
        _python_import_matches(imported, python_modules)
        or _javascript_import_matches(test_path, imported, module_paths)
        for imported in imports
    )


def _python_import_matches(imported, selected_modules):
    return any(
        imported == module or imported.startswith(f"{module}.")
        for module in selected_modules
    )


def _javascript_import_matches(test_path, imported, selected_module_paths):
    if not selected_module_paths:
        return False
    normalized_import = _javascript_module_path(imported)
    if normalized_import in selected_module_paths:
        return True
    if not imported.startswith("."):
        return False
    resolved = posixpath.normpath(
        posixpath.join(posixpath.dirname(test_path), imported)
    )
    return _javascript_module_path(resolved) in selected_module_paths


def _javascript_module_path(path):
    normalized = _normalize_scope(path)
    root, suffix = posixpath.splitext(normalized)
    if suffix.lower() in {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"}:
        return root
    return normalized


def _test_path_matches_selected_source(path, selected_path_tokens):
    if not selected_path_tokens:
        return False
    test_tokens = _path_tokens(path)
    return bool(test_tokens & selected_path_tokens)


def _path_in_scopes(path, scopes):
    if not scopes:
        return False
    normalized_path = _normalize_scope(path)
    for scope in scopes:
        normalized_scope = _normalize_scope(scope)
        if normalized_scope in {"", "."}:
            return True
        if normalized_scope.endswith("/"):
            if normalized_path.startswith(normalized_scope):
                return True
        elif normalized_path == normalized_scope:
            return True
    return False


def _normalize_scope(value):
    normalized = str(value).strip().replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    return normalized


def _objective_tokens(objective):
    if not objective:
        return set()
    tokens = set()
    for token in re.findall(r"[A-Za-z0-9_]+", str(objective).lower()):
        tokens.add(token)
        tokens.update(part for part in token.split("_") if part)
    return tokens


def _matches_objective(path, symbols, objective_tokens):
    if not objective_tokens:
        return False
    haystack = _objective_haystack(path, symbols)
    return any(token in haystack for token in objective_tokens)


def _objective_match_score(path, symbols, objective_tokens):
    if not objective_tokens:
        return 0
    score = 0
    if _tokens_match_values(objective_tokens, _symbol_match_values(symbols)):
        score += 40
    if _tokens_match_values(objective_tokens, [path.lower()]):
        score += 10
    return score


def _symbol_match_values(symbols):
    if not symbols:
        return []
    values = [symbol.lower() for symbol in symbols.get("imports", [])]
    values.extend(function["name"].lower() for function in symbols.get("functions", []))
    for class_symbols in symbols.get("classes", []):
        values.append(class_symbols["name"].lower())
        values.extend(method["name"].lower() for method in class_symbols["methods"])
    return values


def _tokens_match_values(tokens, values):
    return any(token in value for token in tokens for value in values)


def _objective_haystack(path, symbols):
    values = [path.lower()]
    if symbols:
        values.extend(symbol.lower() for symbol in symbols["imports"])
        values.extend(function["name"].lower() for function in symbols["functions"])
        for class_symbols in symbols["classes"]:
            values.append(class_symbols["name"].lower())
            values.extend(method["name"].lower() for method in class_symbols["methods"])
    return "\n".join(values)


def _string_list(value):
    if not value:
        return []
    if isinstance(value, str):
        return [value]
    return [str(item) for item in value]


def _safe_context_name(value):
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "-", str(value)).strip("-")
    return safe or "unknown"


def _inventory_entry(project_root, relative_path, max_file_bytes, warnings):
    file_path = project_root / relative_path
    try:
        stat = file_path.stat()
    except FileNotFoundError:
        warnings.append({"path": relative_path, "warning": "missing_during_scan"})
        return None
    if not file_path.is_file():
        warnings.append({"path": relative_path, "warning": "tracked_path_is_not_file"})
        return None

    entry = {
        "path": relative_path,
        "size_bytes": stat.st_size,
        "language": _language_for_path(relative_path),
        "category": _category_for_path(relative_path),
    }
    if stat.st_size <= max_file_bytes:
        entry["sha256"] = _sha256(file_path)
    else:
        warnings.append(
            {
                "path": relative_path,
                "warning": "file_exceeds_max_file_bytes",
                "size_bytes": stat.st_size,
                "max_file_bytes": max_file_bytes,
            }
        )
    return entry


def _build_symbols(project_root, inventory_files, max_file_bytes, warnings):
    symbol_files = []
    for inventory_entry in inventory_files:
        language = inventory_entry["language"]
        if language not in {"python", "javascript", "typescript"}:
            continue
        if inventory_entry["size_bytes"] > max_file_bytes:
            warnings.append(
                {
                    "path": inventory_entry["path"],
                    "warning": "symbol_file_exceeds_max_file_bytes",
                    "size_bytes": inventory_entry["size_bytes"],
                    "max_file_bytes": max_file_bytes,
                }
            )
            continue
        if language == "python":
            symbol_files.append(
                _python_symbol_summary(project_root, inventory_entry["path"], warnings)
            )
        else:
            symbol_files.append(
                _javascript_symbol_summary(
                    project_root,
                    inventory_entry["path"],
                    warnings,
                )
            )

    return {
        "symbols_schema_version": REPO_SYMBOLS_SCHEMA_VERSION,
        "symbol_extraction_version": SYMBOL_EXTRACTION_VERSION,
        "files": [
            file_symbols for file_symbols in symbol_files
            if file_symbols is not None
        ],
    }


def _python_symbol_summary(project_root, relative_path, warnings):
    file_path = project_root / relative_path
    try:
        source = file_path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=relative_path)
    except (SyntaxError, UnicodeDecodeError) as exc:
        warnings.append(
            {
                "path": relative_path,
                "warning": "python_ast_parse_failed",
                "message": str(exc),
            }
        )
        return None
    except FileNotFoundError:
        warnings.append({"path": relative_path, "warning": "missing_during_symbol_scan"})
        return None

    return {
        "path": relative_path,
        "imports": _python_imports(tree),
        "functions": _python_top_level_functions(tree),
        "classes": _python_classes(tree),
    }


def _python_imports(tree):
    imports = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                _append_unique(imports, alias.name)
        elif isinstance(node, ast.ImportFrom):
            module = "." * node.level + (node.module or "")
            for alias in node.names:
                name = f"{module}.{alias.name}" if module else alias.name
                _append_unique(imports, name)
    return imports


def _python_top_level_functions(tree):
    functions = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            functions.append({"name": node.name, "line": node.lineno})
    return functions


def _python_classes(tree):
    classes = []
    for node in tree.body:
        if not isinstance(node, ast.ClassDef):
            continue
        methods = []
        for child in node.body:
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                methods.append({"name": child.name, "line": child.lineno})
        classes.append({"name": node.name, "line": node.lineno, "methods": methods})
    return classes


def _javascript_symbol_summary(project_root, relative_path, warnings):
    file_path = project_root / relative_path
    try:
        source = file_path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        warnings.append(
            {
                "path": relative_path,
                "warning": "javascript_symbol_decode_failed",
                "message": str(exc),
            }
        )
        return None
    except FileNotFoundError:
        warnings.append({"path": relative_path, "warning": "missing_during_symbol_scan"})
        return None

    return {
        "path": relative_path,
        "imports": _javascript_imports(source),
        "functions": _javascript_top_level_functions(source),
        "classes": _javascript_classes(source),
    }


def _javascript_imports(source):
    imports = []
    for line in source.splitlines():
        match = JAVASCRIPT_IMPORT_RE.match(line)
        if match:
            _append_unique(imports, match.group(1))
    return imports


def _javascript_top_level_functions(source):
    functions = []
    for line_number, line in enumerate(source.splitlines(), start=1):
        match = JAVASCRIPT_FUNCTION_RE.match(line)
        if match:
            functions.append({"name": match.group(1), "line": line_number})
    return functions


def _javascript_classes(source):
    classes = []
    current_class = None
    class_brace_depth = 0
    for line_number, line in enumerate(source.splitlines(), start=1):
        if current_class is not None:
            method_match = JAVASCRIPT_METHOD_RE.match(line)
            if method_match:
                method_name = method_match.group(1)
                if method_name not in JAVASCRIPT_METHOD_SKIP_NAMES:
                    current_class["methods"].append(
                        {"name": method_name, "line": line_number}
                    )
            class_brace_depth += line.count("{") - line.count("}")
            if class_brace_depth <= 0:
                current_class = None
                class_brace_depth = 0
            continue

        class_match = JAVASCRIPT_CLASS_RE.match(line)
        if not class_match:
            continue
        current_class = {
            "name": class_match.group(1),
            "line": line_number,
            "methods": [],
        }
        classes.append(current_class)
        class_brace_depth = line.count("{") - line.count("}")
        if class_brace_depth <= 0:
            class_brace_depth = 1
    return classes


def _append_unique(values, value):
    if value not in values:
        values.append(value)


def _language_for_path(path):
    suffix = Path(path).suffix.lower()
    return {
        ".py": "python",
        ".md": "markdown",
        ".rst": "restructuredtext",
        ".txt": "text",
        ".json": "json",
        ".toml": "toml",
        ".yaml": "yaml",
        ".yml": "yaml",
        ".js": "javascript",
        ".jsx": "javascript",
        ".ts": "typescript",
        ".tsx": "typescript",
        ".rs": "rust",
        ".go": "go",
        ".c": "c",
        ".h": "c",
        ".cc": "cpp",
        ".cpp": "cpp",
        ".hpp": "cpp",
        ".java": "java",
        ".sh": "shell",
    }.get(suffix, "unknown")


def _category_for_path(path):
    path_obj = Path(path)
    path_parts = set(path_obj.parts)
    name = path_obj.name.lower()
    language = _language_for_path(path)
    if "tests" in path_parts or name.startswith("test_") or name.endswith("_test.py"):
        return "test"
    if language in {"markdown", "restructuredtext", "text"} or "docs" in path_parts:
        return "docs"
    if path_obj.suffix.lower() in {".json", ".toml", ".yaml", ".yml", ".ini", ".cfg"}:
        return "config"
    if language in {
        "python",
        "javascript",
        "typescript",
        "rust",
        "go",
        "c",
        "cpp",
        "java",
        "shell",
    }:
        return "source"
    return "unknown"


def _is_generated_or_vendor_path(path):
    parts = set(Path(path).parts)
    return bool(parts & {"__pycache__", ".git", "node_modules"})


def _sha256(file_path):
    digest = hashlib.sha256()
    with file_path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _run(command, cwd=None):
    try:
        return subprocess.run(
            command,
            cwd=cwd,
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
    except FileNotFoundError as exc:
        return _MissingCommandResult(str(exc))


def _git_stdout(project_root, arguments):
    completed = _run(["git", "-C", str(project_root), *arguments])
    if completed.returncode != 0:
        return None
    return completed.stdout.strip() or None


def _working_tree_state(project_root):
    completed = _run(["git", "-C", str(project_root), "status", "--porcelain"])
    if completed.returncode != 0:
        return "unknown", []
    status = completed.stdout.splitlines()
    if status:
        return "dirty_or_unversioned", status
    return "clean", []


def _read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _write_json(path, payload):
    path.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


class _MissingCommandResult:
    returncode = 127
    stdout = ""

    def __init__(self, stderr):
        self.stderr = stderr
