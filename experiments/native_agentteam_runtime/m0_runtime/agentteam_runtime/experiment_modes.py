"""Equal-input execution-mode orchestration for Phase 2 experiments."""

from __future__ import annotations

import copy
import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from .experiment_contract import (
    acquire_controller_lease,
    canonical_json_sha256,
    publish_immutable_json,
    validate_resume_binding,
    validate_experiment_protocol,
    validate_experiment_run_manifest,
)
from .experiment_controller import (
    create_experiment_controller,
    load_experiment_controller,
    validate_experiment_controller_reference,
)
from .experiment_results import (
    build_experiment_result_bundle,
    load_experiment_result_bundle,
    measure_experiment_artifacts,
    seal_experiment_result_bundle,
)
from .experiment_workspace import (
    CLEANUP_RECEIPT_FILE_NAME,
    allocate_clean_snapshot,
    cleanup_clean_snapshot,
    load_clean_snapshot_cleanup_receipt,
    publish_clean_snapshot_cleanup_receipt,
    verify_clean_snapshot,
)
from .experiment_sandbox import (
    build_provider_sandbox_descriptor,
    certify_candidate_repository,
    ExperimentEvaluationBlocked,
    ExperimentSandboxError,
    experiment_lifecycle_authority_root,
    publish_evaluator_reference,
    publish_experiment_launch_registration,
    publish_experiment_mode_authority,
    publish_experiment_protocol_reference,
    publish_registered_model_invocation_set_reference,
    publish_provider_sandbox_reference,
    publish_scan_scope_reference,
    run_trusted_argv_evaluator,
    load_model_invocation_set_reference,
)
from .m0_runtime import create_independent_attempt_workspace
from .model_invocation import (
    ModelInvocationCall,
    is_supported_codex_command,
)
from .model_context_budget import (
    CONTEXT_BUDGET_POLICY_FIELDS,
    codex_context_policy_arguments,
    normalize_context_budget_policy,
    select_tool_budget_route,
)
from .experiment_protocol import validate_protocol_resource_envelope
from .resource_envelope import SystemdResourceHierarchy
from .taskpack import (
    TaskpackValidationError,
    _normalize_taskpack_verification_profile,
    verify_frozen_taskpack_digest,
)


MODE_RESULT_SCHEMA_VERSION = "experiment_mode_lifecycle_result.v1"
ADAPTER_RESULT_CHECKPOINT_SCHEMA_VERSION = (
    "experiment_adapter_result_checkpoint.v1"
)
_CANDIDATE_TEST_PATH_CLASSIFICATION = "public_conventional_test_paths.v1"
_TEST_DIRECTORY_COMPONENTS = frozenset(
    {"test", "tests", "__tests__", "spec", "specs"}
)
_TEST_FILENAME_SUFFIXES = (
    "_test.py",
    "_test.go",
    "_test.rs",
    "_test.rb",
    "_test.java",
    "_test.kt",
    ".test.js",
    ".test.jsx",
    ".test.ts",
    ".test.tsx",
    ".spec.js",
    ".spec.jsx",
    ".spec.ts",
    ".spec.tsx",
)
_MODES = {
    "single_codex",
    "agentteam_direct",
    "agentteam_full",
}
_TERMINAL_STATUSES = {
    "completed",
    "failed",
    "infrastructure_failed",
    "interrupted",
    "budget_stopped",
}


class ExperimentModeError(RuntimeError):
    """Raised when a mode violates the common experiment contract."""


@dataclass(frozen=True)
class ExperimentModeRequest:
    protocol: dict
    run_manifest: dict
    run_dir: str
    project_root: str
    authority_root: str
    controller_reference: dict
    common_contract_sha256: str
    model_policy: dict
    sandbox_configuration: dict | None
    runtime_release_identity: dict
    resource_envelope_binding: dict | None = None
    resource_hierarchy_reference: dict | None = None


class ExperimentCommonFinalizer:
    """Run the protocol evaluator and seal one authoritative P2-05 result."""

    def __init__(
        self,
        *,
        evaluator_artifact,
        evaluator_bytes=None,
        runtime_release_identity,
    ):
        evaluator_artifact = Path(evaluator_artifact).resolve(
            strict=True
        )
        if (
            evaluator_artifact.is_symlink()
            or not evaluator_artifact.is_file()
        ):
            raise ExperimentModeError(
                "trusted experiment evaluator is unavailable"
            )
        if evaluator_bytes is None:
            evaluator_bytes = evaluator_artifact.read_bytes()
        if not isinstance(evaluator_bytes, bytes):
            raise ExperimentModeError(
                "trusted experiment evaluator bytes are invalid"
            )
        evaluator_sha256 = hashlib.sha256(evaluator_bytes).hexdigest()
        if not isinstance(runtime_release_identity, dict):
            raise ExperimentModeError(
                "runtime release identity is unavailable"
            )
        self.evaluator_artifact = evaluator_artifact
        self.evaluator_bytes = evaluator_bytes
        self.evaluator_sha256 = evaluator_sha256
        self.runtime_release_identity = copy.deepcopy(
            runtime_release_identity
        )

    def __call__(
        self,
        *,
        request,
        mode_result,
        invocation_set_reference,
    ):
        candidate_workspace, candidate_state = (
            _validated_candidate_workspace(
                request,
                mode_result,
            )
        )
        if (
            self.evaluator_sha256
            != request.protocol["evaluator"]["artifact_sha256"]
        ):
            raise ExperimentModeError(
                "trusted evaluator digest differs from protocol"
            )
        _publish_candidate_patch(
            request,
            candidate_workspace,
        )
        retained_roots = _common_retained_roots(
            request,
            mode_result,
        )
        protocol_reference = publish_experiment_protocol_reference(
            request.authority_root,
            request.protocol,
        )
        evaluator_reference = publish_evaluator_reference(
            request.authority_root,
            self.evaluator_artifact,
            source_bytes=self.evaluator_bytes,
        )
        candidate_sandbox = build_provider_sandbox_descriptor(
            candidate_workspace,
            runtime_views=request.sandbox_configuration[
                "runtime_views"
            ],
            library_views=request.sandbox_configuration[
                "library_views"
            ],
            credential_mounts=request.sandbox_configuration[
                "credential_mounts"
            ],
            environment=request.sandbox_configuration[
                "environment"
            ],
            network_policy=request.protocol["environment"][
                "network_policy"
            ],
            repository_identity={
                "commit": candidate_state["head_commit"],
                "tree": candidate_state["head_tree"],
                "git_object_format": candidate_state[
                    "git_object_format"
                ],
            },
            forbidden_paths=[
                request.sandbox_configuration["canary_path"]
            ],
        )
        candidate_sandbox_reference = (
            publish_provider_sandbox_reference(
                request.authority_root,
                candidate_sandbox,
                request.sandbox_configuration["canary_path"],
                reference_id="candidate-evaluation",
            )
        )
        scan_scope_reference = publish_scan_scope_reference(
            request.authority_root,
            retained_roots,
        )
        evaluation_path = (
            Path(request.run_dir)
            / "artifacts"
            / "common-evaluation.json"
        )
        evaluator_arguments = {}
        if request.resource_envelope_binding is not None:
            evaluator_arguments = {
                "resource_envelope_binding": (
                    request.resource_envelope_binding
                ),
                "resource_mode": request.run_manifest["mode"],
                "resource_envelope_required": True,
                "resource_project_id": request.resource_hierarchy_reference[
                    "run_id"
                ],
                "resource_hierarchy_reference": (
                    request.resource_hierarchy_reference
                ),
            }
        try:
            evaluation = run_trusted_argv_evaluator(
                authority_root=request.authority_root,
                invocation_set_reference=invocation_set_reference,
                provider_sandbox_reference=(
                    candidate_sandbox_reference
                ),
                experiment_protocol_reference=protocol_reference,
                scan_scope_reference=scan_scope_reference,
                command=request.protocol["acceptance"]["command"],
                cwd=candidate_workspace,
                evaluator_reference=evaluator_reference,
                canary_path=request.sandbox_configuration[
                    "canary_path"
                ],
                timeout_seconds=request.protocol["acceptance"][
                    "timeout_seconds"
                ],
                evidence_path=evaluation_path,
                **evaluator_arguments,
            )
        except ExperimentEvaluationBlocked as exc:
            evaluation = exc.evidence
        evaluation = _validate_common_evaluation(
            request,
            evaluation,
            expected_path=evaluation_path,
        )
        resource_evidence_reference = _publish_resource_evidence_index(
            request,
            mode_result,
            invocation_set_reference,
            evaluation_path,
            evaluation,
        )
        bundle = _build_common_result_bundle(
            request,
            mode_result,
            invocation_set_reference,
            evaluation,
            candidate_state,
            self.runtime_release_identity,
            retained_roots,
            scan_scope_reference,
            resource_evidence_reference,
        )
        seal_experiment_result_bundle(
            request.run_dir,
            bundle,
            protocol=request.protocol,
            run_manifest=request.run_manifest,
            runtime_release_identity=self.runtime_release_identity,
            authority_root=request.authority_root,
            evaluation_path=evaluation_path,
            invocation_set_reference=invocation_set_reference,
            protocol_reference=protocol_reference,
            provider_sandbox_reference=(
                candidate_sandbox_reference
            ),
            scan_scope_reference=scan_scope_reference,
            retained_roots=retained_roots,
            canary_path=request.sandbox_configuration["canary_path"],
        )
        sealed = load_experiment_result_bundle(request.run_dir)
        _validate_sealed_mode_result(
            request,
            mode_result,
            invocation_set_reference,
            evaluation,
            sealed,
            resource_evidence_reference,
        )
        cleanup = _ensure_sealed_result_cleanup(
            request.run_dir,
            sealed,
        )
        return {
            **copy.deepcopy(mode_result),
            "evaluation": evaluation,
            "sealed_result": {
                "result_dir": sealed["result_dir"],
                "bundle_sha256": sealed["bundle_sha256"],
                "terminal_status": sealed["bundle"][
                    "terminal_status"
                ],
                "acceptance_status": sealed["bundle"][
                    "acceptance_result"
                ]["status"],
                "cleanup_status": cleanup["receipt"][
                    "cleanup_status"
                ],
            },
            "cleanup_receipt": copy.deepcopy(cleanup),
            "invocation_set_reference": copy.deepcopy(
                invocation_set_reference
            ),
        }


class ExperimentModeController:
    """Validate one run and dispatch it through exactly one mode adapter."""

    def __init__(
        self,
        *,
        protocol,
        run_manifest,
        run_dir,
        project_root,
        authority_root,
        controller_reference,
        sandbox_configuration,
        common_finalizer,
        runtime_release_identity,
        mode_sequence_root=None,
        resource_envelope_binding=None,
        resource_hierarchy_reference=None,
    ):
        protocol = copy.deepcopy(protocol)
        run_manifest = copy.deepcopy(run_manifest)
        validate_experiment_protocol(protocol)
        validate_experiment_run_manifest(run_manifest, protocol)
        if run_manifest["mode"] not in _MODES:
            raise ExperimentModeError("unsupported experiment mode")
        if run_manifest["mode"] not in protocol["modes"]:
            raise ExperimentModeError(
                "run mode is absent from the protocol"
            )
        run_dir = Path(run_dir).resolve(strict=True)
        project_root = Path(project_root).resolve(strict=True)
        authority_root = Path(authority_root).resolve(strict=True)
        if run_dir.name != run_manifest["experiment_run_id"]:
            raise ExperimentModeError(
                "mode run directory differs from run manifest"
            )
        if project_root != (run_dir / "repository").resolve(
            strict=False
        ):
            raise ExperimentModeError(
                "mode project root is not the run-local snapshot"
            )
        try:
            verify_clean_snapshot(
                project_root,
                protocol["repository"],
            )
        except Exception as exc:
            raise ExperimentModeError(
                "mode project root is not the verified clean snapshot"
            ) from exc
        controller_reference = (
            validate_experiment_controller_reference(
                controller_reference,
                expected_protocol_id=protocol["experiment_id"],
                expected_protocol_sha256=canonical_json_sha256(
                    protocol
                ),
                expected_scored=protocol["scored"],
                expected_operator_limits=protocol[
                    "operator_limits"
                ],
                expected_budgets=protocol["budgets"],
                expected_stage_token_policy=(
                    protocol["budgets"].get(
                        "full_mode_stage_token_policy"
                    )
                    if run_manifest["mode"] == "agentteam_full"
                    else None
                ),
            )
        )
        self.protocol = protocol
        self.run_manifest = run_manifest
        self.run_dir = run_dir
        self.project_root = project_root
        self.authority_root = authority_root
        self.controller_reference = controller_reference
        self.mode_sequence_root = Path(
            mode_sequence_root or controller_reference["controller_root"]
        ).resolve(strict=True)
        if not isinstance(runtime_release_identity, dict):
            raise ExperimentModeError(
                "mode runtime release identity is unavailable"
            )
        self.runtime_release_identity = copy.deepcopy(
            runtime_release_identity
        )
        validate_protocol_resource_envelope(
            protocol,
            resource_envelope_binding,
            require_binding=resource_envelope_binding is not None,
        )
        self.resource_envelope_binding = copy.deepcopy(
            resource_envelope_binding
        )
        self.resource_hierarchy_reference = copy.deepcopy(
            resource_hierarchy_reference
        )
        if (self.resource_envelope_binding is None) != (
            self.resource_hierarchy_reference is None
        ):
            raise ExperimentModeError(
                "resource binding and hierarchy reference must be provided together"
            )
        _validate_sandbox_configuration(sandbox_configuration)
        self.sandbox_configuration = copy.deepcopy(
            sandbox_configuration
        )
        sandbox_binding = publish_immutable_json(
            Path(controller_reference["controller_root"])
            / "experiment-sandbox-configuration.json",
            self.sandbox_configuration,
            label="experiment sandbox configuration",
        )
        self.sandbox_configuration_sha256 = sandbox_binding[
            "sha256"
        ]
        if type(common_finalizer) is not ExperimentCommonFinalizer:
            raise ExperimentModeError(
                "common experiment finalizer authority is unavailable"
            )
        if (
            common_finalizer.runtime_release_identity
            != self.runtime_release_identity
        ):
            raise ExperimentModeError(
                "common finalizer release differs from run authority"
            )
        self.common_finalizer = common_finalizer
        self.common_contract_sha256 = canonical_json_sha256(
            _common_mode_contract(
                protocol,
                self.sandbox_configuration_sha256,
                resource_envelope_binding=self.resource_envelope_binding,
            )
        )
        publish_experiment_mode_authority(
            authority_root,
            experiment_run_id=run_manifest["experiment_run_id"],
            protocol_sha256=run_manifest["protocol_sha256"],
            run_manifest_sha256=canonical_json_sha256(run_manifest),
            mode=run_manifest["mode"],
            model_policy=_model_policy(protocol),
            tool_budget_risk_target=protocol["environment"].get(
                "benchmark_risk_target"
            ),
            controller_reference=controller_reference,
            sandbox_configuration_sha256=(
                self.sandbox_configuration_sha256
            ),
        )
        _publish_mode_order_authority(
            self.mode_sequence_root,
            protocol,
        )

    def execute(self, adapter):
        mode = self.run_manifest["mode"]
        if getattr(adapter, "mode", None) != mode:
            raise ExperimentModeError(
                "adapter mode differs from run manifest"
            )
        expected_adapter = {
            "single_codex": SingleCodexModeAdapter,
            "agentteam_direct": AgentTeamDirectModeAdapter,
            "agentteam_full": AgentTeamFullModeAdapter,
        }[mode]
        if type(adapter) is not expected_adapter:
            raise ExperimentModeError(
                "mode requires its concrete protocol adapter"
            )
        request = ExperimentModeRequest(
            protocol=copy.deepcopy(self.protocol),
            run_manifest=copy.deepcopy(self.run_manifest),
            run_dir=str(self.run_dir),
            project_root=str(self.project_root),
            authority_root=str(self.authority_root),
            controller_reference=copy.deepcopy(
                self.controller_reference
            ),
            common_contract_sha256=self.common_contract_sha256,
            model_policy=_model_policy(self.protocol),
            sandbox_configuration=copy.deepcopy(
                self.sandbox_configuration
            ),
            runtime_release_identity=copy.deepcopy(
                self.runtime_release_identity
            ),
            resource_envelope_binding=copy.deepcopy(
                self.resource_envelope_binding
            ),
            resource_hierarchy_reference=copy.deepcopy(
                self.resource_hierarchy_reference
            ),
        )
        adapter.preflight(request)
        sequence = _begin_mode_execution(
            self.mode_sequence_root,
            self.protocol,
            self.run_manifest,
        )
        if sequence["execution_status"] == "already_completed":
            return _replayed_mode_result(
                self.run_dir,
                self.run_manifest,
            )
        if sequence["execution_status"] == "previously_failed":
            raise ExperimentModeError(
                "mode execution previously failed; inspect terminal authority"
            )
        if sequence["execution_status"] == "interrupted":
            error = ExperimentModeError(
                "interrupted mode execution requires lifecycle recovery"
            )
            recovery_status = _reconcile_mode_invocations(request)
            if recovery_status == "terminal_ready":
                adapter_result = _load_adapter_result_checkpoint(
                    request,
                    sequence["attempt_index"],
                )
                if adapter_result is not None:
                    try:
                        invocation_set_reference = (
                            publish_registered_model_invocation_set_reference(
                                request.authority_root,
                                request.run_manifest["experiment_run_id"],
                            )
                        )
                        invocation_manifest = (
                            load_model_invocation_set_reference(
                                invocation_set_reference,
                                request.authority_root,
                            )
                        )
                        invocation_count = sum(
                            len(item["invocation_ids"])
                            for item in invocation_manifest["invocation_sets"]
                        )
                        mode_result = _normalize_mode_result(
                            request,
                            mode,
                            adapter_result,
                            authoritative_invocation_count=invocation_count,
                        )
                        finalized = self.common_finalizer(
                            request=request,
                            mode_result=copy.deepcopy(mode_result),
                            invocation_set_reference=copy.deepcopy(
                                invocation_set_reference
                            ),
                        )
                        if not isinstance(finalized, dict):
                            raise ExperimentModeError(
                                "common experiment finalizer returned an invalid result"
                            )
                    except Exception as recovery_error:
                        _publish_failure_finalization_diagnostic(
                            request,
                            original_error=error,
                            finalizer_error=recovery_error,
                        )
                        raise ExperimentModeError(
                            "interrupted adapter result finalization failed"
                        ) from recovery_error
                    _complete_mode_execution(
                        self.mode_sequence_root,
                        self.protocol,
                        self.run_manifest,
                        sealed_result=finalized["sealed_result"],
                    )
                    return finalized
                recovered = self._finalize_adapter_failure(
                    request,
                    mode,
                    error,
                    invocation_set_reference=None,
                    mode_result=None,
                    adapter_result=None,
                )
                if recovered is not None:
                    _complete_mode_execution(
                        self.mode_sequence_root,
                        self.protocol,
                        self.run_manifest,
                        sealed_result=recovered["sealed_result"],
                    )
                    return recovered
            if recovery_status == "no_provider_started":
                _fail_mode_execution(
                    self.mode_sequence_root,
                    self.protocol,
                    self.run_manifest,
                    run_dir=self.run_dir,
                    error=error,
                )
            raise error
        invocation_set_reference = None
        adapter_result = None
        result = None
        try:
            adapter_result = adapter.execute(request)
            _publish_adapter_result_checkpoint(
                request,
                sequence["attempt_index"],
                adapter_result,
            )
            try:
                invocation_set_reference = (
                    publish_registered_model_invocation_set_reference(
                        request.authority_root,
                        request.run_manifest["experiment_run_id"],
                    )
                )
            except ExperimentSandboxError as exc:
                if (
                    str(exc) == "experiment lifecycle registry is empty"
                    and isinstance(adapter_result, dict)
                    and adapter_result.get("terminal_status")
                    not in {"completed", "budget_stopped"}
                ):
                    raise _runtime_launcher_failure(
                        adapter_result,
                        mode=mode,
                    ) from exc
                raise
            invocation_manifest = load_model_invocation_set_reference(
                invocation_set_reference,
                request.authority_root,
            )
            invocation_count = sum(
                len(item["invocation_ids"])
                for item in invocation_manifest["invocation_sets"]
            )
            result = _normalize_mode_result(
                request,
                mode,
                adapter_result,
                authoritative_invocation_count=invocation_count,
            )
            finalized = self.common_finalizer(
                request=request,
                mode_result=copy.deepcopy(result),
                invocation_set_reference=copy.deepcopy(
                    invocation_set_reference
                ),
            )
            if not isinstance(finalized, dict):
                raise ExperimentModeError(
                    "common experiment finalizer returned an invalid result"
                )
        except Exception as exc:
            if adapter_result is None:
                adapter_result = adapter.failure_context(request)
            recovered = self._finalize_adapter_failure(
                request,
                mode,
                exc,
                invocation_set_reference=invocation_set_reference,
                mode_result=result,
                adapter_result=adapter_result,
            )
            if recovered is not None:
                _complete_mode_execution(
                    self.mode_sequence_root,
                    self.protocol,
                    self.run_manifest,
                    sealed_result=recovered["sealed_result"],
                )
                return recovered
            recovery_status = _reconcile_mode_invocations(request)
            if recovery_status == "terminal_ready":
                recovered = self._finalize_adapter_failure(
                    request,
                    mode,
                    exc,
                    invocation_set_reference=None,
                    mode_result=result,
                    adapter_result=adapter_result,
                )
                if recovered is not None:
                    _complete_mode_execution(
                        self.mode_sequence_root,
                        self.protocol,
                        self.run_manifest,
                        sealed_result=recovered["sealed_result"],
                    )
                    return recovered
            if recovery_status != "no_provider_started":
                raise ExperimentModeError(
                    "interrupted provider remains fenced: "
                    f"{recovery_status}"
                ) from exc
            _fail_mode_execution(
                self.mode_sequence_root,
                self.protocol,
                self.run_manifest,
                run_dir=self.run_dir,
                error=exc,
            )
            raise
        _complete_mode_execution(
            self.mode_sequence_root,
            self.protocol,
            self.run_manifest,
            sealed_result=finalized["sealed_result"],
        )
        return finalized

    def _finalize_adapter_failure(
        self,
        request,
        mode,
        error,
        *,
        invocation_set_reference,
        mode_result,
        adapter_result,
    ):
        try:
            if invocation_set_reference is None:
                invocation_set_reference = (
                    publish_registered_model_invocation_set_reference(
                        request.authority_root,
                        request.run_manifest["experiment_run_id"],
                    )
                )
            invocation_manifest = load_model_invocation_set_reference(
                invocation_set_reference,
                request.authority_root,
            )
            invocation_count = sum(
                len(item["invocation_ids"])
                for item in invocation_manifest["invocation_sets"]
            )
            failure_payload = {
                "terminal_status": "infrastructure_failed",
                "provider_invocation_count": invocation_count,
                "candidate_workspace": request.project_root,
                "taskpack": None,
                "adapter_output": {},
            }
            if isinstance(adapter_result, dict):
                failure_payload.update(copy.deepcopy(adapter_result))
            failure_payload["terminal_status"] = (
                "infrastructure_failed"
            )
            failure_payload["provider_invocation_count"] = (
                invocation_count
            )
            if isinstance(mode_result, dict):
                failure_result = copy.deepcopy(mode_result)
                failure_result["terminal_status"] = (
                    "infrastructure_failed"
                )
                failure_result["provider_invocation_count"] = (
                    invocation_count
                )
            else:
                failure_result = _normalize_mode_result(
                    request,
                    mode,
                    failure_payload,
                    authoritative_invocation_count=invocation_count,
                )
            try:
                _validated_candidate_workspace(
                    request,
                    failure_result,
                )
            except ExperimentModeError:
                failure_result["candidate_workspace"] = (
                    request.project_root
                )
            prior_output = failure_result.get("adapter_output")
            if not isinstance(prior_output, dict):
                prior_output = {}
            failure_result["adapter_output"] = {
                **prior_output,
                "failure_recovery": {
                    "terminal_status": "infrastructure_failed",
                    "error_type": type(error).__name__,
                    "error_sha256": hashlib.sha256(
                        str(error).encode("utf-8")
                    ).hexdigest(),
                },
            }
            return self.common_finalizer(
                request=request,
                mode_result=failure_result,
                invocation_set_reference=invocation_set_reference,
            )
        except Exception as finalizer_error:
            _publish_failure_finalization_diagnostic(
                request,
                original_error=error,
                finalizer_error=finalizer_error,
            )
            return None


def _adapter_result_checkpoint_path(request, attempt_index):
    if (
        not isinstance(attempt_index, int)
        or isinstance(attempt_index, bool)
        or attempt_index < 1
    ):
        raise ExperimentModeError(
            "experiment adapter result checkpoint attempt is invalid"
        )
    return (
        Path(request.run_dir)
        / "results"
        / "adapter-result-checkpoints"
        / f"attempt-{attempt_index:04d}.json"
    )


def _publish_adapter_result_checkpoint(
    request,
    attempt_index,
    adapter_result,
):
    if not isinstance(adapter_result, dict):
        raise ExperimentModeError("mode adapter result must be an object")
    payload = {
        "schema_version": ADAPTER_RESULT_CHECKPOINT_SCHEMA_VERSION,
        "experiment_run_id": request.run_manifest["experiment_run_id"],
        "run_manifest_sha256": canonical_json_sha256(request.run_manifest),
        "mode": request.run_manifest["mode"],
        "attempt_index": attempt_index,
        "adapter_result": copy.deepcopy(adapter_result),
    }
    publish_immutable_json(
        _adapter_result_checkpoint_path(request, attempt_index),
        payload,
        label="experiment adapter result checkpoint",
    )
    return payload


def _load_adapter_result_checkpoint(request, attempt_index):
    path = _adapter_result_checkpoint_path(request, attempt_index)
    if not path.exists() and not path.is_symlink():
        return None
    if path.is_symlink() or not path.is_file():
        raise ExperimentModeError(
            "experiment adapter result checkpoint is unsafe"
        )
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ExperimentModeError(
            "experiment adapter result checkpoint is unreadable"
        ) from exc
    if (
        not isinstance(payload, dict)
        or payload.get("schema_version")
        != ADAPTER_RESULT_CHECKPOINT_SCHEMA_VERSION
        or payload.get("experiment_run_id")
        != request.run_manifest["experiment_run_id"]
        or payload.get("run_manifest_sha256")
        != canonical_json_sha256(request.run_manifest)
        or payload.get("mode") != request.run_manifest["mode"]
        or payload.get("attempt_index") != attempt_index
        or not isinstance(payload.get("adapter_result"), dict)
    ):
        raise ExperimentModeError(
            "experiment adapter result checkpoint is invalid"
        )
    return copy.deepcopy(payload["adapter_result"])


def _publish_failure_finalization_diagnostic(
    request,
    *,
    original_error,
    finalizer_error,
):
    payload = {
        "schema_version": "experiment_failure_finalization_diagnostic.v1",
        "experiment_run_id": request.run_manifest["experiment_run_id"],
        "mode": request.run_manifest["mode"],
        "original_error": {
            "type": type(original_error).__name__,
            "message_sha256": hashlib.sha256(
                str(original_error).encode("utf-8")
            ).hexdigest(),
        },
        "finalizer_error": {
            "type": type(finalizer_error).__name__,
            "message": str(finalizer_error)[:2000],
            "message_sha256": hashlib.sha256(
                str(finalizer_error).encode("utf-8")
            ).hexdigest(),
        },
    }
    diagnostic_id = canonical_json_sha256(payload)
    publish_immutable_json(
        Path(request.run_dir)
        / "results"
        / "failure-finalization-diagnostics"
        / f"{diagnostic_id}.json",
        payload,
        label="experiment failure finalization diagnostic",
    )


def execute_bound_experiment_mode(
    bound_run,
    *,
    sandbox_configuration,
    adapter,
    common_finalizer,
    resource_envelope_binding=None,
    resource_hierarchy_reference=None,
):
    """Execute one previously allocated immutable run through its mode."""

    if (
        not isinstance(bound_run, dict)
        or not isinstance(bound_run.get("run_manifest"), dict)
        or not bound_run.get("run_dir")
        or not isinstance(bound_run.get("binding"), dict)
        or not isinstance(
            bound_run["binding"].get("runtime_release"),
            dict,
        )
    ):
        raise ExperimentModeError(
            "bound experiment run is invalid"
        )
    protocol = bound_run.get("protocol")
    if protocol is None and bound_run.get("protocol_path"):
        protocol_path = Path(bound_run["protocol_path"]).resolve(
            strict=True
        )
        if protocol_path.is_symlink() or not protocol_path.is_file():
            raise ExperimentModeError(
                "bound experiment protocol authority is unsafe"
            )
        try:
            protocol = json.loads(
                protocol_path.read_text(encoding="utf-8")
            )
        except (OSError, ValueError) as exc:
            raise ExperimentModeError(
                "bound experiment protocol authority is unreadable"
            ) from exc
    if not isinstance(protocol, dict):
        raise ExperimentModeError(
            "bound experiment protocol is unavailable"
        )
    protocol = copy.deepcopy(protocol)
    run_manifest = copy.deepcopy(bound_run["run_manifest"])
    validate_experiment_protocol(protocol)
    validate_experiment_run_manifest(run_manifest, protocol)
    if canonical_json_sha256(protocol) != bound_run["binding"].get(
        "protocol_sha256"
    ):
        raise ExperimentModeError(
            "bound experiment protocol digest changed"
        )
    validated = validate_resume_binding(
        bound_run["run_dir"],
        protocol=protocol,
        run_manifest=run_manifest,
        runtime_release=bound_run["binding"]["runtime_release"],
        repository=protocol["repository"],
        stable_request_key=run_manifest["stable_request_key"],
        experiment_run_id=run_manifest["experiment_run_id"],
        protocol_sha256=run_manifest["protocol_sha256"],
        run_manifest_sha256=canonical_json_sha256(run_manifest),
    )
    if validated["binding"] != bound_run["binding"]:
        raise ExperimentModeError(
            "supplied experiment binding differs from allocation authority"
        )
    protocol = validated["protocol"]
    run_manifest = validated["run_manifest"]
    run_dir = Path(validated["run_dir"]).resolve(strict=True)
    terminal_result = run_dir / "results" / "terminal"
    if terminal_result.exists() or terminal_result.is_symlink():
        return _replayed_mode_result(run_dir, run_manifest)
    if resource_envelope_binding is not None:
        validate_protocol_resource_envelope(
            protocol,
            resource_envelope_binding,
            require_binding=True,
        )
        if not isinstance(resource_hierarchy_reference, dict):
            raise ExperimentModeError(
                "resource-bound mode requires a pilot-owner hierarchy reference"
            )
        resource_hierarchy = SystemdResourceHierarchy(
            resource_envelope_binding,
            run_id=resource_hierarchy_reference.get("run_id"),
            mode=run_manifest["mode"],
            owner_reference=resource_hierarchy_reference,
        )
        resource_hierarchy.prepare(check_host=False)
    snapshot = run_dir / "repository"
    if snapshot.exists():
        verify_clean_snapshot(snapshot, protocol["repository"])
    else:
        allocation = allocate_clean_snapshot(
            run_dir,
            protocol["repository"],
        )
        snapshot = Path(allocation["snapshot_path"])
    authority_root = run_dir / "authority"
    authority_root.mkdir(mode=0o700, exist_ok=True)
    controller_root, mode_sequence_root = _experiment_controller_roots(
        run_dir,
        protocol,
    )
    mode_sequence_root.mkdir(parents=True, mode=0o700, exist_ok=True)
    controller = create_experiment_controller(
        controller_root,
        protocol_id=protocol["experiment_id"],
        max_total_tokens=protocol["budgets"]["max_total_tokens"],
        max_wall_time_seconds=protocol["budgets"][
            "max_wall_time_seconds"
        ],
        soft_warning_ratio=protocol["budgets"][
            "soft_warning_ratio"
        ],
        scored=protocol["scored"],
        protocol_sha256=canonical_json_sha256(protocol),
        operator_limits=protocol["operator_limits"],
        stage_token_policy=(
            protocol["budgets"].get("full_mode_stage_token_policy")
            if run_manifest["mode"] == "agentteam_full"
            else None
        ),
    )
    mode_controller = ExperimentModeController(
        protocol=protocol,
        run_manifest=run_manifest,
        run_dir=run_dir,
        project_root=snapshot,
        authority_root=authority_root,
        controller_reference=controller.reference,
        sandbox_configuration=sandbox_configuration,
        common_finalizer=common_finalizer,
        runtime_release_identity=bound_run["binding"][
            "runtime_release"
        ],
        mode_sequence_root=mode_sequence_root,
        resource_envelope_binding=resource_envelope_binding,
        resource_hierarchy_reference=resource_hierarchy_reference,
    )
    with acquire_controller_lease(
        run_dir,
        controller_id=f"mode-controller-{os.getpid()}",
    ):
        return mode_controller.execute(adapter)


def _experiment_controller_roots(run_dir, protocol):
    """Separate one run's budget lane from protocol-wide mode sequencing."""

    run_dir = Path(run_dir).resolve()
    return (
        run_dir / "controller",
        run_dir.parent.parent / "controllers" / canonical_json_sha256(protocol),
    )


class SingleCodexModeAdapter:
    """Execute one fresh provider call without AgentTeam task context."""

    mode = "single_codex"

    def __init__(self, provider=None):
        provider = provider or NativeSingleCodexProvider()
        if type(provider) is not NativeSingleCodexProvider:
            raise ExperimentModeError(
                "single mode requires the native Codex provider"
            )
        self.provider = provider

    def preflight(self, _request):
        return None

    def failure_context(self, request):
        return {
            "candidate_workspace": request.project_root,
            "taskpack": None,
            "adapter_output": {},
        }

    def execute(self, request):
        prompt = _single_codex_prompt(request.protocol)
        tool_route = _invocation_tool_budget_route(
            request,
            role="implementation_worker",
        )
        model_policy = (
            tool_route["policy"]
            if tool_route is not None
            else request.model_policy
        )
        invocation_context = _experiment_invocation_context(
            request,
            usage_stage="single_codex",
            taskpack_id="SINGLE-CODEX-NONE",
        )
        invocation_context.update(
            _register_provider_launch(
                request,
                lifecycle_id="single-codex",
                workspace_root=request.project_root,
                usage_stage="single_codex",
                taskpack_id="SINGLE-CODEX-NONE",
                model_policy=model_policy,
                tool_budget_route=tool_route,
            )
        )
        if tool_route is not None:
            invocation_context["tool_budget_routing"] = tool_route
        result = self.provider(
            project_root=request.project_root,
            prompt=prompt,
            model_policy=copy.deepcopy(model_policy),
            invocation_context=invocation_context,
        )
        if not isinstance(result, dict):
            raise ExperimentModeError(
                "single Codex provider returned an invalid result"
            )
        result = copy.deepcopy(result)
        result["provider_invocation_count"] = 1
        result["taskpack"] = None
        result["candidate_workspace"] = request.project_root
        return result


class NativeSingleCodexProvider:
    """One fresh live Codex call through the registered provider boundary."""

    def __init__(
        self,
        *,
        timeout_seconds=600,
    ):
        self.timeout_seconds = int(timeout_seconds)

    def __call__(
        self,
        *,
        project_root,
        prompt,
        model_policy,
        invocation_context,
    ):
        command = [
            "codex",
            "exec",
            "--skip-git-repo-check",
            "-C",
            str(project_root),
            "-s",
            model_policy["sandbox_policy"],
            "--json",
            "-m",
            model_policy["model"],
            "-c",
            (
                "model_reasoning_effort="
                f"{model_policy['reasoning_profile']}"
            ),
        ]
        command = _with_experiment_codex_context_policy(
            command,
            model_policy,
        )
        command.append("-")
        supported = is_supported_codex_command(command)
        if not supported:
            raise ExperimentModeError(
                "native single mode requires the Codex executable"
            )
        context = {
            **copy.deepcopy(invocation_context),
            "runtime_execution_session_id": (
                f"SINGLE-SESSION-{uuid.uuid4().hex}"
            ),
            "lifecycle_owner_token": (
                f"SINGLE-OWNER-{uuid.uuid4().hex}"
            ),
            "agent_id": "single-codex-controller",
            "role": "implementation_worker",
            "backend": "codex",
            "model": model_policy["model"],
            "reasoning_profile": model_policy[
                "reasoning_profile"
            ],
            "coverage_class": "supported_model_invocation",
        }
        invocation = ModelInvocationCall(
            context["model_invocation_authority_root"],
            context,
            supported=True,
        )
        execution = invocation.execute(
            command,
            cwd=project_root,
            input_text=prompt,
            timeout_seconds=self.timeout_seconds,
        )
        infrastructure_failure = _provider_infrastructure_failure(execution)
        invocation_terminal_status = (
            "completed"
            if execution.returncode == 0 and infrastructure_failure is None
            else "failed"
        )
        invocation.finalize(invocation_terminal_status, execution)
        return {
            "terminal_status": (
                "infrastructure_failed"
                if infrastructure_failure is not None
                else invocation_terminal_status
            ),
            "adapter_output": {
                "returncode": execution.returncode,
                "invocation_id": invocation.lifecycle.invocation_id,
                "infrastructure_failure": infrastructure_failure,
            },
        }


def _provider_infrastructure_failure(execution):
    """Return a stable class for provider-success/tool-host failures."""

    combined = f"{execution.stdout}\n{execution.stderr}".lower()
    signatures = {
        "codex_code_mode_host_unavailable": (
            "failed to spawn code-mode host",
            "codex-code-mode-host",
        ),
    }
    for failure_class, fragments in signatures.items():
        if all(fragment in combined for fragment in fragments):
            return failure_class
    return None


class AgentTeamDirectModeAdapter:
    """Run only the preregistered frozen taskpack on the trusted snapshot."""

    mode = "agentteam_direct"

    def __init__(
        self,
        frozen_taskpack_dir,
        *,
        semantic_authority_sha256=None,
        runtime_taskpack_sha256=None,
        integration_verification_command=None,
        integration_verification_timeout_seconds=600,
    ):
        self.frozen_taskpack_dir = str(
            Path(frozen_taskpack_dir).resolve(strict=True)
        )
        self.semantic_authority_sha256 = semantic_authority_sha256
        self.runtime_taskpack_sha256 = runtime_taskpack_sha256
        self.integration_verification_command = copy.deepcopy(
            integration_verification_command
        )
        self.integration_verification_timeout_seconds = (
            integration_verification_timeout_seconds
        )

    def preflight(self, request):
        expected = request.protocol["direct_taskpack"]["sha256"]
        runtime_expected = self.runtime_taskpack_sha256 or expected
        if (
            self.semantic_authority_sha256 is not None
            and self.semantic_authority_sha256 != expected
        ):
            raise ExperimentModeError(
                "direct taskpack semantic authority differs from protocol"
            )
        snapshot_root = (
            Path(request.authority_root)
            / "direct-taskpack-snapshot"
        )
        try:
            if not snapshot_root.exists():
                staging = snapshot_root.with_name(
                    snapshot_root.name + f".{uuid.uuid4().hex}.tmp"
                )
                try:
                    shutil.copytree(
                        self.frozen_taskpack_dir,
                        staging,
                        symlinks=True,
                    )
                    verify_frozen_taskpack_digest(staging, runtime_expected)
                    staging.rename(snapshot_root)
                finally:
                    if staging.exists():
                        shutil.rmtree(staging)
                _make_tree_read_only(snapshot_root)
            verified = verify_frozen_taskpack_digest(
                snapshot_root,
                runtime_expected,
            )
        except TaskpackValidationError as exc:
            raise ExperimentModeError(
                f"direct taskpack digest validation failed: {exc}"
            ) from exc
        return {
            **verified,
            "semantic_authority_sha256": expected,
            "runtime_taskpack_sha256": runtime_expected,
            "frozen_taskpack_dir": str(snapshot_root.resolve()),
        }

    def execute(self, request):
        verified = self.preflight(request)
        from .agentteam import _run_frozen_taskpack

        run_root = Path(request.run_dir) / "agentteam-runtime"
        launched = _run_frozen_taskpack(
            frozen_taskpack_dir=verified["frozen_taskpack_dir"],
            run_root=str(run_root),
            trusted_project_root=request.project_root,
            trusted_verification_command=(
                self.integration_verification_command
                or request.protocol["acceptance"]["command"]
            ),
            trusted_verification_timeout_seconds=(
                self.integration_verification_timeout_seconds
            ),
            experiment_runtime_context=(
                _experiment_runtime_context(request)
            ),
            trusted_codex_command=(
                _with_experiment_codex_context_policy(
                    ["codex", "exec"],
                    request.model_policy,
                )
            ),
            inherit_launcher_selection=False,
        )
        result = _normalize_runtime_launcher_output(
            launched,
            mode="direct",
            run_root=run_root,
            taskpack_id=verified["taskpack_id"],
            fallback_workspace=request.project_root,
        )
        result["taskpack"] = {
            **verified,
            "source": "preregistered",
        }
        return result

    def failure_context(self, request):
        verified = self.preflight(request)
        run_root = Path(request.run_dir) / "agentteam-runtime"
        return {
            "candidate_workspace": (
                _integration_candidate_workspace(
                    run_root,
                    verified["taskpack_id"],
                )
                or request.project_root
            ),
            "taskpack": {
                **verified,
                "source": "preregistered",
            },
            "adapter_output": {},
        }


def _make_tree_read_only(root):
    root = Path(root)
    for path in sorted(
        root.rglob("*"),
        key=lambda item: len(item.parts),
        reverse=True,
    ):
        if path.is_symlink():
            raise ExperimentModeError(
                "direct taskpack snapshot contains a symlink"
            )
        path.chmod(0o500 if path.is_dir() else 0o400)
    root.chmod(0o500)


class AgentTeamFullModeAdapter:
    """Author, freeze, and execute a new taskpack without direct-taskpack input."""

    mode = "agentteam_full"

    def __init__(
        self,
        *,
        integration_verification_command=None,
        integration_verification_timeout_seconds=600,
    ):
        self._frozen_taskpack = None
        self.integration_verification_command = copy.deepcopy(
            integration_verification_command
        )
        self.integration_verification_timeout_seconds = (
            integration_verification_timeout_seconds
        )

    def preflight(self, _request):
        return None

    def execute(self, request):
        from .agentteam import _run_frozen_taskpack
        from .repo_map import build_deterministic_repo_map_handoff
        from .runtime_artifacts import seed_runtime_artifact
        from .taskpack import (
            REPO_MAP_HANDOFF_PATH,
            freeze_taskpack,
            load_taskpack,
            normalize_taskpack_for_direct_risk,
            satisfy_repo_map_with_controller_handoff,
        )
        from .taskpack_author import draft_taskpack_from_goal

        author_workspace, _branch = (
            create_independent_attempt_workspace(
                request.project_root,
                Path(request.run_dir) / "mode-workspaces",
                "AUTHOR",
                "WT-AUTHOR",
            )
        )
        draft_root = author_workspace / ".agentteam-author"
        draft_root.mkdir(mode=0o700)
        verification_profile = _protocol_acceptance_verification_profile(
            request,
            project_root=author_workspace,
        )
        author_tool_route = _invocation_tool_budget_route(
            request,
            role="taskpack_author",
        )
        author_model_policy = (
            author_tool_route["policy"]
            if author_tool_route is not None
            else request.model_policy
        )
        authored = draft_taskpack_from_goal(
            project_root=str(author_workspace),
            goal=_goal_text(request.protocol),
            draft_root=str(draft_root),
            taskpack_id="experiment-full-mode-author",
            author_runtime="codex",
            codex_command=_with_experiment_codex_context_policy(
                ["codex", "exec"],
                author_model_policy,
            ),
            codex_model=author_model_policy["model"],
            codex_timeout_seconds=int(
                request.protocol["budgets"]["max_wall_time_seconds"]
            ),
            verification_profile=verification_profile,
            author_invocation_context=_register_provider_launch(
                request,
                lifecycle_id="taskpack-author",
                workspace_root=str(author_workspace),
                usage_stage="taskpack_author",
                taskpack_id="experiment-full-mode-author",
                model_policy=author_model_policy,
                tool_budget_route=author_tool_route,
            ),
        )
        if (
            not isinstance(authored, dict)
            or not authored.get("taskpack_dir")
        ):
            raise ExperimentModeError(
                "full AgentTeam author returned no taskpack"
            )
        grounding_binding = None
        grounding_handoff = None
        benchmark_risk_target = request.protocol["environment"].get(
            "benchmark_risk_target"
        )
        if benchmark_risk_target in {"L0", "L1"}:
            grounding_binding = normalize_taskpack_for_direct_risk(
                authored["taskpack_dir"],
                implementation_risk_target=benchmark_risk_target,
            )
        elif benchmark_risk_target == "L2":
            grounding_binding = satisfy_repo_map_with_controller_handoff(
                authored["taskpack_dir"],
                implementation_risk_target=benchmark_risk_target,
            )
            grounded_taskpack = load_taskpack(authored["taskpack_dir"])
            implementation_tasks = [
                item
                for item in grounded_taskpack["backlog"].get("items", [])
                if isinstance(item, dict)
                and item.get("required_role") == "implementation_worker"
            ]
            if not implementation_tasks:
                raise ExperimentModeError(
                    "controller grounding requires an implementation task"
                )
            grounding_handoff = build_deterministic_repo_map_handoff(
                request.project_root,
                Path(request.run_dir) / "controller-grounding",
                _controller_grounding_task(
                    grounding_binding,
                    implementation_tasks,
                ),
                verification_commands=[
                    request.protocol["acceptance"]["command"]
                ],
            )
            if grounding_handoff["semantic_gaps"]:
                raise ExperimentModeError(
                    "deterministic grounding has unresolved semantic gaps"
                )
        frozen = freeze_taskpack(
            authored["taskpack_dir"],
            Path(request.run_dir) / "frozen",
            expected_authoring_mode=authored.get(
                "authoring_mode",
                "direct_draft",
            ),
        )
        if (
            not isinstance(frozen, dict)
            or not frozen.get("frozen_taskpack_dir")
            or not isinstance(frozen.get("manifest"), dict)
        ):
            raise ExperimentModeError(
                "full AgentTeam freeze returned invalid authority"
            )
        digest = frozen["manifest"].get("digest_sha256")
        if digest == request.protocol["direct_taskpack"]["sha256"]:
            raise ExperimentModeError(
                "full mode resolved to the preregistered direct taskpack"
            )
        self._frozen_taskpack = {
            "taskpack_id": frozen["manifest"].get("taskpack_id"),
            "digest_sha256": digest,
            "frozen_taskpack_dir": str(
                Path(frozen["frozen_taskpack_dir"]).resolve()
            ),
            "source": "authored",
        }
        run_root = Path(request.run_dir) / "agentteam-runtime"
        grounding_record = None
        if grounding_handoff is not None:
            runtime_output_dir = run_root / frozen["manifest"]["taskpack_id"]
            grounding_record = seed_runtime_artifact(
                runtime_output_dir,
                REPO_MAP_HANDOFF_PATH,
                grounding_handoff,
                task_id=grounding_binding["producer_task_id"],
                authority="deterministic_repo_context.v1",
            )
        launched = _run_frozen_taskpack(
            frozen_taskpack_dir=frozen["frozen_taskpack_dir"],
            run_root=str(run_root),
            trusted_project_root=request.project_root,
            trusted_verification_command=(
                self.integration_verification_command
                or request.protocol["acceptance"]["command"]
            ),
            trusted_verification_timeout_seconds=(
                self.integration_verification_timeout_seconds
            ),
            experiment_runtime_context=(
                _experiment_runtime_context(request)
            ),
            trusted_codex_command=(
                _with_experiment_codex_context_policy(
                    ["codex", "exec"],
                    request.model_policy,
                )
            ),
            inherit_launcher_selection=False,
        )
        result = _normalize_runtime_launcher_output(
            launched,
            mode="full",
            run_root=run_root,
            taskpack_id=frozen["manifest"].get("taskpack_id"),
            fallback_workspace=request.project_root,
        )
        result["taskpack"] = copy.deepcopy(self._frozen_taskpack)
        if grounding_handoff is not None:
            result["taskpack"]["grounding"] = {
                **grounding_binding,
                "artifact_sha256": grounding_record["sha256"],
                "semantic_gaps": [],
            }
        elif grounding_binding is not None:
            result["taskpack"]["risk_routing"] = grounding_binding
        return result

    def failure_context(self, request):
        taskpack = copy.deepcopy(self._frozen_taskpack)
        taskpack_id = (
            taskpack.get("taskpack_id")
            if isinstance(taskpack, dict)
            else None
        )
        return {
            "candidate_workspace": (
                _integration_candidate_workspace(
                    Path(request.run_dir) / "agentteam-runtime",
                    taskpack_id,
                )
                or request.project_root
            ),
            "taskpack": taskpack,
            "adapter_output": {},
        }


def _controller_grounding_task(grounding_binding, implementation_tasks):
    if len(implementation_tasks) == 1:
        return implementation_tasks[0]

    read_scope = []
    write_scope = []
    objectives = []
    for item in implementation_tasks:
        task_id = item.get("task_id")
        objective = item.get("objective")
        if isinstance(task_id, str) and task_id and isinstance(objective, str):
            objectives.append(f"{task_id}: {objective}")
        for field, target in (
            ("read_scope", read_scope),
            ("write_scope", write_scope),
        ):
            values = item.get(field)
            if not isinstance(values, list):
                continue
            for value in values:
                if isinstance(value, str) and value and value not in target:
                    target.append(value)
    return {
        "task_id": grounding_binding["producer_task_id"],
        "objective": "\n".join(objectives),
        "read_scope": read_scope,
        "write_scope": write_scope,
    }


def _normalize_runtime_launcher_output(
    value,
    *,
    mode,
    run_root,
    taskpack_id,
    fallback_workspace,
):
    if isinstance(value, dict):
        result = copy.deepcopy(value)
    else:
        returncode = getattr(value, "returncode", None)
        if not isinstance(returncode, int) or isinstance(
            returncode,
            bool,
        ):
            raise ExperimentModeError(
                f"{mode} AgentTeam runtime returned an invalid result"
            )
        result = {
            "terminal_status": (
                "completed" if returncode == 0 else "failed"
            ),
            "adapter_output": {
                "returncode": returncode,
                "stdout": str(
                    getattr(value, "stdout", "") or ""
                )[-4000:],
                "stderr": str(
                    getattr(value, "stderr", "") or ""
                )[-4000:],
            },
        }
    if not result.get("candidate_workspace"):
        result["candidate_workspace"] = (
            _integration_candidate_workspace(
                run_root,
                taskpack_id,
            )
            or str(Path(fallback_workspace).resolve(strict=True))
        )
    return result


def _runtime_launcher_failure(result, *, mode):
    output = (
        result.get("adapter_output")
        if isinstance(result.get("adapter_output"), dict)
        else {}
    )
    stderr = str(output.get("stderr") or "")
    diagnostic = (
        result.get("launcher_diagnostic")
        if isinstance(result.get("launcher_diagnostic"), dict)
        else {}
    )
    return ExperimentModeError(
        f"{mode} AgentTeam runtime failed before provider registration: "
        f"returncode={output.get('returncode')!r} "
        f"scheduler_status={output.get('scheduler_status')!r} "
        f"stderr_sha256={hashlib.sha256(stderr.encode('utf-8')).hexdigest()} "
        f"launcher_diagnostic_sha256={diagnostic.get('sha256')!r}"
    )


def _normalize_mode_result(
    request,
    mode,
    result,
    *,
    authoritative_invocation_count,
):
    if not isinstance(result, dict):
        raise ExperimentModeError("mode adapter result must be an object")
    status = result.get("terminal_status") or result.get("status")
    if status not in _TERMINAL_STATUSES:
        raise ExperimentModeError(
            "mode adapter returned an invalid terminal status"
        )
    reported_invocation_count = result.get(
        "provider_invocation_count"
    )
    invocation_count = authoritative_invocation_count
    if (
        not isinstance(invocation_count, int)
        or isinstance(invocation_count, bool)
        or invocation_count < 0
    ):
        raise ExperimentModeError(
            "mode adapter omitted provider invocation count"
        )
    if (
        reported_invocation_count is not None
        and reported_invocation_count != invocation_count
    ):
        raise ExperimentModeError(
            "adapter invocation count differs from controller registry"
        )
    if (
        result.get(
            "common_contract_sha256",
            request.common_contract_sha256,
        )
        != request.common_contract_sha256
    ):
        raise ExperimentModeError(
            "mode adapter changed the common input contract"
        )
    return {
        "schema_version": MODE_RESULT_SCHEMA_VERSION,
        "experiment_run_id": request.run_manifest[
            "experiment_run_id"
        ],
        "protocol_sha256": request.run_manifest["protocol_sha256"],
        "run_manifest_sha256": canonical_json_sha256(
            request.run_manifest
        ),
        "mode": mode,
        "terminal_status": status,
        "common_contract_sha256": request.common_contract_sha256,
        "provider_invocation_count": invocation_count,
        "project_root": request.project_root,
        "candidate_workspace": result.get("candidate_workspace"),
        "taskpack": copy.deepcopy(result.get("taskpack")),
        "retained_roots": copy.deepcopy(
            result.get("retained_roots", {})
        ),
        "adapter_output": copy.deepcopy(
            result.get("adapter_output", {})
        ),
    }


def _common_mode_contract(
    protocol,
    sandbox_configuration_sha256,
    *,
    resource_envelope_binding=None,
):
    contract = {
        "repository": copy.deepcopy(protocol["repository"]),
        "goal": copy.deepcopy(protocol["goal"]),
        "acceptance": copy.deepcopy(protocol["acceptance"]),
        "environment": copy.deepcopy(protocol["environment"]),
        "budgets": copy.deepcopy(protocol["budgets"]),
        "operator_limits": copy.deepcopy(protocol["operator_limits"]),
        "seed": protocol["seed"],
        "scored": protocol["scored"],
        "blind_gold": copy.deepcopy(protocol["blind_gold"]),
        "evaluator": copy.deepcopy(protocol["evaluator"]),
        "usage_contract_version": protocol["usage_contract_version"],
        "sandbox_configuration_sha256": (
            sandbox_configuration_sha256
        ),
    }
    if resource_envelope_binding is not None:
        from .resource_envelope import canonical_resource_envelope_sha256

        contract["resource_envelope_sha256"] = (
            canonical_resource_envelope_sha256(resource_envelope_binding)
        )
    return contract


def _model_policy(protocol):
    environment = protocol["environment"]
    policy = {
        "backend": environment["backend"],
        "codex_cli_version": environment["codex_cli_version"],
        "model": environment["model"],
        "reasoning_profile": environment["reasoning_profile"],
        "service_configuration_sha256": environment[
            "service_configuration_sha256"
        ],
        "sandbox_policy": environment["sandbox_policy"],
        "permission_policy": environment["permission_policy"],
        "network_policy": environment["network_policy"],
        "tool_allowlist": copy.deepcopy(
            environment["tool_allowlist"]
        ),
        "max_inflight_model_invocations": environment[
            "max_inflight_model_invocations"
        ],
    }
    try:
        context_policy = normalize_context_budget_policy(environment)
    except ValueError as exc:
        raise ExperimentModeError(
            f"experiment context policy is invalid: {exc}"
        ) from exc
    for field, value in context_policy.items():
        policy[field] = copy.deepcopy(value)
    return policy


def _invocation_tool_budget_route(request, *, role):
    try:
        normalized = normalize_context_budget_policy(request.model_policy)
        if set(normalized) != CONTEXT_BUDGET_POLICY_FIELDS:
            return None
        return select_tool_budget_route(
            request.model_policy,
            role=role,
            risk_target=request.protocol["environment"].get(
                "benchmark_risk_target",
                "L0",
            ),
        )
    except (KeyError, ValueError) as exc:
        raise ExperimentModeError(
            f"experiment tool budget route is invalid: {exc}"
        ) from exc


def _with_experiment_codex_context_policy(command, model_policy):
    """Append the frozen model-context controls to one Codex command."""

    command = list(command)
    try:
        arguments = codex_context_policy_arguments(model_policy)
    except ValueError as exc:
        raise ExperimentModeError(
            f"experiment context policy is invalid: {exc}"
        ) from exc
    command.extend(arguments)
    return command


def _single_codex_prompt(protocol):
    lines = [
        protocol["goal"]["summary"],
        "",
        "Constraints:",
        *(f"- {item}" for item in protocol["goal"]["constraints"]),
        "",
        "Acceptance command:",
        " ".join(protocol["acceptance"]["command"]),
    ]
    instructions = protocol["mode_instructions"]["single_codex"]
    if instructions:
        lines.extend(
            ["", "Mode instructions:", *(f"- {item}" for item in instructions)]
        )
    return "\n".join(lines)


def _goal_text(protocol):
    return "\n".join(
        [
            protocol["goal"]["summary"],
            *(f"- {item}" for item in protocol["goal"]["constraints"]),
        ]
    )


def _protocol_acceptance_verification_profile(request, *, project_root):
    command = copy.deepcopy(request.protocol["acceptance"]["command"])
    profile = {"correctness": {"command": command}}
    try:
        _normalize_taskpack_verification_profile(
            profile,
            project_root=project_root,
        )
    except TaskpackValidationError as exc:
        raise ExperimentModeError(
            f"protocol acceptance command is not usable by full-mode author: {exc}"
        ) from exc
    return profile


def _experiment_invocation_context(
    request,
    *,
    usage_stage,
    taskpack_id,
):
    context = {
        "project": Path(request.project_root).name,
        "run_id": request.run_manifest["experiment_run_id"],
        "taskpack_id": taskpack_id,
        "usage_stage": usage_stage,
        "experiment_authority_root": request.authority_root,
        "experiment_controller_reference": copy.deepcopy(
            request.controller_reference
        ),
        "experiment_controller_required": True,
        "provider_resume_mode": "new",
    }
    if request.resource_envelope_binding is not None:
        context.update(
            {
                "experiment_mode": request.run_manifest["mode"],
                "resource_envelope_binding": copy.deepcopy(
                    request.resource_envelope_binding
                ),
                "resource_envelope_required": True,
                "resource_project_id": request.resource_hierarchy_reference[
                    "run_id"
                ],
                "resource_hierarchy_reference": copy.deepcopy(
                    request.resource_hierarchy_reference
                ),
            }
        )
    return context


def _experiment_runtime_context(request, usage_stage=None):
    context = {
        "schema_version": "experiment_runtime_context.v1",
        "experiment_run_id": request.run_manifest[
            "experiment_run_id"
        ],
        "protocol_sha256": request.run_manifest["protocol_sha256"],
        "run_manifest_sha256": canonical_json_sha256(
            request.run_manifest
        ),
        "authority_root": request.authority_root,
        "mode": request.run_manifest["mode"],
        "repository_identity": copy.deepcopy(
            request.protocol["repository"]
        ),
        "controller_reference": copy.deepcopy(
            request.controller_reference
        ),
        "controller_required": True,
        "independent_attempt_workspaces": True,
        "model_policy": copy.deepcopy(request.model_policy),
        "benchmark_risk_target": request.protocol["environment"].get(
            "benchmark_risk_target",
            "L0",
        ),
        "provider_timeout_seconds": int(
            request.protocol["budgets"]["max_wall_time_seconds"]
        ),
        "sandbox_configuration": copy.deepcopy(
            request.sandbox_configuration
        ),
        "sandbox_configuration_sha256": canonical_json_sha256(
            request.sandbox_configuration
        ),
    }
    if usage_stage is not None:
        context["usage_stage"] = usage_stage
    if request.resource_envelope_binding is not None:
        context.update(
            {
                "resource_envelope_binding": copy.deepcopy(
                    request.resource_envelope_binding
                ),
                "resource_envelope_required": True,
                "resource_project_id": request.resource_hierarchy_reference[
                    "run_id"
                ],
                "resource_hierarchy_reference": copy.deepcopy(
                    request.resource_hierarchy_reference
                ),
            }
        )
    return context


def _register_provider_launch(
    request,
    *,
    lifecycle_id,
    workspace_root,
    usage_stage,
    taskpack_id,
    model_policy=None,
    tool_budget_route=None,
):
    configuration = request.sandbox_configuration
    required = {
        "runtime_views",
        "library_views",
        "credential_mounts",
        "environment",
        "canary_path",
    }
    if not isinstance(configuration, dict) or set(configuration) != required:
        raise ExperimentModeError(
            "experiment sandbox configuration is invalid"
        )
    selected_model_policy = copy.deepcopy(
        model_policy or request.model_policy
    )
    lifecycle_root = experiment_lifecycle_authority_root(
        request.authority_root,
        lifecycle_id,
    )
    descriptor = build_provider_sandbox_descriptor(
        workspace_root,
        runtime_views=configuration["runtime_views"],
        library_views=configuration["library_views"],
        credential_mounts=configuration["credential_mounts"],
        environment=configuration["environment"],
        network_policy=selected_model_policy["network_policy"],
        repository_identity=_repository_identity(request.protocol),
        forbidden_paths=[configuration["canary_path"]],
    )
    sandbox_reference = publish_provider_sandbox_reference(
        request.authority_root,
        descriptor,
        configuration["canary_path"],
        reference_id=f"{lifecycle_id}-sandbox",
    )
    publish_experiment_launch_registration(
        request.authority_root,
        lifecycle_root,
        experiment_run_id=request.run_manifest["experiment_run_id"],
        protocol_sha256=request.run_manifest["protocol_sha256"],
        run_manifest_sha256=canonical_json_sha256(
            request.run_manifest
        ),
        mode=request.run_manifest["mode"],
        usage_stage=usage_stage,
        taskpack_id=taskpack_id,
        workspace_root=workspace_root,
        sandbox_reference=sandbox_reference,
        controller_reference=request.controller_reference,
        model_policy=selected_model_policy,
        tool_budget_route=tool_budget_route,
    )
    return {
        **_experiment_invocation_context(
            request,
            usage_stage=usage_stage,
            taskpack_id=taskpack_id,
        ),
        "experiment_sandbox_reference": sandbox_reference,
        "experiment_sandbox_required": True,
        "model_invocation_authority_root": str(lifecycle_root),
        "model": selected_model_policy["model"],
        "reasoning_profile": selected_model_policy[
            "reasoning_profile"
        ],
        **(
            {"tool_budget_routing": copy.deepcopy(tool_budget_route)}
            if tool_budget_route is not None
            else {}
        ),
    }


def _validate_sandbox_configuration(configuration):
    required = {
        "runtime_views",
        "library_views",
        "credential_mounts",
        "environment",
        "canary_path",
    }
    if not isinstance(configuration, dict) or set(configuration) != required:
        raise ExperimentModeError(
            "experiment sandbox configuration is invalid"
        )
    _validate_local_proxy_environment(configuration["environment"])
    return configuration


def _validate_local_proxy_environment(environment):
    if not isinstance(environment, dict):
        raise ExperimentModeError(
            "experiment sandbox environment is invalid"
        )
    proxy_names = {
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "ALL_PROXY",
        "http_proxy",
        "https_proxy",
        "all_proxy",
    }
    for name in sorted(proxy_names.intersection(environment)):
        value = environment[name]
        if not isinstance(value, str):
            raise ExperimentModeError(
                "experiment provider proxy must be a string"
            )
        parsed = urlsplit(value)
        try:
            port = parsed.port
        except ValueError:
            port = None
        if (
            parsed.scheme not in {"http", "https"}
            or parsed.hostname not in {"127.0.0.1", "::1"}
            or port is None
            or parsed.username is not None
            or parsed.password is not None
            or parsed.path not in {"", "/"}
            or parsed.query
            or parsed.fragment
        ):
            raise ExperimentModeError(
                "experiment provider proxy must be a credential-free "
                "loopback HTTP URL"
            )


def _repository_identity(protocol):
    repository = protocol["repository"]
    return {
        field: repository[field]
        for field in ("commit", "tree", "git_object_format")
    }


def _integration_candidate_workspace(run_root, taskpack_id):
    if not isinstance(taskpack_id, str) or not taskpack_id:
        return None
    state_path = (
        Path(run_root)
        / taskpack_id
        / "state"
        / "two_phase_scheduler_state.json"
    )
    if not state_path.is_file() or state_path.is_symlink():
        return None
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    baseline = (
        state.get("integration_baseline")
        if isinstance(state, dict)
        else None
    )
    baseline_candidate = (
        baseline.get("integration_baseline_worktree_path")
        if isinstance(baseline, dict)
        else None
    )
    accepted_result = None
    steps = state.get("steps", []) if isinstance(state, dict) else []
    if isinstance(steps, list):
        for step in reversed(steps):
            result = step.get("result") if isinstance(step, dict) else None
            if isinstance(result, dict) and result.get("validation_status") == "accepted":
                accepted_result = result
                break
    accepted_attempt = (
        accepted_result.get("worktree_path")
        if isinstance(accepted_result, dict)
        else None
    )
    integration_verified = bool(
        isinstance(accepted_result, dict)
        and (
            accepted_result.get("integration_verification_status") == "passed"
            or accepted_result.get("integration_status") == "verified_noop"
        )
    )
    candidates = (
        [baseline_candidate, accepted_attempt]
        if integration_verified
        else [accepted_attempt, baseline_candidate]
    )
    for candidate in candidates:
        if not isinstance(candidate, str) or not candidate:
            continue
        try:
            return str(Path(candidate).resolve(strict=True))
        except OSError:
            continue
    return None


def _validated_candidate_workspace(request, mode_result):
    value = mode_result.get("candidate_workspace")
    if not isinstance(value, str) or not value:
        raise ExperimentModeError(
            "mode result omitted the candidate workspace"
        )
    candidate = Path(value).resolve(strict=True)
    run_dir = Path(request.run_dir).resolve(strict=True)
    try:
        candidate.relative_to(run_dir)
    except ValueError as exc:
        raise ExperimentModeError(
            "candidate workspace is outside the bound run"
        ) from exc
    if not candidate.is_dir() or candidate.is_symlink():
        raise ExperimentModeError(
            "candidate workspace is not a regular directory"
        )
    try:
        state = certify_candidate_repository(
            candidate,
            _repository_identity(request.protocol),
        )
    except Exception as exc:
        raise ExperimentModeError(
            "candidate workspace is not a standalone certified repository"
        ) from exc
    return candidate, state


def _validate_common_evaluation(
    request,
    evaluation,
    *,
    expected_path,
):
    if not isinstance(evaluation, dict):
        raise ExperimentModeError(
            "common evaluator returned an invalid result"
        )
    evaluation = copy.deepcopy(evaluation)
    required = {"evaluation_status", "evaluator_sha256"}
    if not required.issubset(evaluation):
        raise ExperimentModeError(
            "common evaluator result is incomplete"
        )
    if evaluation["evaluation_status"] not in {
        "passed",
        "failed",
        "blocked",
    }:
        raise ExperimentModeError(
            "common evaluator returned an invalid status"
        )
    if (
        evaluation["evaluator_sha256"]
        != request.protocol["evaluator"]["artifact_sha256"]
    ):
        raise ExperimentModeError(
            "common evaluator digest differs from protocol"
        )
    run_dir = Path(request.run_dir).resolve(strict=True)
    path = Path(expected_path).resolve(strict=True)
    try:
        relative_path = path.relative_to(run_dir)
    except ValueError as exc:
        raise ExperimentModeError(
            "common evaluation evidence is outside the bound run"
        ) from exc
    if not path.is_file() or path.is_symlink():
        raise ExperimentModeError(
            "common evaluation evidence is not a regular file"
        )
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    reported_digest = evaluation.get("evaluation_sha256", digest)
    if reported_digest != digest:
        raise ExperimentModeError(
            "common evaluation evidence digest changed"
        )
    evaluation["evaluation_path"] = str(path)
    evaluation["evaluation_relative_path"] = str(relative_path)
    evaluation["evaluation_sha256"] = digest
    return evaluation


def _common_retained_roots(request, mode_result):
    run_dir = Path(request.run_dir).resolve(strict=True)
    defaults = {
        "prompt": run_dir / "retained" / "prompt",
        "context": run_dir / "retained" / "context",
        "taskpack": run_dir / "retained" / "taskpack",
        "artifacts": run_dir / "artifacts",
    }
    retained = {}
    supplied = mode_result.get("retained_roots")
    for group, default in defaults.items():
        default.mkdir(parents=True, mode=0o700, exist_ok=True)
        publish_immutable_json(
            default / "mode-input.json",
            {
                "schema_version": "experiment_retained_mode_input.v1",
                "experiment_run_id": request.run_manifest[
                    "experiment_run_id"
                ],
                "mode": request.run_manifest["mode"],
                "common_contract_sha256": (
                    request.common_contract_sha256
                ),
                "group": group,
            },
            label=f"retained {group} input",
        )
        paths = [str(default)]
        values = (
            supplied.get(group)
            if isinstance(supplied, dict)
            else None
        )
        if isinstance(values, (str, os.PathLike)):
            values = [values]
        if isinstance(values, (list, tuple)):
            for value in values:
                path = Path(value).resolve(strict=True)
                try:
                    path.relative_to(run_dir)
                except ValueError as exc:
                    raise ExperimentModeError(
                        f"retained {group} root is outside the bound run"
                    ) from exc
                if path.is_symlink():
                    raise ExperimentModeError(
                        f"retained {group} root is unsafe"
                    )
                paths.append(str(path))
        retained[group] = sorted(set(paths))
    return retained


def _publish_candidate_patch(request, candidate_workspace):
    artifacts = Path(request.run_dir).resolve(strict=True) / "artifacts"
    artifacts.mkdir(parents=True, mode=0o700, exist_ok=True)
    patch_path = artifacts / "candidate.patch"
    reference_path = artifacts / "candidate-patch.json"
    scored_path = artifacts / "scored-candidate.patch"
    supplemental_path = artifacts / "supplemental-tests.patch"
    policy = (
        request.protocol.get("evaluator", {}).get("candidate_patch_policy", {})
        if isinstance(request.protocol, dict)
        else {}
    )
    split_tests = policy.get("submission") == (
        "production_with_supplemental_tests"
    )
    if split_tests and (
        policy.get("test_change_handling")
        != "retain_supplemental_unscored"
        or policy.get("test_path_classification")
        != _CANDIDATE_TEST_PATH_CLASSIFICATION
    ):
        raise ExperimentModeError("candidate test separation policy is invalid")
    guarded_paths = [patch_path, reference_path]
    if split_tests:
        guarded_paths.extend([scored_path, supplemental_path])
    existing_authority = any(
        path.exists() or path.is_symlink() for path in guarded_paths
    )
    index_path = artifacts / ".candidate-patch.index"
    environment = dict(os.environ)
    environment["GIT_INDEX_FILE"] = str(index_path)
    base_commit = request.protocol["repository"]["commit"]
    try:
        subprocess.run(
            ["git", "-C", str(candidate_workspace), "read-tree", base_commit],
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
        )
        subprocess.run(
            ["git", "-C", str(candidate_workspace), "add", "-A", "--", "."],
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
        )
        changed = subprocess.run(
            [
                "git",
                "-C",
                str(candidate_workspace),
                "diff",
                "--cached",
                "--name-only",
                "-z",
                base_commit,
            ],
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
        )
        changed_paths = sorted(
            item.decode("utf-8")
            for item in changed.stdout.split(b"\0")
            if item
        )
        patch = _staged_candidate_patch(
            candidate_workspace,
            environment,
            base_commit,
            changed_paths,
        )
        test_paths = sorted(
            path for path in changed_paths if _is_candidate_test_path(path)
        )
        production_paths = sorted(set(changed_paths) - set(test_paths))
        scored_patch = (
            _staged_candidate_patch(
                candidate_workspace,
                environment,
                base_commit,
                production_paths,
            )
            if split_tests
            else None
        )
        supplemental_patch = (
            _staged_candidate_patch(
                candidate_workspace,
                environment,
                base_commit,
                test_paths,
            )
            if split_tests
            else None
        )
    except (subprocess.CalledProcessError, UnicodeDecodeError) as exc:
        raise ExperimentModeError(
            "candidate patch publication failed"
        ) from exc
    finally:
        index_path.unlink(missing_ok=True)
    if len(patch) > 64 * 1024 * 1024:
        raise ExperimentModeError(
            "candidate patch exceeds its retained artifact bound"
        )
    reference = {
            "schema_version": "experiment_candidate_patch.v1",
            "experiment_run_id": request.run_manifest[
                "experiment_run_id"
            ],
            "mode": request.run_manifest["mode"],
            "base_commit": base_commit,
            "relative_path": "artifacts/candidate.patch",
            "sha256": hashlib.sha256(patch).hexdigest(),
            "bytes": len(patch),
        }
    if split_tests:
        reference.update(
            {
                "schema_version": "experiment_candidate_patch.v2",
                "submission_policy": "production_with_supplemental_tests",
                "test_path_classification": _CANDIDATE_TEST_PATH_CLASSIFICATION,
                "scored_relative_path": "artifacts/scored-candidate.patch",
                "scored_sha256": hashlib.sha256(scored_patch).hexdigest(),
                "scored_bytes": len(scored_patch),
                "supplemental_relative_path": "artifacts/supplemental-tests.patch",
                "supplemental_sha256": hashlib.sha256(
                    supplemental_patch
                ).hexdigest(),
                "supplemental_bytes": len(supplemental_patch),
                "production_paths": production_paths,
                "supplemental_test_paths": test_paths,
            }
        )
    if existing_authority:
        if any(
            path.is_symlink() or not path.is_file()
            for path in guarded_paths
        ):
            raise ExperimentModeError(
                "candidate patch authority is incomplete"
            )
        expected_payloads = {patch_path: patch}
        if split_tests:
            expected_payloads.update(
                {
                    scored_path: scored_patch,
                    supplemental_path: supplemental_patch,
                }
            )
        try:
            existing_reference = json.loads(
                reference_path.read_text(encoding="utf-8")
            )
            payloads_match = all(
                path.read_bytes() == expected
                for path, expected in expected_payloads.items()
            )
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ExperimentModeError(
                "candidate patch authority is unreadable"
            ) from exc
        if not payloads_match or existing_reference != reference:
            raise ExperimentModeError(
                "candidate patch authority differs from candidate workspace"
            )
        return
    try:
        _write_immutable_patch(patch_path, patch)
        if split_tests:
            _write_immutable_patch(scored_path, scored_patch)
            _write_immutable_patch(supplemental_path, supplemental_patch)
    except OSError as exc:
        patch_path.unlink(missing_ok=True)
        scored_path.unlink(missing_ok=True)
        supplemental_path.unlink(missing_ok=True)
        raise ExperimentModeError(
            "candidate patch publication failed"
        ) from exc
    publish_immutable_json(
        reference_path,
        reference,
        label="candidate patch reference",
    )


def _staged_candidate_patch(
    candidate_workspace,
    environment,
    base_commit,
    paths,
):
    if not paths:
        return b""
    chunks = []
    for offset in range(0, len(paths), 256):
        completed = subprocess.run(
            [
                "git",
                "-C",
                str(candidate_workspace),
                "diff",
                "--cached",
                "--binary",
                "--full-index",
                "--no-ext-diff",
                base_commit,
                "--",
                *paths[offset : offset + 256],
            ],
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
        )
        chunks.append(bytes(completed.stdout))
    return b"".join(chunks)


def _write_immutable_patch(path, content):
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC
    flags |= getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(content)
        handle.flush()
        os.fsync(handle.fileno())
    path.chmod(0o400)


def _is_candidate_test_path(path):
    candidate = Path(path)
    lowered_parts = [part.lower() for part in candidate.parts]
    if any(part in _TEST_DIRECTORY_COMPONENTS for part in lowered_parts[:-1]):
        return True
    name = candidate.name.lower()
    return name.startswith("test_") or name.endswith(_TEST_FILENAME_SUFFIXES)


def _build_common_result_bundle(
    request,
    mode_result,
    invocation_set_reference,
    evaluation,
    candidate_state,
    runtime_release_identity,
    retained_roots,
    scan_scope_reference,
    resource_evidence_reference,
):
    usage_totals, usage_coverage, terminal_statuses = (
        _registered_invocation_usage(
            invocation_set_reference,
            request.authority_root,
        )
    )
    controller = load_experiment_controller(
        request.controller_reference
    )
    operator_projection = controller.operator_action_projection(
        protocol=request.protocol,
        run_manifest=request.run_manifest,
    )
    budget = controller.snapshot()["budget_state"]
    stage_token_result = controller.stage_budget_snapshot()
    metrics = measure_experiment_artifacts(
        request.run_dir,
        artifact_roots=retained_roots["artifacts"],
        raw_spool_roots=(),
    )
    changed_files = _candidate_changed_files(
        mode_result["candidate_workspace"],
        request.protocol["repository"]["commit"],
    )
    exhausted = bool(budget["exhausted"])
    budget_status = (
        "budget_stopped"
        if mode_result["terminal_status"] == "budget_stopped"
        else "exhausted"
        if exhausted
        else "within_budget"
    )
    regressions = []
    adapter_output = mode_result.get("adapter_output")
    failure_recovery = (
        adapter_output.get("failure_recovery")
        if isinstance(adapter_output, dict)
        else None
    )
    if isinstance(failure_recovery, dict):
        error_type = failure_recovery.get("error_type")
        error_sha256 = failure_recovery.get("error_sha256")
        if (
            isinstance(error_type, str)
            and error_type
            and isinstance(error_sha256, str)
            and len(error_sha256) == 64
            and all(
                character in "0123456789abcdef"
                for character in error_sha256
            )
        ):
            regressions.append(
                "infrastructure_failure:"
                f"{error_type}:{error_sha256}"
            )
    if evaluation["evaluation_status"] != "passed":
        regressions.append(
            evaluation.get("failure_reason") or "evaluation_failed"
        )
    result_evidence = {
        "evaluation_relative_path": evaluation[
            "evaluation_relative_path"
        ],
        "evaluation_sha256": evaluation["evaluation_sha256"],
        "taskpack_ids": evaluation["taskpack_ids"],
        "protocol_reference_sha256": evaluation[
            "experiment_protocol_reference_sha256"
        ],
        "invocation_set_reference_sha256": (
            invocation_set_reference["sha256"]
        ),
        "scan_scope_reference_sha256": (
            scan_scope_reference["sha256"]
        ),
        "scan_scope_sha256": evaluation[
            "scan_scope_sha256"
        ],
        "acceptance_command_sha256": evaluation[
            "acceptance_command_sha256"
        ],
        "acceptance_executable_sha256": evaluation[
            "acceptance_executable_sha256"
        ],
        "evaluator_sha256": evaluation["evaluator_sha256"],
        "provider_sandbox_reference_sha256": evaluation[
            "provider_sandbox_reference_sha256"
        ],
    }
    resource_limit_exhausted = False
    if resource_evidence_reference is not None:
        resource_reference = copy.deepcopy(resource_evidence_reference)
        resource_limit_exhausted = resource_reference.pop(
            "resource_limit_exhausted",
            False,
        )
        result_evidence.update(resource_reference)
    if resource_limit_exhausted:
        regressions.append("resource_limit_exhausted")
    terminal_status = _normalized_mode_terminal_status(
        mode_result["terminal_status"],
        resource_evidence_reference,
    )
    return build_experiment_result_bundle(
        protocol=request.protocol,
        run_manifest=request.run_manifest,
        runtime_release_identity=runtime_release_identity,
        started_at=evaluation["started_at"],
        finished_at=evaluation["finished_at"],
        terminal_status=terminal_status,
        acceptance_result={
            "status": evaluation["evaluation_status"],
            "evaluation_sha256": evaluation["evaluation_sha256"],
        },
        usage_totals=usage_totals,
        usage_coverage=usage_coverage,
        budget_result={
            "status": budget_status,
            "max_total_tokens": budget["max_total_tokens"],
            "max_wall_time_seconds": budget[
                "max_wall_time_seconds"
            ],
            "total_tokens": budget["total_tokens"],
            "elapsed_wall_time_seconds": budget[
                "elapsed_wall_time_seconds"
            ],
            "overshoot_tokens": budget["overshoot_tokens"],
            "usage_complete": budget["usage_complete"],
            "exhausted": exhausted,
            **(
                {"stage_token_result": stage_token_result}
                if stage_token_result is not None
                else {}
            ),
        },
        attempt_counts={
            "total": len(terminal_statuses),
            "accepted": sum(
                status == "completed"
                for status in terminal_statuses
            ),
        },
        verified_milestones=(
            ["common-evaluator"]
            if evaluation["evaluation_status"] == "passed"
            else []
        ),
        operator_action_counts=operator_projection[
            "operator_action_counts"
        ],
        retry_and_repair_counts={"retries": 0, "repairs": 0},
        changed_files=changed_files,
        regressions=sorted(set(regressions)),
        artifact_bytes_written=metrics["artifact_bytes_written"],
        raw_spool_bytes_written=metrics[
            "raw_spool_bytes_written"
        ],
        workspace_diff_sha256=canonical_json_sha256(
            candidate_state
        ),
        result_evidence=result_evidence,
        cleanup_status="pending",
    )


def _publish_resource_evidence_index(
    request,
    mode_result,
    invocation_set_reference,
    evaluation_path,
    evaluation,
):
    if request.resource_envelope_binding is None:
        return None
    from .resource_envelope import canonical_resource_envelope_sha256

    binding_sha256 = canonical_resource_envelope_sha256(
        request.resource_envelope_binding
    )
    run_dir = Path(request.run_dir).resolve(strict=True)
    manifest = load_model_invocation_set_reference(
        invocation_set_reference,
        request.authority_root,
    )
    records = []
    resource_limit_exhausted = False

    def register(path, *, scope, evidence_id):
        nonlocal resource_limit_exhausted
        try:
            path = Path(path).resolve(strict=True)
        except OSError as exc:
            raise ExperimentModeError(
                f"resource evidence is unavailable: {evidence_id}"
            ) from exc
        try:
            relative_path = str(path.relative_to(run_dir))
        except ValueError as exc:
            raise ExperimentModeError(
                "resource evidence escaped the experiment run"
            ) from exc
        value = json.loads(path.read_text(encoding="utf-8"))
        if (
            not isinstance(value, dict)
            or value.get("binding_sha256") != binding_sha256
            or value.get("scope") != scope
        ):
            raise ExperimentModeError(
                f"resource evidence is invalid: {evidence_id}"
            )
        outcome = value.get("outcome")
        if (
            isinstance(outcome, dict)
            and outcome.get("classification")
            == "resource_limit_exhausted"
            and outcome.get("resource_exhausted") is True
        ):
            resource_limit_exhausted = True
        records.append(
            {
                "evidence_id": evidence_id,
                "scope": scope,
                "relative_path": relative_path,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
        )

    for invocation_set in manifest["invocation_sets"]:
        root = Path(invocation_set["lifecycle_authority_root"])
        for invocation_id in invocation_set["invocation_ids"]:
            register(
                root / "model_invocations" / invocation_id / "resource.json",
                scope="workload",
                evidence_id=invocation_id,
            )
    if evaluation.get("evaluator_started") is True:
        register(
            Path(str(evaluation_path) + ".resources.json"),
            scope="evaluator",
            evidence_id="visible-acceptance-evaluator",
        )
    if evaluation.get("failure_reason") == "resource_limit_exhausted":
        resource_limit_exhausted = True
    if request.run_manifest["mode"] != "single_codex":
        adapter_output = mode_result.get("adapter_output")
        control = (
            adapter_output.get("control_plane_resource_evidence")
            if isinstance(adapter_output, dict)
            else None
        )
        if not isinstance(control, dict):
            raise ExperimentModeError(
                "AgentTeam mode is missing control-plane resource evidence"
            )
        control_path = run_dir / "artifacts" / "control-plane-resource.json"
        publish_immutable_json(
            control_path,
            control,
            label="control-plane resource evidence",
        )
        register(
            control_path,
            scope="control_plane",
            evidence_id="agentteam-control-plane",
        )
    index = {
        "schema_version": "phase3_resource_evidence_index.v1",
        "binding_sha256": binding_sha256,
        "experiment_run_id": request.run_manifest["experiment_run_id"],
        "mode": request.run_manifest["mode"],
        "records": sorted(records, key=lambda item: item["evidence_id"]),
    }
    index_path = run_dir / "artifacts" / "phase3-resource-evidence.json"
    published = publish_immutable_json(
        index_path,
        index,
        label="Phase 3 resource evidence index",
    )
    return {
        "resource_evidence_relative_path": str(index_path.relative_to(run_dir)),
        "resource_evidence_sha256": published["sha256"],
        "resource_limit_exhausted": resource_limit_exhausted,
    }


def _registered_invocation_usage(
    reference,
    authority_root,
    *,
    invocation_manifest=None,
):
    manifest = (
        invocation_manifest
        if invocation_manifest is not None
        else load_model_invocation_set_reference(
            reference,
            authority_root,
        )
    )
    totals = {
        "input_tokens": 0,
        "cached_input_tokens": 0,
        "output_tokens": 0,
        "reasoning_tokens": 0,
        "total_tokens": 0,
    }
    statuses = []
    covered = 0
    total = 0
    for item in manifest["invocation_sets"]:
        root = Path(item["lifecycle_authority_root"])
        for invocation_id in item["invocation_ids"]:
            terminal_path = (
                root
                / "model_invocations"
                / invocation_id
                / "terminal.json"
            )
            if terminal_path.is_symlink() or not terminal_path.is_file():
                raise ExperimentModeError(
                    "registered invocation terminal is unavailable"
                )
            terminal = json.loads(
                terminal_path.read_text(encoding="utf-8")
            )
            total += 1
            statuses.append(terminal["terminal_status"])
            if terminal.get("usage_status") == "reported":
                covered += 1
            for field in totals:
                value = terminal.get(field)
                if isinstance(value, int) and not isinstance(value, bool):
                    totals[field] += value
    coverage_status = (
        "complete"
        if covered == total
        else "partial"
        if covered
        else "unavailable"
    )
    return (
        totals,
        {
            "status": coverage_status,
            "covered_invocations": covered,
            "total_invocations": total,
        },
        statuses,
    )


def _reconcile_mode_invocations(request):
    from .two_phase_scheduler import reconcile_orphaned_invocation

    registry = (
        Path(request.authority_root) / "experiment_lifecycles"
    )
    if not registry.exists():
        return "no_provider_started"
    if registry.is_symlink() or not registry.is_dir():
        raise ExperimentModeError(
            "experiment lifecycle registry is unsafe"
        )
    durable_start_count = 0
    for lifecycle_root in sorted(registry.iterdir()):
        if lifecycle_root.is_symlink() or not lifecycle_root.is_dir():
            raise ExperimentModeError(
                "experiment lifecycle registry contains an unsafe entry"
            )
        invocation_root = lifecycle_root / "model_invocations"
        if not invocation_root.exists():
            continue
        for started_path in sorted(
            invocation_root.glob("*/started.json")
        ):
            if started_path.is_symlink() or not started_path.is_file():
                raise ExperimentModeError(
                    "experiment invocation start is unsafe"
                )
            durable_start_count += 1
            terminal_path = started_path.with_name("terminal.json")
            if terminal_path.is_file():
                continue
            start = json.loads(
                started_path.read_text(encoding="utf-8")
            )
            reconciliation = reconcile_orphaned_invocation(
                lifecycle_root,
                {
                    "attempt_id": start.get("attempt_id"),
                    "lease_id": start.get(
                        "lifecycle_owner_token"
                    ),
                    "agent_id": start.get("agent_id"),
                },
            )
            if reconciliation.get("reconciliation_status") not in {
                "terminal_available",
                "recovered",
            }:
                return (
                    "pending_fence:"
                    + str(
                        reconciliation.get(
                            "reconciliation_status"
                        )
                    )
                )
    if durable_start_count == 0:
        return "no_provider_started"
    controller = load_experiment_controller(
        request.controller_reference
    )
    try:
        controller.reconcile_provider_lane()
    except Exception as exc:
        return f"pending_fence:controller:{type(exc).__name__}"
    return "terminal_ready"


def _candidate_changed_files(candidate_workspace, baseline_commit):
    command = [
        "git",
        "-C",
        str(Path(candidate_workspace).resolve(strict=True)),
        "-c",
        "core.hooksPath=/dev/null",
        "diff",
        "--name-only",
        "-z",
        baseline_commit,
    ]
    environment = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "LANG": "C",
        "LC_ALL": "C",
        "HOME": "/nonexistent",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_TERMINAL_PROMPT": "0",
    }
    completed = subprocess.run(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
        timeout=30,
        env=environment,
    )
    if completed.returncode != 0:
        raise ExperimentModeError(
            "candidate changed-file inventory is unavailable"
        )
    untracked = subprocess.run(
        [
            "git",
            "-C",
            str(Path(candidate_workspace).resolve(strict=True)),
            "-c",
            "core.hooksPath=/dev/null",
            "ls-files",
            "--others",
            "--exclude-standard",
            "-z",
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
        timeout=30,
        env=environment,
    )
    if untracked.returncode != 0:
        raise ExperimentModeError(
            "candidate untracked-file inventory is unavailable"
        )
    return sorted(
        {
            value.decode("utf-8", errors="surrogateescape")
            for value in (
                completed.stdout + untracked.stdout
            ).split(b"\0")
            if value
        }
    )


def _publish_mode_order_authority(controller_root, protocol):
    entries = []
    base_order = _seeded_base_mode_order(protocol)
    if protocol["mode_order"] != base_order:
        raise ExperimentModeError(
            "protocol mode order does not match its deterministic seed"
        )
    for repetition_index in range(
        protocol["repetition_policy"]["count"]
    ):
        shift = repetition_index % len(base_order)
        order = base_order[shift:] + base_order[:shift]
        entries.extend(
            {
                "sequence_index": len(entries),
                "repetition_index": repetition_index,
                "slot_index": slot_index,
                "mode": mode,
            }
            for slot_index, mode in enumerate(order)
        )
    return publish_immutable_json(
        Path(controller_root) / "experiment-mode-order.json",
        {
            "schema_version": "experiment_mode_order.v1",
            "protocol_sha256": canonical_json_sha256(protocol),
            "seed": protocol["seed"],
            "order_strategy": protocol["repetition_policy"][
                "order_strategy"
            ],
            "base_mode_order": base_order,
            "entries": entries,
        },
        label="experiment mode order",
    )


def _seeded_base_mode_order(protocol):
    return sorted(
        protocol["modes"],
        key=lambda mode: canonical_json_sha256(
            {"seed": protocol["seed"], "mode": mode}
        ),
    )


def _begin_mode_execution(controller_root, protocol, run_manifest):
    root = Path(controller_root).resolve(strict=True)
    authority = _load_mode_order_authority(root, protocol)
    entry = _mode_order_entry(authority, run_manifest)
    with _mode_order_lock(root):
        attempts = _mode_attempt_records(root, entry)
        if attempts:
            latest = attempts[-1]
            started_path = latest["started_path"]
            terminal_path = latest["terminal_path"]
            if not terminal_path.is_file():
                return {
                    **entry,
                    "attempt_index": latest["attempt_index"],
                    "execution_status": "interrupted",
                }
            terminal = json.loads(
                terminal_path.read_text(encoding="utf-8")
            )
            if terminal.get("experiment_run_id") != run_manifest[
                "experiment_run_id"
            ]:
                raise ExperimentModeError(
                    "mode sequence terminal belongs to another run"
                )
            if terminal.get("outcome") == "sealed":
                return {
                    **entry,
                    "attempt_index": latest["attempt_index"],
                    "execution_status": "already_completed",
                }
            if terminal.get("outcome") == "failed":
                return {
                    **entry,
                    "attempt_index": latest["attempt_index"],
                    "execution_status": "previously_failed",
                }
            if terminal.get("outcome") != (
                "retryable_infrastructure_failure"
            ):
                raise ExperimentModeError(
                    "mode sequence terminal outcome is invalid"
                )
            attempt_index = latest["attempt_index"] + 1
        else:
            attempt_index = 1
        for prior in authority["entries"][: entry["sequence_index"]]:
            if _completed_mode_entry_outcome(root, prior) not in {
                "sealed",
                "failed",
            }:
                raise ExperimentModeError(
                    "mode execution violates counterbalanced order"
                )
        started_path, _terminal_path = _mode_execution_paths(
            root,
            entry,
            attempt_index,
        )
        publish_immutable_json(
            started_path,
            {
                "schema_version": "experiment_mode_execution_start.v1",
                **entry,
                "experiment_run_id": run_manifest[
                    "experiment_run_id"
                ],
                "run_manifest_sha256": canonical_json_sha256(
                    run_manifest
                ),
                "attempt_index": attempt_index,
            },
            label="mode execution start",
        )
    return {
        **entry,
        "attempt_index": attempt_index,
        "execution_status": "started",
    }


def _complete_mode_execution(
    controller_root,
    protocol,
    run_manifest,
    *,
    sealed_result,
):
    root = Path(controller_root).resolve(strict=True)
    authority = _load_mode_order_authority(root, protocol)
    entry = _mode_order_entry(authority, run_manifest)
    with _mode_order_lock(root):
        attempt = _active_mode_attempt(root, entry)
        started_path = attempt["started_path"]
        terminal_path = attempt["terminal_path"]
        if not started_path.is_file():
            raise ExperimentModeError(
                "mode execution start authority is unavailable"
            )
        publish_immutable_json(
            terminal_path,
            {
                "schema_version": (
                    "experiment_mode_execution_terminal.v1"
                ),
                **entry,
                "experiment_run_id": run_manifest[
                    "experiment_run_id"
                ],
                "run_manifest_sha256": canonical_json_sha256(
                    run_manifest
                ),
                "attempt_index": attempt["attempt_index"],
                "outcome": "sealed",
                "bundle_sha256": sealed_result["bundle_sha256"],
                "terminal_status": sealed_result[
                    "terminal_status"
                ],
                "acceptance_status": sealed_result[
                    "acceptance_status"
                ],
            },
            label="mode execution terminal",
        )


def _fail_mode_execution(
    controller_root,
    protocol,
    run_manifest,
    *,
    run_dir,
    error,
):
    try:
        sealed = load_experiment_result_bundle(run_dir)
    except Exception:
        sealed = None
    if sealed is not None:
        _complete_mode_execution(
            controller_root,
            protocol,
            run_manifest,
            sealed_result={
                "bundle_sha256": sealed["bundle_sha256"],
                "terminal_status": sealed["bundle"][
                    "terminal_status"
                ],
                "acceptance_status": sealed["bundle"][
                    "acceptance_result"
                ]["status"],
            },
        )
        return
    root = Path(controller_root).resolve(strict=True)
    authority = _load_mode_order_authority(root, protocol)
    entry = _mode_order_entry(authority, run_manifest)
    with _mode_order_lock(root):
        attempt = _active_mode_attempt(root, entry)
        started_path = attempt["started_path"]
        terminal_path = attempt["terminal_path"]
        if not started_path.is_file():
            return
        publish_immutable_json(
            terminal_path,
            {
                "schema_version": (
                    "experiment_mode_execution_terminal.v1"
                ),
                **entry,
                "experiment_run_id": run_manifest[
                    "experiment_run_id"
                ],
                "run_manifest_sha256": canonical_json_sha256(
                    run_manifest
                ),
                "attempt_index": attempt["attempt_index"],
                "outcome": "retryable_infrastructure_failure",
                "error_type": type(error).__name__,
                "error_sha256": hashlib.sha256(
                    str(error).encode("utf-8")
                ).hexdigest(),
            },
            label="failed mode execution terminal",
        )


def _replayed_mode_result(run_dir, run_manifest):
    sealed = load_experiment_result_bundle(run_dir)
    bundle = sealed["bundle"]
    expected = {
        "experiment_run_id": run_manifest["experiment_run_id"],
        "protocol_sha256": run_manifest["protocol_sha256"],
        "run_manifest_sha256": canonical_json_sha256(run_manifest),
        "mode": run_manifest["mode"],
    }
    if any(bundle.get(field) != value for field, value in expected.items()):
        raise ExperimentModeError(
            "sealed replay result differs from immutable run authority"
        )
    cleanup = _ensure_sealed_result_cleanup(run_dir, sealed)
    return {
        "schema_version": MODE_RESULT_SCHEMA_VERSION,
        "experiment_run_id": run_manifest["experiment_run_id"],
        "protocol_sha256": run_manifest["protocol_sha256"],
        "run_manifest_sha256": canonical_json_sha256(run_manifest),
        "mode": run_manifest["mode"],
        "terminal_status": bundle["terminal_status"],
        "replayed": True,
        "sealed_result": {
            "result_dir": sealed["result_dir"],
            "bundle_sha256": sealed["bundle_sha256"],
            "terminal_status": bundle["terminal_status"],
            "acceptance_status": bundle["acceptance_result"]["status"],
            "cleanup_status": cleanup["receipt"]["cleanup_status"],
        },
        "cleanup_receipt": copy.deepcopy(cleanup),
    }


def _ensure_sealed_result_cleanup(run_dir, sealed):
    run_dir = Path(run_dir).resolve(strict=True)
    receipt_path = run_dir / CLEANUP_RECEIPT_FILE_NAME
    if receipt_path.exists() or receipt_path.is_symlink():
        return load_clean_snapshot_cleanup_receipt(
            run_dir,
            sealed_result=sealed,
        )
    cleanup_record = cleanup_clean_snapshot(
        run_dir,
        sealed_result_path=sealed["result_dir"],
    )
    return publish_clean_snapshot_cleanup_receipt(
        run_dir,
        sealed_result=sealed,
        cleanup_record=cleanup_record,
    )


def _load_mode_order_authority(controller_root, protocol):
    path = Path(controller_root) / "experiment-mode-order.json"
    if path.is_symlink() or not path.is_file():
        raise ExperimentModeError(
            "experiment mode order authority is unavailable"
        )
    value = json.loads(path.read_text(encoding="utf-8"))
    expected = _publish_mode_order_authority(
        controller_root,
        protocol,
    )
    if expected["sha256"] != canonical_json_sha256(value):
        raise ExperimentModeError(
            "experiment mode order authority changed"
        )
    return value


def _mode_order_entry(authority, run_manifest):
    matches = [
        entry
        for entry in authority["entries"]
        if entry["repetition_index"]
        == run_manifest["repetition_index"]
        and entry["mode"] == run_manifest["mode"]
    ]
    if len(matches) != 1:
        raise ExperimentModeError(
            "run is absent from the counterbalanced mode order"
        )
    return matches[0]


def _mode_execution_paths(controller_root, entry, attempt_index):
    prefix = (
        f"{entry['sequence_index']:04d}-"
        f"r{entry['repetition_index']:04d}-"
        f"{entry['mode']}-a{attempt_index:04d}"
    )
    directory = Path(controller_root) / "mode-executions"
    directory.mkdir(mode=0o700, exist_ok=True)
    return (
        directory / f"{prefix}.started.json",
        directory / f"{prefix}.terminal.json",
    )


def _mode_attempt_records(controller_root, entry):
    directory = Path(controller_root) / "mode-executions"
    if not directory.exists():
        return []
    prefix = (
        f"{entry['sequence_index']:04d}-"
        f"r{entry['repetition_index']:04d}-"
        f"{entry['mode']}-a"
    )
    records = []
    for started_path in sorted(
        directory.glob(f"{prefix}*.started.json")
    ):
        suffix = started_path.name[
            len(prefix): -len(".started.json")
        ]
        if len(suffix) != 4 or not suffix.isdigit():
            raise ExperimentModeError(
                "mode execution attempt name is invalid"
            )
        attempt_index = int(suffix)
        expected_started, terminal_path = _mode_execution_paths(
            controller_root,
            entry,
            attempt_index,
        )
        if expected_started != started_path:
            raise ExperimentModeError(
                "mode execution attempt path changed"
            )
        records.append(
            {
                "attempt_index": attempt_index,
                "started_path": started_path,
                "terminal_path": terminal_path,
            }
        )
    if [item["attempt_index"] for item in records] != list(
        range(1, len(records) + 1)
    ):
        raise ExperimentModeError(
            "mode execution attempt sequence is not contiguous"
        )
    return records


def _active_mode_attempt(controller_root, entry):
    attempts = _mode_attempt_records(controller_root, entry)
    if not attempts or attempts[-1]["terminal_path"].exists():
        raise ExperimentModeError(
            "mode execution has no active attempt"
        )
    return attempts[-1]


def _completed_mode_entry_outcome(controller_root, entry):
    attempts = _mode_attempt_records(controller_root, entry)
    if not attempts:
        return None
    terminal_path = attempts[-1]["terminal_path"]
    if not terminal_path.is_file():
        return None
    terminal = json.loads(
        terminal_path.read_text(encoding="utf-8")
    )
    return terminal.get("outcome")


@contextmanager
def _mode_order_lock(controller_root):
    path = Path(controller_root) / ".mode-order.lock"
    descriptor = os.open(
        path,
        os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0),
        0o600,
    )
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        yield
    finally:
        fcntl.flock(descriptor, fcntl.LOCK_UN)
        os.close(descriptor)


def _validate_sealed_mode_result(
    request,
    mode_result,
    invocation_set_reference,
    evaluation,
    sealed,
    resource_evidence_reference=None,
):
    bundle = sealed.get("bundle") if isinstance(sealed, dict) else None
    if not isinstance(bundle, dict):
        raise ExperimentModeError(
            "common result publisher produced no sealed bundle"
        )
    expected = {
        "experiment_run_id": request.run_manifest[
            "experiment_run_id"
        ],
        "protocol_sha256": request.run_manifest["protocol_sha256"],
        "run_manifest_sha256": canonical_json_sha256(
            request.run_manifest
        ),
        "mode": request.run_manifest["mode"],
        "terminal_status": _normalized_mode_terminal_status(
            mode_result["terminal_status"],
            resource_evidence_reference,
        ),
    }
    for field, value in expected.items():
        if bundle.get(field) != value:
            raise ExperimentModeError(
                f"sealed result {field} differs from mode authority"
            )
    acceptance = bundle.get("acceptance_result", {})
    if (
        acceptance.get("status")
        != evaluation["evaluation_status"]
        or acceptance.get("evaluation_sha256")
        != evaluation["evaluation_sha256"]
    ):
        raise ExperimentModeError(
            "sealed acceptance result differs from common evaluator"
        )
    evidence = bundle.get("result_evidence", {})
    if (
        evidence.get("evaluation_relative_path")
        != evaluation["evaluation_relative_path"]
        or evidence.get("evaluation_sha256")
        != evaluation["evaluation_sha256"]
        or evidence.get("evaluator_sha256")
        != evaluation["evaluator_sha256"]
        or evidence.get("invocation_set_reference_sha256")
        != invocation_set_reference["sha256"]
    ):
        raise ExperimentModeError(
            "sealed result evidence differs from common authorities"
        )


def _normalized_mode_terminal_status(
    terminal_status,
    resource_evidence_reference,
):
    if (
        isinstance(resource_evidence_reference, dict)
        and resource_evidence_reference.get("resource_limit_exhausted") is True
    ):
        return "infrastructure_failed"
    return terminal_status
