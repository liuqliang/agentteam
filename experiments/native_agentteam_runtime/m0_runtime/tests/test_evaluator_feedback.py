import unittest

from agentteam_runtime.evaluator_feedback import (
    classify_official_evaluator_feedback,
    classify_public_verification_failure,
    classify_repeat_instability,
    validate_evaluator_feedback_policy,
)


def _score(*, resolved=False, p2p_success=8):
    return {
        "status": "completed",
        "resolved": resolved,
        "patch_applied": True,
        "f2p_success": 1 if resolved else 0,
        "f2p_total": 1,
        "p2p_success": p2p_success,
        "p2p_total": 10,
        "swe_style_partial_score": 1.0 if resolved else 0.4,
    }


class EvaluatorFeedbackTests(unittest.TestCase):
    def test_hidden_aggregate_failure_cannot_authorize_model_repair(self):
        policy = classify_official_evaluator_feedback(_score())

        self.assertEqual(policy["classification"], "hidden_aggregate_failure")
        self.assertEqual(policy["next_action"], "reject_candidate")
        self.assertFalse(policy["model_repair_allowed"])
        self.assertEqual(policy["repair_budget"], 0)
        self.assertNotIn("test_patch", policy["visible_aggregates"])
        validate_evaluator_feedback_policy(policy)

    def test_public_deterministic_failure_allows_one_evidence_bound_repair(self):
        first = classify_public_verification_failure(
            ["results/public-verification.json"],
            repair_attempt_count=0,
        )
        exhausted = classify_public_verification_failure(
            ["results/public-verification.json"],
            repair_attempt_count=1,
        )

        self.assertTrue(first["model_repair_allowed"])
        self.assertEqual(first["repair_budget"], 1)
        self.assertFalse(exhausted["model_repair_allowed"])
        self.assertEqual(exhausted["next_action"], "reject_candidate")

    def test_repeat_instability_quarantines_evaluation_without_model_repair(self):
        decision = classify_repeat_instability(
            _score(p2p_success=8),
            _score(p2p_success=7),
        )

        self.assertEqual(
            decision["classification"],
            "aggregate_repeat_instability",
        )
        self.assertEqual(decision["next_action"], "quarantine_evaluation")
        self.assertFalse(decision["model_repair_allowed"])


if __name__ == "__main__":
    unittest.main()
