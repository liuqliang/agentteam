"""Acceptance evidence must belong to the current v2 contract and Git candidate."""

import json
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from agentteam_runtime.m0_runtime import FakeRuntimeAdapter
from agentteam_runtime.task_graph import TASK_GRAPH_V2, apply_requirement_delivery
from agentteam_runtime.two_phase_scheduler import TwoPhaseFileScheduler
from m0_runtime_test_support import (
    FixedClock,
    _append_runtime_result,
    _git_rev_parse,
    _git_status_short,
    _init_git_repo,
    _write_agent_pool_with_agent_roles,
)
from test_task_graph_delivery import CONTRACT, delivery, plan, task


class TaskGraphAcceptanceV2Tests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.repo = self.root / "repo"
        _init_git_repo(self.repo)
        self.source_head = _git_rev_parse(self.repo, "HEAD")
        self.backlog = self.root / "backlog.json"
        self.run_dir = self.root / "run"
        self.pool = self.root / "agent_pool.json"
        (self.root / "taskpack.yaml").write_text(json.dumps({
            "original_goal": "Verify the synthetic candidate and its accepted baseline.",
            "semantic_authority": {"requirements": deepcopy(CONTRACT["requirements"][:1])},
        }), encoding="utf-8")
        _write_agent_pool_with_agent_roles(self.pool, [
            ("worker-a", "implementation_worker"),
            ("worker-b", "implementation_worker"),
            ("reader", "repo_map_agent"),
        ])
        self.addCleanup(self._assert_source_unchanged)

    def _assert_source_unchanged(self):
        self.assertEqual(_git_rev_parse(self.repo, "HEAD"), self.source_head)
        self.assertEqual(_git_status_short(self.repo), "")

    def _write_plan(self, items, *, version=TASK_GRAPH_V2, owners=None):
        if owners is None:
            owners = [item["task_id"] for item in items]
        value = plan(items, [delivery("R1", *owners)] if owners else [])
        if version == "task_graph.v1":
            value.pop("task_graph_schema_version")
            value.pop("requirement_delivery")
        self.backlog.write_text(json.dumps(value), encoding="utf-8")

    def _scheduler(self, **overrides):
        options = {
            "clock": FixedClock(),
            "project_root": self.repo,
            "runtime_adapter": FakeRuntimeAdapter(),
            "max_attempts": 1,
            "integrate_accepted_patch": True,
            "integration_verification_command": [
                sys.executable, "-c",
                "from pathlib import Path; assert Path('README.md').read_text() == '# fixture repo\\n'",
            ],
        }
        options.update(overrides)
        return TwoPhaseFileScheduler(self.pool, self.backlog, self.run_dir, **options)

    @staticmethod
    def _writable(identifier, **kwargs):
        value = task(identifier, **kwargs)
        value["write_scope"] = ["generated/"]
        return value

    def _inflight(self, scheduler, identifier):
        return next(item for item in scheduler.state["inflight_attempts"]
                    if item["task_id"] == identifier)

    def _finish(self, scheduler, identifier, changes=None):
        attempt = self._inflight(scheduler, identifier)
        for relative, contents in (changes or {}).items():
            target = Path(attempt["worktree_path"]) / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(contents, encoding="utf-8")
        # Only local mailbox results are supplied; no worker/provider is launched.
        _append_runtime_result(
            attempt["outbox_path"], attempt["message_id"], identifier,
            attempt["attempt_id"], attempt["lease_id"], "completed", list(changes or {}),
        )
        results = scheduler.collect_ready_results()["results"]
        return next(result for result in results if result["task_id"] == identifier)

    def _verification_command(self, log_name, *, expected=None, exit_code=0):
        # Log outside every worktree so verification cannot create an accidental patch.
        script = "\n".join([
            "import json, subprocess, sys",
            "from pathlib import Path",
            "value = Path('generated/value.txt')",
            "record = {",
            "    'head': subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip(),",
            "    'cwd': str(Path.cwd()),",
            "    'value': value.read_text() if value.exists() else None,",
            "}",
            f"with Path({str(self.root / log_name)!r}).open('a', encoding='utf-8') as stream:",
            "    stream.write(json.dumps(record) + '\\n')",
            "assert Path('README.md').read_text() == '# fixture repo\\n'",
            *([f"assert record['value'] == {expected!r}"] if expected is not None else []),
            f"sys.exit({exit_code})",
        ])
        return [sys.executable, "-c", script]

    def _verification_calls(self, log_name):
        path = self.root / log_name
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    @staticmethod
    def _result_state(result):
        return {key: result.get(key) for key in (
            "task_status", "completion_policy", "integration_status",
            "integration_base_sha", "integration_baseline_commit_sha",
            "verified_integration_head_sha", "integration_verification_status",
            "integration_verification_exit_code", "failure_category",
        )}

    def _assert_resume_rejects_version_change(self, retained_version, initial_version,
                                             *, retain_contract=True):
        items = [self._writable("BUILD")]
        self._write_plan(items, version=retained_version)
        scheduler = self._scheduler()
        if not retain_contract:
            scheduler.state.pop("task_graph_contract")
        scheduler._write_state()
        original_state = scheduler.state_path.read_bytes()
        self._write_plan(items, version=initial_version)
        with self.assertRaisesRegex(ValueError, "(?i)(graph|version|contract|authority|schema)"):
            self._scheduler()
        self.assertEqual(scheduler.state_path.read_bytes(), original_state)

    def test_resume_rejects_retained_v1_against_initial_v2(self):
        self._assert_resume_rejects_version_change("task_graph.v1", TASK_GRAPH_V2)

    def test_resume_rejects_retained_v2_against_initial_v1(self):
        self._assert_resume_rejects_version_change(TASK_GRAPH_V2, "task_graph.v1")

    def test_resume_does_not_infer_v2_for_legacy_state_without_retained_contract(self):
        self._assert_resume_rejects_version_change(
            "task_graph.v1", TASK_GRAPH_V2, retain_contract=False,
        )

    def test_resume_keeps_matching_v1_and_v2_plans_unchanged(self):
        for version in ("task_graph.v1", TASK_GRAPH_V2):
            with self.subTest(version=version):
                self.run_dir = self.root / version
                self._write_plan([self._writable("BUILD")], version=version)
                scheduler = self._scheduler()
                scheduler._write_state()
                restored = self._scheduler()
                self.assertEqual(restored.state["backlog"], scheduler.state["backlog"])
                self.assertEqual(restored.state["task_graph_contract"], scheduler.state["task_graph_contract"])

    def test_read_only_successor_receives_accepted_baseline_workspace(self):
        for independent, integrate_successor in ((False, False), (False, True), (True, False), (True, True)):
            with self.subTest(independent=independent, integrate_successor=integrate_successor):
                self.run_dir = self.root / f"read-only-{independent}-{integrate_successor}"
                self._write_plan([
                    self._writable("WRITE"),
                    task("READ", deps=["WRITE"], role="repo_map_agent"),
                ])
                scheduler = self._scheduler(independent_attempt_workspaces=independent)
                scheduler.dispatch_ready()
                written = self._finish(scheduler, "WRITE", {"generated/value.txt": "B"})
                self.assertEqual(written["task_status"], "done", self._result_state(written))
                accepted_head = written["integration_baseline_commit_sha"]
                self.assertNotEqual(accepted_head, self.source_head)
                scheduler = self._scheduler(
                    independent_attempt_workspaces=independent,
                    integrate_accepted_patch=integrate_successor,
                )
                self.assertEqual(scheduler.dispatch_ready()["dispatched_task_ids"], ["READ"])
                reader = self._inflight(scheduler, "READ")
                self.assertEqual(scheduler._task_by_id("READ")["write_scope"], [])
                observed = {key: reader.get(key) for key in ("worktree_path", "integration_base_sha")}
                self.assertIsNotNone(reader["worktree_path"], observed)
                workspace = Path(reader["worktree_path"])
                self.assertNotEqual(workspace.resolve(), self.repo.resolve())
                self.assertEqual(reader["integration_base_sha"], accepted_head, observed)
                self.assertEqual(_git_rev_parse(workspace, "HEAD"), accepted_head)
                self.assertEqual((workspace / "generated/value.txt").read_text(), "B")
                inbox = Path(reader["step_dir"]) / "mailboxes" / "reader" / "inbox.jsonl"
                payload = json.loads(inbox.read_text().splitlines()[-1])["payload"]
                self.assertEqual(payload["worktree_path"], str(workspace))

    def _check_noop_verification(self, exit_code):
        self._write_plan([self._writable("NOOP"), self._writable("NEXT", deps=["NOOP"])])
        scheduler = self._scheduler(integration_verification_command=self._verification_command(
            "noop.jsonl", exit_code=exit_code,
        ))
        scheduler.dispatch_ready()
        attempt = deepcopy(self._inflight(scheduler, "NOOP"))
        base = attempt["integration_base_sha"]
        result = self._finish(scheduler, "NOOP")
        calls = self._verification_calls("noop.jsonl")
        observed = {"verification_calls": calls, **self._result_state(result)}
        self.assertEqual(len(calls), 1, observed)
        self.assertEqual(calls[0]["head"], base, observed)
        self.assertEqual(Path(calls[0]["cwd"]), Path(attempt["worktree_path"]).resolve(), observed)
        self.assertEqual(result["integration_verification_exit_code"], exit_code, observed)
        if exit_code == 0:
            self.assertEqual(result["integration_verification_status"], "passed", observed)
            self.assertEqual(result["task_status"], "done", observed)
            self.assertEqual(result["verified_integration_head_sha"], base, observed)
        else:
            self.assertEqual(result["integration_verification_status"], "failed", observed)
            self.assertNotEqual(result["task_status"], "done", observed)
            self.assertEqual(scheduler.dispatch_ready()["dispatched_task_ids"], [], observed)
            self.assertEqual(scheduler._task_graph().statuses["NEXT"], "dependency_blocked")

    def test_successful_noop_runs_applicable_verification_before_done(self):
        self._check_noop_verification(0)

    def test_failed_noop_verification_prevents_done_and_dependent_dispatch(self):
        self._check_noop_verification(17)

    def test_noop_runs_declared_task_verification_instead_of_controller_default(self):
        noop = self._writable("NOOP")
        noop["task_delta_verification_command"] = self._verification_command(
            "task-check.jsonl", exit_code=19,
        )
        self._write_plan([noop])
        scheduler = self._scheduler(integration_verification_command=self._verification_command(
            "controller-check.jsonl",
        ))
        scheduler.dispatch_ready()
        result = self._finish(scheduler, "NOOP")
        observed = self._result_state(result)
        self.assertEqual(len(self._verification_calls("task-check.jsonl")), 1, observed)
        self.assertEqual(self._verification_calls("controller-check.jsonl"), [], observed)
        self.assertEqual(result["integration_verification_exit_code"], 19, observed)
        self.assertNotEqual(result["task_status"], "done", observed)

    def test_noop_repository_delivery_without_verification_is_not_done(self):
        self._write_plan([task("NOOP")])
        scheduler = self._scheduler(integration_verification_command=None)
        scheduler.dispatch_ready()
        result = self._finish(scheduler, "NOOP")
        observed = self._result_state(result)
        self.assertNotEqual(result["task_status"], "done", observed)
        self.assertEqual(result["failure_category"], "noop_verification_unavailable", observed)
        self.assertIsNone(result.get("verified_integration_head_sha"), observed)

    def test_support_without_verification_does_not_claim_verified_integration_sha(self):
        self._write_plan([task("SUPPORT")], owners=[])
        scheduler = self._scheduler(integration_verification_command=None)
        self.assertEqual(scheduler._task_graph().delivery, {})
        scheduler.dispatch_ready()
        self.assertEqual(
            self._inflight(scheduler, "SUPPORT")["integration_base_sha"], self.source_head,
        )
        result = self._finish(scheduler, "SUPPORT")
        observed = self._result_state(result)
        self.assertEqual(result["task_status"], "done", observed)
        self.assertEqual(result["completion_policy"], "accepted_non_code_result", observed)
        self.assertEqual(result["integration_status"], "not_applicable", observed)
        self.assertEqual(result["integration_verification_status"], "not_requested", observed)
        self.assertIsNone(result["verified_integration_head_sha"], observed)
        self.assertIsNone(result["integration_baseline_commit_sha"], observed)

    def test_stale_noop_cannot_claim_new_baseline_without_revalidation(self):
        self._write_plan([self._writable("NOOP"), self._writable("WRITE")])
        scheduler = self._scheduler(integration_verification_command=self._verification_command(
            "stale.jsonl", expected="B",
        ))
        self.assertEqual(set(scheduler.dispatch_ready()["dispatched_task_ids"]), {"NOOP", "WRITE"})
        stale = deepcopy(self._inflight(scheduler, "NOOP"))
        base_a = stale["integration_base_sha"]
        self.assertEqual(_git_rev_parse(stale["worktree_path"], "HEAD"), base_a)
        written = self._finish(scheduler, "WRITE", {"generated/value.txt": "B"})
        self.assertEqual(written["task_status"], "done", self._result_state(written))
        base_b = written["integration_baseline_commit_sha"]
        self.assertNotEqual(base_a, base_b)
        self.assertEqual(_git_rev_parse(stale["worktree_path"], "HEAD"), base_a)
        self.assertFalse((Path(stale["worktree_path"]) / "generated/value.txt").exists())
        before = len(self._verification_calls("stale.jsonl"))
        result = self._finish(scheduler, "NOOP")
        rechecks = self._verification_calls("stale.jsonl")[before:]
        observed = {"base_a": base_a, "base_b": base_b, "rechecks": rechecks,
                    **self._result_state(result)}
        if result["task_status"] == "done":
            self.assertTrue(any(call["head"] == base_b and call["value"] == "B"
                                for call in rechecks), observed)
            self.assertEqual(result["integration_verification_status"], "passed", observed)
            self.assertEqual(result["verified_integration_head_sha"], base_b, observed)
        else:
            self.assertEqual(result["failure_category"], "noop_baseline_changed", observed)
            self.assertIsNone(result.get("verified_integration_head_sha"), observed)
            self.assertNotEqual(result.get("integration_status"), "verified_noop", observed)

    def _completed_candidate(self, command, *, with_support=False):
        items = [self._writable("BUILD")]
        if with_support:
            items.append(self._writable("SUPPORT", deps=["BUILD"]))
        self._write_plan(items, owners=["BUILD"])
        scheduler = self._scheduler(final_candidate_verification_command=command)
        scheduler.dispatch_ready()
        result = self._finish(scheduler, "BUILD", {"generated/value.txt": "A"})
        self.assertEqual(result["task_status"], "done", self._result_state(result))
        if with_support:
            scheduler.dispatch_ready()
            result = self._finish(scheduler, "SUPPORT")
            self.assertEqual(result["task_status"], "done", self._result_state(result))
        self.assertEqual(scheduler._task_graph().summary()["goal_status"], "awaiting_acceptance")
        return scheduler

    def _replace_candidate_contents(self, scheduler, contents):
        # Replace only the real Git candidate, holding the plan and command constant.
        workspace = Path(scheduler.state["integration_baseline"]["integration_baseline_worktree_path"])
        (workspace / "generated/value.txt").write_text(contents, encoding="utf-8")
        for args in (["add", "generated/value.txt"], ["commit", "-m", "replace synthetic candidate"]):
            subprocess.run(["git", "-C", str(workspace), *args], check=True, capture_output=True)
        # Retained baseline metadata is deliberately stale; the cache must inspect HEAD.
        scheduler._write_state()
        return _git_rev_parse(workspace, "HEAD")

    def test_final_verification_reuses_unchanged_candidate_plan_and_command_after_restart(self):
        for expected, status in (("A", "passed"), ("B", "failed")):
            with self.subTest(retained_status=status):
                self.run_dir = self.root / f"unchanged-{status}"
                log = f"unchanged-{status}.jsonl"
                command = self._verification_command(log, expected=expected)
                scheduler = self._completed_candidate(command)
                first = scheduler._complete_final_candidate_verification(1)
                self.assertEqual(first["final_candidate_verification_status"], status)
                restored = self._scheduler(final_candidate_verification_command=command)
                self.assertEqual(restored._complete_final_candidate_verification(2), first)
                self.assertEqual(len(self._verification_calls(log)), 1)

    def test_final_verification_invalidates_passed_and_failed_cache_when_baseline_changes(self):
        for expected, before, after in (("A", "passed", "failed"), ("B", "failed", "passed")):
            with self.subTest(retained_status=before):
                self.run_dir = self.root / f"baseline-{before}"
                log = f"baseline-{before}.jsonl"
                command = self._verification_command(log, expected=expected)
                scheduler = self._completed_candidate(command)
                plan_hash = scheduler._task_graph().plan_sha256
                first = scheduler._complete_final_candidate_verification(1)
                self.assertEqual(first["final_candidate_verification_status"], before)
                new_head = self._replace_candidate_contents(scheduler, "B")
                restored = self._scheduler(final_candidate_verification_command=command)
                self.assertEqual(restored._task_graph().plan_sha256, plan_hash)
                second = restored._complete_final_candidate_verification(2)
                calls = self._verification_calls(log)
                observed = {"before": before, "after": second, "calls": calls, "new_head": new_head}
                self.assertEqual(len(calls), 2, observed)
                self.assertEqual(calls[-1]["head"], new_head, observed)
                self.assertEqual(second["final_candidate_verification_status"], after, observed)

    def test_final_verification_invalidates_passed_and_failed_cache_when_command_changes(self):
        for expected, before, after in (("A", "passed", "failed"), ("B", "failed", "passed")):
            with self.subTest(retained_status=before):
                self.run_dir = self.root / f"command-{before}"
                log = f"command-{before}.jsonl"
                command = self._verification_command(log, expected=expected)
                scheduler = self._completed_candidate(command)
                first = scheduler._complete_final_candidate_verification(1)
                self.assertEqual(first["final_candidate_verification_status"], before)
                changed = self._verification_command(log, expected="B" if expected == "A" else "A")
                restored = self._scheduler(final_candidate_verification_command=changed)
                second = restored._complete_final_candidate_verification(2)
                calls = self._verification_calls(log)
                observed = {"before": before, "after": second, "calls": calls}
                self.assertEqual(len(calls), 2, observed)
                self.assertEqual(calls[0]["head"], calls[1]["head"], observed)
                self.assertEqual(second["final_candidate_verification_command"], changed, observed)
                self.assertEqual(second["final_candidate_verification_status"], after, observed)

    def test_final_verification_invalidates_passed_and_failed_cache_when_delivery_plan_changes(self):
        for expected, status in (("A", "passed"), ("B", "failed")):
            with self.subTest(retained_status=status):
                self.run_dir = self.root / f"plan-{status}"
                log = f"plan-{status}.jsonl"
                command = self._verification_command(log, expected=expected)
                scheduler = self._completed_candidate(command, with_support=True)
                first = scheduler._complete_final_candidate_verification(1)
                self.assertEqual(first["final_candidate_verification_status"], status)
                old_hash = scheduler._task_graph().plan_sha256
                # Isolate the cache boundary; revision adoption is tested in test_task_graph_delivery.
                scheduler.state["backlog"] = apply_requirement_delivery(
                    scheduler.state["backlog"], [delivery("R1", "BUILD", "SUPPORT")],
                )
                self.assertNotEqual(scheduler._task_graph().plan_sha256, old_hash)
                second = scheduler._complete_final_candidate_verification(2)
                calls = self._verification_calls(log)
                observed = {"retained_status": status, "after": second, "calls": calls}
                self.assertEqual(len(calls), 2, observed)
                self.assertEqual(calls[0]["head"], calls[1]["head"], observed)
                self.assertEqual(second["final_candidate_verification_status"], status, observed)
                self.assertNotEqual(first["verification_identity"], second["verification_identity"])
                event_type = (
                    "final_candidate_verified" if status == "passed"
                    else "final_candidate_verification_failed"
                )
                events = [json.loads(line) for line in scheduler.events_path.read_text().splitlines()]
                verifications = [event for event in events if event["event_type"] == event_type]
                self.assertEqual(len(verifications), 2, verifications)
                self.assertEqual(
                    [event["payload"]["verification_identity"] for event in verifications],
                    [first["verification_identity"], second["verification_identity"]],
                )
                self.assertEqual(
                    [event["payload"]["final_candidate_verification_status"] for event in verifications],
                    [status, status],
                )
                self.assertEqual(len({event["idempotency_key"] for event in verifications}), 2)

    def test_final_verification_does_not_reuse_cache_for_dirty_or_untracked_candidate(self):
        for change, expected_status in (("tracked", "failed"), ("untracked", "passed")):
            with self.subTest(change=change):
                self.run_dir = self.root / f"dirty-{change}"
                log = f"dirty-{change}.jsonl"
                command = self._verification_command(log, expected="A")
                scheduler = self._completed_candidate(command)
                first = scheduler._complete_final_candidate_verification(1)
                self.assertEqual(first["final_candidate_verification_status"], "passed")
                workspace = Path(scheduler.state["integration_baseline"]["integration_baseline_worktree_path"])
                original_head = _git_rev_parse(workspace, "HEAD")
                relative = "generated/value.txt" if change == "tracked" else "generated/extra.txt"
                (workspace / relative).write_text("B", encoding="utf-8")
                self.assertEqual(_git_rev_parse(workspace, "HEAD"), original_head)
                for tick in (2, 3):
                    result = scheduler._complete_final_candidate_verification(tick)
                    calls = self._verification_calls(log)
                    observed = {"change": change, "result": result, "calls": calls}
                    self.assertEqual(len(calls), tick, observed)
                    self.assertEqual(result["final_candidate_verification_status"], expected_status, observed)


if __name__ == "__main__":
    unittest.main()
