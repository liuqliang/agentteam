import hashlib
import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from agentteam_runtime import decision_runtime
from agentteam_runtime.decision_ledger import DecisionLedger, decision_record_sha256
from agentteam_runtime.decision_runtime import (
    DecisionRuntimeError,
    publish_run_decision_binding,
    record_task_graph_revision,
    require_active_inherited_decision,
    restore_task_graph_decisions,
)
from agentteam_runtime.experiment_contract import canonical_json_bytes
from agentteam_runtime.task_graph import TaskGraph, apply_requirement_delivery


CONTRACT = {
    "schema_version": "task_graph.v2",
    "goal": "Deliver both capabilities.",
    "requirements": [
        {"requirement_id": "R1", "statement": "First capability works."},
        {"requirement_id": "R2", "statement": "Second capability works."},
    ],
    "semantic_gaps": [],
}


def task(task_id, requirement="R1", deps=()):
    return {
        "task_id": task_id,
        "objective": f"Deliver and verify {task_id}.",
        "required_role": "implementation_worker",
        "risk_target": "L1",
        "read_scope": ["src"],
        "write_scope": ["src"],
        "depends_on": list(deps),
        "requirement_ids": [requirement],
        "acceptance_criteria": [f"Verify {task_id}."],
        "acceptance_bindings": [{
            "criterion": f"Verify {task_id}.", "requirement_ids": [requirement],
        }],
        "backlog_status": "ready",
        "blockers": [],
    }


def delivery(requirement, *tasks):
    return {
        "requirement_id": requirement, "task_ids": list(tasks),
        "rationale": f"These tasks jointly deliver {requirement}.",
    }


class TaskGraphRevisionV2Tests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.run_dir = self.root / "runs" / "revision-v2"
        frozen = self.root / "frozen"
        frozen.mkdir()
        (frozen / "manifest.json").write_text(json.dumps({"digest_sha256": "a" * 64}))
        self.binding = publish_run_decision_binding(self.root, frozen, self.run_dir, {
            "taskpack_id": "revision-v2",
            "decision_contract": {
                "schema_version": "taskpack_decision_contract.v1",
                "root_decision_id": "DEC-goal", "task_bindings": {},
                "decisions": [{
                    "schema_version": "decision_record.v1", "decision_id": "DEC-goal",
                    "revision": 1, "decision_kind": "direction", "subject": "project_direction",
                    "authority_level": "L2", "parent_decision_id": None,
                    "supersedes_decision_id": None, "statement": CONTRACT["goal"],
                    "selected_option": "bounded_implementation", "alternatives": [],
                    "rationale": "Implement the authorized capabilities.", "scope": ["src"],
                    "expected_outcome": "Both capabilities are verified.",
                    "acceptance_refs": ["verification-command"], "status": "active",
                    "created_at": "2026-09-07T00:00:00Z", "created_by": "operator",
                    "previous_revision_sha256": None,
                }],
            },
        }, task_ids=[])
        self.initial = {
            "task_graph_schema_version": "task_graph.v2",
            "items": [task("A"), task("X", "R2")],
            "requirement_delivery": [delivery("R1", "A")],
        }

    def digest(self, backlog):
        return TaskGraph(backlog, contract=CONTRACT).plan_sha256

    def args(self, before, added, updates, *, attempt="ATTEMPT-001"):
        after = deepcopy(before)
        after["items"].extend(deepcopy(added))
        after = apply_requirement_delivery(after, updates)
        return after, {
            "run_dir": self.run_dir, "task_id": "PLANNER", "attempt_id": attempt,
            "created_at": "2026-09-07T00:00:01Z", "created_by": "agent-planner",
            "base_plan_sha256": self.digest(before), "plan_sha256": self.digest(after),
            "added_tasks": added, "requirement_delivery": updates,
            "rationale": "Add the next bounded delivery work.",
        }

    def chain(self, bound=True):
        binding = self.binding if bound else None
        middle, args = self.args(self.initial, [task("B", deps=["A"])], [delivery("R1", "B", "A")])
        first = record_task_graph_revision(binding, **args)
        final, args = self.args(middle, [task("C", "R2", ["B"])], [delivery("R2", "C", "X")],
                                attempt="ATTEMPT-002")
        second = record_task_graph_revision(binding, **args)
        return middle, final, [first, second]

    def restore(self, revisions, retained, *, bound=True, **overrides):
        return restore_task_graph_decisions(self.binding if bound else None, revisions, **{
            "backlog": retained, "initial_backlog": self.initial,
            "graph_contract": CONTRACT, **overrides,
        })

    def contract(self, revision):
        return revision.get("contract") or json.loads(Path(revision["contract_path"]).read_text())

    def test_none_preserves_exact_legacy_contract_and_empty_list_is_v2(self):
        final, args = self.args(self.initial, [task("B")], [])
        args.pop("requirement_delivery")
        first = record_task_graph_revision(self.binding, **args)
        second = record_task_graph_revision(self.binding, **args, requirement_delivery=None)
        expected = {
            "schema_version": "task_graph_revision.v1", "parent_decision_id": "DEC-goal",
            "source_task_id": "PLANNER", "attempt_id": args["attempt_id"],
            **{key: args[key] for key in (
                "base_plan_sha256", "plan_sha256", "added_tasks", "rationale", "created_by",
            )},
        }
        self.assertEqual(first, second)
        self.assertEqual(Path(first["contract_path"]).read_text(),
                         json.dumps(expected, sort_keys=True, separators=(",", ":")) + "\n")
        identity = hashlib.sha256(canonical_json_bytes(expected)).hexdigest()
        self.assertEqual(first["decision_id"], "DEC-task-graph-" + identity[:24])
        self.assertEqual(restore_task_graph_decisions(self.binding, [first])["task_bindings"],
                         {"B": first["decision_id"]})
        self.assertIsNone(record_task_graph_revision(None, **args))
        explicit = record_task_graph_revision(self.binding, **args, requirement_delivery=[])
        self.assertNotEqual(first["decision_id"], explicit["decision_id"])
        self.assertEqual(self.contract(explicit)["schema_version"], "task_graph_revision.v2")
        self.assertEqual(self.contract(explicit)["requirement_delivery"], [])
        self.restore([explicit], final)
        with self.assertRaisesRegex(DecisionRuntimeError, "migrate"):
            self.restore([first], final)

    def test_publication_is_canonical_idempotent_and_contains_only_deltas(self):
        final, args = self.args(self.initial, [task("B"), task("C", "R2")],
                                [delivery("R2", "X", "C"), delivery("R1", "B", "A")])
        first = record_task_graph_revision(self.binding, **args)
        args["created_at"] = "2026-09-07T00:05:00Z"
        args["requirement_delivery"].reverse()
        for row in args["requirement_delivery"]:
            row["task_ids"].reverse()
        self.assertEqual(record_task_graph_revision(self.binding, **args), first)
        contract = self.contract(first)
        self.assertEqual(contract["requirement_delivery"], [delivery("R1", "A", "B"), delivery("R2", "C", "X")])
        self.assertEqual([item["task_id"] for item in contract["added_tasks"]], ["B", "C"])
        self.assertEqual(set(contract), {
            "schema_version", "parent_decision_id", "source_task_id", "attempt_id",
            "base_plan_sha256", "plan_sha256", "added_tasks", "rationale", "created_by",
            "requirement_delivery",
        })
        self.assertEqual(len(DecisionLedger(self.root).latest_decisions()), 2)
        self.assertEqual(len(DecisionLedger(self.root).artifact_links()), 2)
        self.assertEqual(len(list((self.run_dir / "contracts/task_graph").glob("*.json"))), 1)
        self.restore([first], final)

    def test_replays_two_partial_revisions_without_mutating_inputs_or_progress(self):
        for bound in (True, False):
            with self.subTest(bound=bound):
                _middle, final, revisions = self.chain(bound)
                for item in final["items"]:
                    item.update(backlog_status="done", blockers=[], attempt_count=3)
                final["items"].append({"task_id": "PLANNER", "task_kind": "decompose_backlog"})
                before = deepcopy((self.initial, final, revisions, self.binding, CONTRACT))
                restored = self.restore(revisions, final, bound=bound)
                self.assertEqual(self.restore(revisions, final, bound=bound), restored)
                if bound:
                    self.assertEqual(restored["task_bindings"], {
                        "B": revisions[0]["decision_id"], "C": revisions[1]["decision_id"],
                    })
                else:
                    self.assertIsNone(restored)
                self.assertEqual(before, (self.initial, final, revisions, self.binding, CONTRACT))
                self.assertEqual(self.contract(revisions[1])["requirement_delivery"], [delivery("R2", "C", "X")])

    def test_delivery_only_revision_does_not_rebind_existing_tasks(self):
        for bound in (True, False):
            with self.subTest(bound=bound):
                final, args = self.args(self.initial, [], [delivery("R2", "X")])
                revision = record_task_graph_revision(self.binding if bound else None, **args)
                self.assertEqual(revision["added_task_ids"], [])
                restored = self.restore([revision], final, bound=bound)
                self.assertEqual(restored, self.binding if bound else None)

    def test_rejects_retained_task_and_delivery_drift(self):
        for bound in (True, False):
            _middle, final, revisions = self.chain(bound)
            changed = []
            for index in (0, 2):
                altered = deepcopy(final)
                altered["items"][index]["objective"] = "An unapproved replacement."
                changed.append(altered)
            altered = deepcopy(final)
            altered["items"][2]["depends_on"] = []
            changed.append(altered)
            altered = deepcopy(final)
            altered["requirement_delivery"][0]["task_ids"] = ["A"]
            changed.append(altered)
            altered = deepcopy(final)
            altered["requirement_delivery"][0]["rationale"] = "Changed delivery rationale."
            changed.append(altered)
            altered = deepcopy(final)
            altered["items"].append(task("EXTRA"))
            changed.append(altered)
            altered = deepcopy(final)
            altered["items"].pop()
            changed.append(altered)
            for index, altered in enumerate(changed):
                with self.subTest(bound=bound, case=index), self.assertRaises(DecisionRuntimeError):
                    self.restore(revisions, altered, bound=bound)

    def test_rejects_missing_reordered_and_duplicate_adopted_revisions(self):
        for bound in (True, False):
            _middle, final, revisions = self.chain(bound)
            for retained in ([], revisions[:1], revisions[1:], revisions[::-1],
                             [revisions[0], *revisions]):
                with self.subTest(bound=bound, retained=retained), self.assertRaises(DecisionRuntimeError):
                    self.restore(retained, final, bound=bound)

    def test_rejects_original_backlog_and_contract_drift(self):
        for bound in (True, False):
            _middle, final, revisions = self.chain(bound)
            altered = deepcopy(self.initial)
            altered["items"][0]["objective"] = "Changed original task."
            for overrides in ({"initial_backlog": altered},
                              {"graph_contract": {**CONTRACT, "goal": "Changed goal."}}):
                with self.subTest(bound=bound, overrides=overrides), self.assertRaisesRegex(
                    DecisionRuntimeError, "base plan digest mismatch",
                ):
                    self.restore(revisions, final, bound=bound, **overrides)
            with self.assertRaisesRegex(DecisionRuntimeError, "replayed plan"):
                self.restore([], altered, bound=bound)

    def test_v2_requires_all_replay_inputs_and_rejects_silent_migration(self):
        _middle, final, revisions = self.chain()
        for field in ("backlog", "initial_backlog", "graph_contract"):
            with self.subTest(field=field), self.assertRaisesRegex(DecisionRuntimeError, "requires v2"):
                self.restore(revisions, final, **{field: None})
        with self.assertRaisesRegex(DecisionRuntimeError, "requires v2"):
            restore_task_graph_decisions(self.binding, revisions)
        legacy = {"items": self.initial["items"]}
        with self.assertRaisesRegex(DecisionRuntimeError, "migrate"):
            self.restore(revisions, final, initial_backlog=legacy)
        with self.assertRaisesRegex(DecisionRuntimeError, "unsupported"):
            self.restore(revisions, final, graph_contract={**CONTRACT, "schema_version": "task_graph.v3"})

    def test_valid_ledger_or_inline_record_cannot_bypass_old_or_new_plan_digests(self):
        for bound in (True, False):
            for field, error in (("base_plan_sha256", "base plan"), ("plan_sha256", "new plan")):
                with self.subTest(bound=bound, field=field):
                    final, args = self.args(self.initial, [task("B")], [delivery("R1", "A", "B")])
                    args[field] = "f" * 64
                    revision = record_task_graph_revision(self.binding if bound else None, **args)
                    with self.assertRaisesRegex(DecisionRuntimeError, error):
                        self.restore([revision], final, bound=bound)

    def test_replay_validates_structure_and_additive_delivery(self):
        bad_deltas = [
            ([task("A")], [], "duplicate task_id"),
            ([task("B", deps=["missing"])], [], "unknown dependency"),
            ([task("B", deps=["C"]), task("C", deps=["B"])], [], "cycle"),
            ([task("B")], [delivery("R1", "B")], "may not remove"),
            ([], [delivery("R2", "missing")], "delivery task"),
            ([], [delivery("R2", "A")], "matching requirement"),
        ]
        for bound in (True, False):
            for added, updates, error in bad_deltas:
                with self.subTest(bound=bound, error=error):
                    _final, args = self.args(self.initial, [], [])
                    args.update(added_tasks=added, requirement_delivery=updates)
                    revision = record_task_graph_revision(self.binding if bound else None, **args)
                    with self.assertRaisesRegex(DecisionRuntimeError, error):
                        self.restore([revision], self.initial, bound=bound)

    def test_publication_crash_boundaries_retry_without_adopting_future_files(self):
        ledger = DecisionLedger(self.root)
        for index, phase in enumerate(("contract", "decision", "artifact")):
            with self.subTest(phase=phase):
                final, args = self.args(self.initial, [task("B")], [delivery("R1", "A", "B")],
                                        attempt=f"ATTEMPT-CRASH-{index}")
                before = set((self.run_dir / "contracts/task_graph").glob("*.json"))
                method = "append_decision" if phase == "contract" else "append_artifact_link"
                original = DecisionLedger.append_artifact_link

                def fail_after_link(instance, link):
                    original(instance, link)
                    raise RuntimeError("publication interrupted")

                effect = fail_after_link if phase == "artifact" else RuntimeError("publication interrupted")
                with patch.object(DecisionLedger, method, autospec=True, side_effect=effect):
                    with self.assertRaisesRegex(RuntimeError, "publication interrupted"):
                        record_task_graph_revision(self.binding, **args)
                paths = set((self.run_dir / "contracts/task_graph").glob("*.json")) - before
                self.assertEqual(len(paths), 1)
                path = paths.pop()
                pending = {
                    "decision_id": "DEC-task-graph-" + path.stem[:24],
                    "contract_path": str(path),
                    "contract_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                    "base_plan_sha256": args["base_plan_sha256"], "plan_sha256": args["plan_sha256"],
                    "added_task_ids": ["B"],
                }
                self.assertEqual(self.restore([], self.initial), self.binding)
                with self.assertRaises(DecisionRuntimeError):
                    self.restore([], final)
                if phase != "artifact":
                    with self.assertRaisesRegex(DecisionRuntimeError, "matching decision artifact"):
                        self.restore([pending], final)
                retried = record_task_graph_revision(self.binding, **{
                    **args, "created_at": "2026-09-07T00:10:00Z",
                })
                self.assertEqual(retried, pending)
                self.assertEqual(record_task_graph_revision(self.binding, **args), retried)
                self.restore([retried], final)
        self.assertEqual(len(ledger.latest_decisions()), 4)
        self.assertEqual(len(ledger.artifact_links()), 4)

    def test_failure_before_contract_writes_no_graph_revision(self):
        _final, args = self.args(self.initial, [task("B")], [])
        with patch.object(decision_runtime, "_publish_idempotent_json", side_effect=RuntimeError("interrupted")):
            with self.assertRaises(RuntimeError):
                record_task_graph_revision(self.binding, **args)
        self.assertFalse((self.run_dir / "contracts/task_graph").exists())
        self.assertEqual(len(DecisionLedger(self.root).latest_decisions()), 1)

    def test_future_published_revision_does_not_advance_retained_plan(self):
        middle, _final, revisions = self.chain()
        restored = self.restore(revisions[:1], middle)
        self.assertEqual(restored["task_bindings"], {"B": revisions[0]["decision_id"]})
        self.assertEqual(len(list((self.run_dir / "contracts/task_graph").glob("*.json"))), 2)

    def test_missing_or_tampered_contract_and_changed_summary_are_rejected(self):
        _middle, final, revisions = self.chain()
        revision = revisions[1]
        path = Path(revision["contract_path"])
        original = path.read_bytes()
        path.unlink()
        with self.assertRaisesRegex(DecisionRuntimeError, "unreadable"):
            self.restore(revisions, final)
        altered = json.loads(original)
        altered["requirement_delivery"][0]["rationale"] = "Changed immutable delivery."
        path.write_text(json.dumps(altered))
        with self.assertRaisesRegex(DecisionRuntimeError, "digest mismatch"):
            self.restore(revisions, final)
        updated = {**revision, "contract_sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
        with self.assertRaisesRegex(DecisionRuntimeError, "matching decision artifact"):
            self.restore([revisions[0], updated], final)
        path.write_bytes(original)
        for field, value in (("added_task_ids", []), ("base_plan_sha256", "f" * 64),
                             ("plan_sha256", "f" * 64)):
            with self.subTest(field=field), self.assertRaises(DecisionRuntimeError):
                self.restore([revisions[0], {**revision, field: value}], final)

    def test_revoked_execution_or_parent_authority_cannot_be_recovered(self):
        middle, final, revisions = self.chain()
        ledger = DecisionLedger(self.root)
        for decision_id in (revisions[1]["decision_id"], "DEC-goal"):
            record = next(item for item in ledger.latest_decisions() if item["decision_id"] == decision_id)
            ledger.append_decision({
                **record, "revision": 2, "status": "superseded",
                "previous_revision_sha256": decision_record_sha256(record),
            })
            with self.assertRaisesRegex(DecisionRuntimeError, "decision authority"):
                self.restore(revisions if decision_id != "DEC-goal" else revisions[:1],
                             final if decision_id != "DEC-goal" else middle)

    def test_active_ancestor_check_is_opt_in_and_rejects_revoked_root(self):
        middle, _final, revisions = self.chain()
        binding = self.restore(revisions[:1], middle)
        child_id = revisions[0]["decision_id"]
        self.assertEqual(require_active_inherited_decision(binding, "B", check_ancestors=True), child_id)
        ledger = DecisionLedger(self.root)
        root = next(item for item in ledger.latest_decisions() if item["decision_id"] == "DEC-goal")
        ledger.append_decision({
            **root, "revision": 2, "status": "superseded",
            "previous_revision_sha256": decision_record_sha256(root),
        })
        self.assertEqual(require_active_inherited_decision(binding, "B"), child_id)
        with self.assertRaisesRegex(DecisionRuntimeError, "ancestor.*inactive"):
            require_active_inherited_decision(binding, "B", check_ancestors=True)
        self.assertIsNone(require_active_inherited_decision(None, "B", check_ancestors=True))

    def test_active_ancestor_check_rejects_missing_parent_and_cycles(self):
        binding = {**self.binding, "task_bindings": {"B": "DEC-child"}}
        child = {"decision_id": "DEC-child", "status": "active", "parent_decision_id": "DEC-parent"}
        for records, error in (([child], "missing"), ([child, {
            "decision_id": "DEC-parent", "status": "active", "parent_decision_id": "DEC-child",
        }], "cyclic")):
            with self.subTest(error=error), patch.object(DecisionLedger, "latest_decisions", return_value=records):
                self.assertEqual(require_active_inherited_decision(binding, "B"), "DEC-child")
                with self.assertRaisesRegex(DecisionRuntimeError, error):
                    require_active_inherited_decision(binding, "B", check_ancestors=True)

    def test_unbound_inline_publication_is_detached_and_writes_no_authority(self):
        final, args = self.args(self.initial, [task("B")], [delivery("R1", "B", "A")])
        before = DecisionLedger(self.root).entries()
        first = record_task_graph_revision(None, **args)
        self.assertEqual(record_task_graph_revision(None, **{**args, "created_at": "later"}), first)
        self.assertIsNone(first["decision_id"])
        self.assertIsNone(first["contract"]["parent_decision_id"])
        self.assertNotIn("contract_path", first)
        self.assertNotIn("contract_sha256", first)
        self.assertIsNone(self.restore([first], final, bound=False))
        args["added_tasks"][0]["objective"] = "Mutated caller input."
        args["requirement_delivery"][0]["task_ids"].clear()
        self.assertEqual(first["contract"]["added_tasks"][0]["objective"], task("B")["objective"])
        self.assertEqual(first["contract"]["requirement_delivery"], [delivery("R1", "A", "B")])
        self.assertEqual(DecisionLedger(self.root).entries(), before)
        self.assertFalse((self.run_dir / "contracts/task_graph").exists())

    def test_bound_and_unbound_revisions_cannot_be_mixed_or_downgraded(self):
        _middle, final, bound = self.chain()
        _middle, _final, unbound = self.chain(False)
        for authority in (True, False):
            for revisions in ([bound[0], unbound[1]], [unbound[0], bound[1]]):
                with self.subTest(authority=authority), self.assertRaisesRegex(DecisionRuntimeError, "authority"):
                    self.restore(revisions, final, bound=authority)
        forged = {**bound[0], "decision_id": None}
        with self.assertRaisesRegex(DecisionRuntimeError, "authority"):
            self.restore([forged], final, bound=False)
        forged = {**unbound[0], "contract": self.contract(bound[0])}
        with self.assertRaisesRegex(DecisionRuntimeError, "authority"):
            self.restore([forged], final, bound=False)

    def test_replay_cannot_rebind_an_existing_task(self):
        middle, _final, revisions = self.chain()
        binding = {**self.binding, "task_bindings": {"B": "DEC-goal"}}
        with self.assertRaisesRegex(DecisionRuntimeError, "cannot rebind"):
            restore_task_graph_decisions(binding, revisions[:1], backlog=middle,
                                         initial_backlog=self.initial, graph_contract=CONTRACT)
        self.assertEqual(binding["task_bindings"], {"B": "DEC-goal"})

    def test_incomplete_or_unknown_inline_contract_cannot_be_replayed(self):
        middle, _final, revisions = self.chain(False)
        for field, value in (("schema_version", "task_graph_revision.v3"),
                             ("schema_version", []), ("rationale", ""),
                             ("added_tasks", [None]), ("requirement_delivery", None)):
            altered = deepcopy(revisions[0])
            altered["contract"][field] = value
            with self.subTest(field=field, value=value), self.assertRaises(DecisionRuntimeError):
                self.restore([altered], middle, bound=False)
        altered = deepcopy(revisions[0])
        del altered["contract"]["requirement_delivery"]
        with self.assertRaisesRegex(DecisionRuntimeError, "shape"):
            self.restore([altered], middle, bound=False)
        self.assertEqual(restore_task_graph_decisions(self.binding, None), self.binding)


if __name__ == "__main__":
    unittest.main()
