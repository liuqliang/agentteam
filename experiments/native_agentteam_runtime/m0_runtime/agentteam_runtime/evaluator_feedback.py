"""Bounded policy for turning evaluator outcomes into controller actions."""

from __future__ import annotations

import copy


EVALUATOR_FEEDBACK_SCHEMA_VERSION = "evaluator_feedback_policy.v1"


class EvaluatorFeedbackError(ValueError):
    """Raised when evaluator feedback is incomplete or unsafe to expose."""


def classify_official_evaluator_feedback(score, *, failure_class=None):
    """Classify retained evaluator evidence without exposing hidden details."""
    if score is None:
        if failure_class in {
            "evaluator_failure",
            "provider_infrastructure_error",
            "resource_limit_exhausted",
        }:
            return _policy(
                "infrastructure_failure",
                next_action="model_free_repeat",
                model_repair_allowed=False,
                model_free_repeat_allowed=True,
                repair_budget=0,
            )
        if failure_class in {
            "candidate_patch_invalid",
            "evaluator_patch_conflict",
        }:
            return _policy(
                "deterministic_patch_rejection",
                next_action="evidence_bound_repair",
                model_repair_allowed=True,
                model_free_repeat_allowed=False,
                repair_budget=1,
            )
        return _policy(
            "unscored_candidate",
            next_action="reject_candidate",
            model_repair_allowed=False,
            model_free_repeat_allowed=False,
            repair_budget=0,
        )
    if not isinstance(score, dict):
        raise EvaluatorFeedbackError("official score must be an object")
    required = {
        "status",
        "resolved",
        "patch_applied",
        "f2p_success",
        "f2p_total",
        "p2p_success",
        "p2p_total",
        "swe_style_partial_score",
    }
    if not required.issubset(score):
        raise EvaluatorFeedbackError("official score aggregate fields are missing")
    aggregates = {
        key: copy.deepcopy(score[key])
        for key in sorted(required)
    }
    if score["resolved"] is True:
        return _policy(
            "accepted_candidate",
            next_action="accept_candidate",
            model_repair_allowed=False,
            model_free_repeat_allowed=False,
            repair_budget=0,
            visible_aggregates=aggregates,
        )
    return _policy(
        "hidden_aggregate_failure",
        next_action="reject_candidate",
        model_repair_allowed=False,
        model_free_repeat_allowed=False,
        repair_budget=0,
        visible_aggregates=aggregates,
    )


def classify_public_verification_failure(
    evidence_references,
    *,
    repair_attempt_count=0,
):
    """Allow one repair only when public deterministic evidence is retained."""
    if not isinstance(evidence_references, list) or not all(
        isinstance(item, str) and item for item in evidence_references
    ):
        raise EvaluatorFeedbackError(
            "public verification evidence references must be a string array"
        )
    repair_allowed = bool(evidence_references) and repair_attempt_count == 0
    return _policy(
        "public_deterministic_failure",
        next_action=(
            "evidence_bound_repair" if repair_allowed else "reject_candidate"
        ),
        model_repair_allowed=repair_allowed,
        model_free_repeat_allowed=False,
        repair_budget=1 if repair_allowed else 0,
        evidence_references=evidence_references,
    )


def classify_repeat_instability(first_score, second_score):
    """Detect aggregate instability without asking a model to interpret gold tests."""
    first = classify_official_evaluator_feedback(first_score)
    second = classify_official_evaluator_feedback(second_score)
    first_aggregates = first.get("visible_aggregates", {})
    second_aggregates = second.get("visible_aggregates", {})
    unstable = any(
        first_aggregates.get(field) != second_aggregates.get(field)
        for field in ("p2p_success", "p2p_total", "f2p_success", "f2p_total")
    )
    return {
        "schema_version": EVALUATOR_FEEDBACK_SCHEMA_VERSION,
        "classification": (
            "aggregate_repeat_instability" if unstable else "repeat_stable"
        ),
        "model_repair_allowed": False,
        "next_action": (
            "quarantine_evaluation" if unstable else "retain_first_decision"
        ),
    }


def validate_evaluator_feedback_policy(policy):
    if not isinstance(policy, dict):
        raise EvaluatorFeedbackError("evaluator feedback policy must be an object")
    required = {
        "schema_version",
        "classification",
        "next_action",
        "model_repair_allowed",
        "model_free_repeat_allowed",
        "repair_budget",
        "visible_aggregates",
        "evidence_references",
    }
    if set(policy) != required:
        raise EvaluatorFeedbackError("evaluator feedback policy fields are invalid")
    if policy["schema_version"] != EVALUATOR_FEEDBACK_SCHEMA_VERSION:
        raise EvaluatorFeedbackError("evaluator feedback policy version is invalid")
    if not isinstance(policy["model_repair_allowed"], bool) or not isinstance(
        policy["model_free_repeat_allowed"], bool
    ):
        raise EvaluatorFeedbackError("evaluator feedback booleans are invalid")
    if (
        not isinstance(policy["repair_budget"], int)
        or isinstance(policy["repair_budget"], bool)
        or policy["repair_budget"] not in {0, 1}
    ):
        raise EvaluatorFeedbackError("evaluator repair budget is invalid")
    if policy["classification"] == "hidden_aggregate_failure" and (
        policy["model_repair_allowed"] or policy["repair_budget"] != 0
    ):
        raise EvaluatorFeedbackError(
            "hidden aggregate failure cannot authorize model repair"
        )
    return copy.deepcopy(policy)


def _policy(
    classification,
    *,
    next_action,
    model_repair_allowed,
    model_free_repeat_allowed,
    repair_budget,
    visible_aggregates=None,
    evidence_references=None,
):
    return {
        "schema_version": EVALUATOR_FEEDBACK_SCHEMA_VERSION,
        "classification": classification,
        "next_action": next_action,
        "model_repair_allowed": model_repair_allowed,
        "model_free_repeat_allowed": model_free_repeat_allowed,
        "repair_budget": repair_budget,
        "visible_aggregates": copy.deepcopy(visible_aggregates or {}),
        "evidence_references": list(evidence_references or []),
    }
