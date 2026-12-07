"""No-provider Author/taskpack contract checks, not semantic acceptance evidence."""

import copy
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agentteam_runtime import taskpack as packs
from agentteam_runtime import taskpack_author as author
from agentteam_runtime.task_graph import TaskGraph, task_graph_contract


class TaskGraphAuthorContractTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        subprocess.run(
            ["git", "init", "--quiet", str(self.repo)], check=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        self.provider_guard = patch.object(
            author, "_run_codex_author_command",
            side_effect=AssertionError("provider calls are forbidden in contract tests"),
        )
        self.provider_guard.start()
        self.addCleanup(self.provider_guard.stop)

    def write_json(self, path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")

    def draft(self, name="draft", **kwargs):
        result = packs.draft_taskpack_files(
            self.repo, "Implement bounded request handling.", self.root / "drafts",
            taskpack_id=name, **kwargs,
        )
        directory = Path(result["taskpack_dir"])
        return directory, packs.load_taskpack(directory)

    def template(self, name="template", goal="Implement bounded request handling."):
        context = self.root / (name + "-context")
        context.mkdir()
        path = author._write_author_template_bundle(
            author_context_dir=context, project_root=self.repo, taskpack_id=name,
            goal=goal,
        )
        bundle = json.loads(path.read_text(encoding="utf-8"))
        directory = self.root / name
        directory.mkdir()
        for filename, value in bundle["templates"].items():
            if isinstance(value, str):
                (directory / filename).write_text(value, encoding="utf-8")
            else:
                self.write_json(directory / filename, value)
        return directory, bundle

    def graph(self, loaded):
        return TaskGraph(
            loaded["backlog"],
            contract=task_graph_contract(loaded["backlog"], loaded["taskpack"]),
        )

    def declare_delivery(self, loaded, task_ids=None):
        items = loaded["backlog"]["items"]
        loaded["backlog"]["requirement_delivery"] = [{
            "requirement_id": "REQ-001",
            "task_ids": task_ids or [items[-1]["task_id"]],
            "rationale": "These tasks jointly deliver the requested behavior and evidence.",
        }]

    def test_new_default_drafts_have_explicit_partial_graph_and_bound_tasks(self):
        for routing in (True, False):
            with self.subTest(routing=routing):
                directory, loaded = self.draft(str(routing).lower(), role_routing=routing)
                self.assertEqual(packs.validate_taskpack(directory)["status"], "accepted")
                self.assertEqual(loaded["backlog"]["task_graph_schema_version"], "task_graph.v2")
                self.assertEqual(loaded["backlog"]["requirement_delivery"], [])
                self.assertEqual(self.graph(loaded).unassigned_requirement_ids, ["REQ-001"])
                self.assertNotIn("decision_contract", loaded["taskpack"])
                for item in loaded["backlog"]["items"]:
                    self.assertTrue(item["work_unit_id"])
                    self.assertEqual(item["requirement_ids"], ["REQ-001"])
                    self.assertEqual(item["acceptance_bindings"][0]["criterion"], item["acceptance_criteria"][0])

    def test_fake_author_alone_declares_synthetic_delivery(self):
        result = author.draft_taskpack_from_goal(
            self.repo, "Implement bounded request handling.", self.root / "fake-drafts",
            taskpack_id="fake-fixture", author_runtime="fake",
        )
        loaded = packs.load_taskpack(result["taskpack_dir"])
        delivery = loaded["backlog"]["requirement_delivery"]
        self.assertEqual(delivery[0]["task_ids"], ["TASK-FAKE_FIXTURE-001"])
        self.assertIn("Synthetic fake-author fixture", delivery[0]["rationale"])
        self.assertEqual(self.graph(loaded).unassigned_requirement_ids, [])
        for task in loaded["backlog"]["items"]:
            task["backlog_status"] = "done"
        self.assertEqual(self.graph(loaded).summary()["goal_status"], "awaiting_acceptance")
        packs.validate_taskpack(result["taskpack_dir"])
        _, production = self.draft("production-scaffold")
        self.assertEqual(production["backlog"]["requirement_delivery"], [])
        skeleton = packs.draft_deterministic_taskpack_skeleton(
            self.repo, "Implement bounded request handling.", self.root / "skeletons",
            taskpack_id="unassigned-skeleton",
        )
        materialized = packs.auto_materialize_semantic_taskpack(
            skeleton["taskpack_dir"], self.root / "materialized", taskpack_id="unassigned-materialized",
        )
        self.assertEqual(packs.load_taskpack(materialized["taskpack_dir"])["backlog"]["requirement_delivery"], [])

    def test_templates_are_valid_without_placeholder_repairs_or_fabricated_map(self):
        for name, goal in (
            ("implement", "Implement bounded request handling."),
            ("optimize", "Optimize request latency with measured evidence."),
            ("audit", "Audit repository request handling."),
        ):
            with self.subTest(goal=goal):
                directory, bundle = self.template(name, goal)
                author._verify_required_taskpack_files(directory)
                self.assertEqual(packs.validate_taskpack(directory)["status"], "accepted")
                loaded = packs.load_taskpack(directory)
                before = copy.deepcopy(loaded["backlog"])
                author._canonicalize_codex_taskpack_files(directory)
                after = packs.load_taskpack(directory)["backlog"]
                for field in ("task_graph_schema_version", "requirement_delivery"):
                    self.assertEqual(after[field], before[field])
                for original, normalized in zip(before["items"], after["items"]):
                    for field in (*packs.TASKPACK_TASK_GRAPH_TASK_FIELDS, "depends_on"):
                        self.assertEqual(original.get(field), normalized.get(field))
                    if original["required_role"] == packs.REPO_MAP_ROLE:
                        self.assertEqual(original["required_deliverables"], normalized["required_deliverables"])
                self.assertNotIn("replace_with", json.dumps(bundle["templates"]))
                self.assertEqual(loaded["taskpack"]["policy"]["independent_review_mode"], "milestone")
                self.assertIsInstance(loaded["taskpack"]["runtime"]["codex"]["timeout_seconds"], int)
                self.assertFalse((self.repo / packs.REPO_MAP_HANDOFF_PATH).exists())
                self.assertEqual(self.graph(loaded).summary()["goal_status"], "planning_gap")

    def test_author_prompt_explains_delivery_boundaries_and_partial_planning(self):
        prompt = author._author_prompt(
            project_root=self.repo, goal="Implement bounded request handling.",
            taskpack_id="prompt", taskpack_dir=self.root / "prompt",
            author_context_dir=self.root / "context",
            repo_map={"paths": {
                "manifest_path": "manifest.json", "inventory_path": "inventory.json",
                "symbols_path": "symbols.json",
            }},
        )
        for phrase in (
            "task_graph.v2", "partial plan", "requirement_delivery", "conjunctive",
            "not acceptance", "No forced map/code/test role pipeline", "no-op delivery",
            "semantic_gaps", "frozen legacy v1", "Every task, including mapping",
        ):
            self.assertIn(phrase, prompt)

    def test_new_codex_author_rejects_version_downgrade_at_adoption_and_timeout(self):
        for returncode in (0, -9):
            for version in (None, "task_graph.v1"):
                for phase in ("output", "after_normalization"):
                    with self.subTest(returncode=returncode, version=version, phase=phase):
                        name = f"downgrade-{abs(returncode)}-{version or 'missing'}-{phase}".replace(".", "-").replace("_", "-")

                        def downgrade(directory):
                            path = directory / "backlog.json"
                            backlog = json.loads(path.read_text(encoding="utf-8"))
                            backlog.pop("requirement_delivery")
                            if version is None:
                                backlog.pop("task_graph_schema_version")
                            else:
                                backlog["task_graph_schema_version"] = version
                            self.write_json(path, backlog)
                            # This same payload is deliberately still valid as a legacy bundle.
                            packs.validate_taskpack(directory)

                        def write_output(_command, **kwargs):
                            bundle_path = kwargs["author_context_dir"] / "required_file_templates.json"
                            bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
                            for filename, value in bundle["templates"].items():
                                path = kwargs["taskpack_dir"] / filename
                                if isinstance(value, str):
                                    path.write_text(value, encoding="utf-8")
                                else:
                                    self.write_json(path, value)
                            if phase == "output":
                                downgrade(kwargs["taskpack_dir"])
                            self.write_json(kwargs["result_path"], {})
                            self.write_json(kwargs["state_path"], {})
                            return subprocess.CompletedProcess([], returncode, "", "")

                        original_normalizer = author._canonicalize_codex_taskpack_files

                        def normalize(directory):
                            original_normalizer(directory)
                            if phase == "after_normalization":
                                downgrade(directory)

                        expected_error = "timed out" if returncode == -9 else "explicitly declare task_graph.v2"
                        with patch.object(author, "_run_codex_author_command", side_effect=write_output) as runner, patch.object(
                            author, "_canonicalize_codex_taskpack_files", side_effect=normalize,
                        ) as normalizer, self.assertRaisesRegex(packs.TaskpackValidationError, expected_error):
                            author.draft_taskpack_from_goal(
                                self.repo, "Implement bounded request handling.", self.root / "authored",
                                taskpack_id=name, author_runtime="codex", codex_command=["codex", "exec"],
                            )
                        runner.assert_called_once()
                        self.assertEqual(normalizer.call_count, int(phase == "after_normalization"))

    def test_new_author_adoption_checks_the_declared_backlog_not_a_decoy_file(self):
        directory, _ = self.template("declared-backlog")
        loaded = packs.load_taskpack(directory)
        legacy_backlog = copy.deepcopy(loaded["backlog"])
        legacy_backlog.pop("task_graph_schema_version")
        legacy_backlog.pop("requirement_delivery")
        loaded["taskpack"]["files"]["backlog"] = "verification.json"
        self.write_json(directory / "taskpack.yaml", loaded["taskpack"])
        self.write_json(directory / "verification.json", {**loaded["verification"], **legacy_backlog})
        author._verify_required_taskpack_files(directory)
        packs.validate_taskpack(directory)
        with self.assertRaisesRegex(packs.TaskpackValidationError, "explicitly declare task_graph.v2"):
            author._validate_new_codex_taskpack(directory)

    def test_mapping_relevance_does_not_cover_an_unassigned_requirement(self):
        directory, loaded = self.draft()
        loaded["taskpack"]["semantic_authority"]["requirements"].append({
            "requirement_id": "REQ-002", "statement": "Preserve redirect behavior.",
            "source_refs": ["operator-goal"],
        })
        mapping, implementation = loaded["backlog"]["items"]
        mapping["requirement_ids"].append("REQ-002")
        mapping["acceptance_bindings"][0]["requirement_ids"].append("REQ-002")
        mapping["backlog_status"] = implementation["backlog_status"] = "done"
        self.declare_delivery(loaded)
        self.write_json(directory / "taskpack.yaml", loaded["taskpack"])
        self.write_json(directory / "backlog.json", loaded["backlog"])
        self.assertEqual(packs.validate_taskpack(directory)["status"], "accepted")
        graph = self.graph(packs.load_taskpack(directory))
        self.assertEqual(graph.unassigned_requirement_ids, ["REQ-002"])
        self.assertEqual(graph.summary()["goal_status"], "planning_gap")

    def test_joint_delivery_requires_all_tasks_and_only_reaches_acceptance(self):
        directory, loaded = self.draft(role_routing=False)
        first = loaded["backlog"]["items"][0]
        second = copy.deepcopy(first)
        second["task_id"] = second["work_unit_id"] = "VERIFY-002"
        second["objective"] = "Verify existing request behavior without manufacturing a diff."
        loaded["backlog"]["items"].append(second)
        first["backlog_status"] = "done"
        self.declare_delivery(loaded, [first["task_id"], second["task_id"]])
        self.write_json(directory / "backlog.json", loaded["backlog"])
        self.assertEqual(packs.validate_taskpack(directory)["status"], "accepted")
        self.assertEqual(self.graph(loaded).summary()["goal_status"], "in_progress")
        second["backlog_status"] = "done"
        self.assertEqual(self.graph(loaded).summary()["goal_status"], "awaiting_acceptance")

    def test_v2_bundle_validation_invokes_shared_graph(self):
        directory, _ = self.draft()
        with patch.object(packs, "TaskGraph", wraps=TaskGraph) as shared:
            packs.validate_taskpack(directory)
        shared.assert_called_once()
        self.assertEqual(shared.call_args.kwargs["contract"]["schema_version"], "task_graph.v2")

    def test_v2_requires_authority_even_with_legacy_verification(self):
        directory, loaded = self.draft()
        for authority in (None, {}, {"schema_version": "taskpack_semantic_authority.v1", "requirements": []}):
            with self.subTest(authority=authority):
                taskpack = copy.deepcopy(loaded["taskpack"])
                taskpack["semantic_authority"] = authority
                self.write_json(directory / "taskpack.yaml", taskpack)
                with self.assertRaises(packs.TaskpackValidationError):
                    packs.validate_taskpack(directory)

    def test_delivery_requires_relevance_and_matching_task_binding(self):
        directory, loaded = self.draft()
        loaded["taskpack"]["semantic_authority"]["requirements"].append({
            "requirement_id": "REQ-002", "statement": "Preserve redirects.",
            "source_refs": ["operator-goal"],
        })
        self.declare_delivery(loaded)
        self.write_json(directory / "taskpack.yaml", loaded["taskpack"])
        for field in ("requirement_ids", "acceptance_bindings"):
            with self.subTest(field=field):
                backlog = copy.deepcopy(loaded["backlog"])
                task = backlog["items"][-1]
                if field == "requirement_ids":
                    task[field] = ["REQ-002"]
                else:
                    task[field][0]["requirement_ids"] = ["REQ-002"]
                self.write_json(directory / "backlog.json", backlog)
                with self.assertRaises(packs.TaskpackValidationError):
                    packs.validate_taskpack(directory)

    def test_read_only_audit_can_own_delivery_without_role_inference(self):
        directory, _ = self.template("audit-delivery", "Audit request handling in the repository.")
        loaded = packs.load_taskpack(directory)
        task = loaded["backlog"]["items"][0]
        task["required_role"] = packs.REPO_MAP_ROLE
        task["work_type"] = "repository_mapping"
        loaded["agent_pool"]["agents"][0]["role"] = packs.REPO_MAP_ROLE
        loaded["agent_pool"]["role_runtime_profiles"] = {packs.REPO_MAP_ROLE: {"adapter": "fake"}}
        self.declare_delivery(loaded)
        self.write_json(directory / "agent_pool.json", loaded["agent_pool"])
        self.write_json(directory / "backlog.json", loaded["backlog"])
        self.assertEqual(packs.validate_taskpack(directory)["status"], "accepted")
        self.assertEqual(self.graph(loaded).unassigned_requirement_ids, [])

    def test_v2_freeze_and_reload_preserve_contract_and_plan_hash(self):
        directory, loaded = self.draft(role_routing=False)
        self.declare_delivery(loaded)
        self.write_json(directory / "backlog.json", loaded["backlog"])
        before = self.graph(loaded).plan_sha256
        result = packs.freeze_taskpack(directory, self.root / "frozen", expected_authoring_mode="direct_draft")
        frozen = packs.load_taskpack(result["frozen_taskpack_dir"])
        self.assertEqual(frozen["backlog"], loaded["backlog"])
        self.assertEqual(frozen["taskpack"]["semantic_authority"], loaded["taskpack"]["semantic_authority"])
        self.assertNotIn("decision_contract", frozen["taskpack"])
        self.assertEqual(self.graph(frozen).plan_sha256, before)

    def test_invalid_delivery_contracts_are_rejected(self):
        directory, loaded = self.draft()
        self.declare_delivery(loaded)
        original = loaded["backlog"]
        task_id = original["items"][-1]["task_id"]
        for name, change in (
            ("unknown task", {"task_ids": ["FUTURE-TASK"]}),
            ("unknown requirement", {"requirement_id": "REQ-MISSING"}),
            ("empty members", {"task_ids": []}),
            ("duplicate members", {"task_ids": [task_id, task_id]}),
            ("non-string member", {"task_ids": [{}]}),
            ("empty rationale", {"rationale": " "}),
            ("oversized rationale", {"rationale": "x" * 2001}),
            ("unexpected alternative mode", {"mode": "any"}),
        ):
            with self.subTest(name=name):
                backlog = copy.deepcopy(original)
                backlog["requirement_delivery"][0].update(change)
                self.write_json(directory / "backlog.json", backlog)
                with self.assertRaises(packs.TaskpackValidationError):
                    packs.validate_taskpack(directory)
        backlog = copy.deepcopy(original)
        backlog["requirement_delivery"].append(copy.deepcopy(backlog["requirement_delivery"][0]))
        self.write_json(directory / "backlog.json", backlog)
        with self.assertRaisesRegex(packs.TaskpackValidationError, "duplicate delivery requirement_id"):
            packs.validate_taskpack(directory)

    def test_invalid_task_references_bindings_cycles_and_continuations_are_rejected(self):
        directory, loaded = self.draft()
        self.declare_delivery(loaded)
        for field, value in (
            ("requirement_ids", ["REQ-MISSING"]),
            ("requirement_ids", [{}]),
            ("acceptance_bindings", []),
            ("acceptance_bindings", None),
            ("acceptance_criteria", [{}]),
            ("acceptance_bindings", [{"criterion": "undeclared", "requirement_ids": ["REQ-001"]}]),
            ("depends_on", ["FUTURE-TASK"]),
            ("depends_on", [loaded["backlog"]["items"][-1]["task_id"]]),
            ("continuation_of", loaded["backlog"]["items"][0]["task_id"]),
        ):
            with self.subTest(field=field, value=value):
                backlog = copy.deepcopy(loaded["backlog"])
                backlog["items"][-1][field] = value
                self.write_json(directory / "backlog.json", backlog)
                with self.assertRaises(packs.TaskpackValidationError):
                    packs.validate_taskpack(directory)

    def test_versions_and_absent_delivery_are_not_guessed(self):
        directory, loaded = self.draft()
        for version in (None, "task_graph.v1", "task_graph.v99", {}, ""):
            with self.subTest(version=version):
                backlog = copy.deepcopy(loaded["backlog"])
                if version is None:
                    backlog.pop("task_graph_schema_version")
                else:
                    backlog["task_graph_schema_version"] = version
                self.write_json(directory / "backlog.json", backlog)
                with self.assertRaises(packs.TaskpackValidationError):
                    packs.validate_taskpack(directory)
        backlog = copy.deepcopy(loaded["backlog"])
        backlog.pop("requirement_delivery")
        self.write_json(directory / "backlog.json", backlog)
        with self.assertRaisesRegex(packs.TaskpackValidationError, "requirement_delivery"):
            packs.validate_taskpack(directory)

    def test_legacy_validation_and_freeze_preserve_absent_graph_fields(self):
        directory, loaded = self.draft(role_routing=False)
        loaded["taskpack"].pop("semantic_authority")
        loaded["backlog"].pop("task_graph_schema_version")
        loaded["backlog"].pop("requirement_delivery")
        for item in loaded["backlog"]["items"]:
            for field in packs.TASKPACK_TASK_GRAPH_TASK_FIELDS:
                item.pop(field, None)
        self.write_json(directory / "taskpack.yaml", loaded["taskpack"])
        self.write_json(directory / "backlog.json", loaded["backlog"])
        before = (directory / "backlog.json").read_bytes()
        with patch.object(packs, "TaskGraph", side_effect=AssertionError("legacy must stay legacy")):
            packs.validate_taskpack(directory)
            packs.freeze_taskpack(directory, self.root / "frozen", expected_authoring_mode="direct_draft")
        frozen = self.root / "frozen" / "draft"
        self.assertEqual((frozen / "backlog.json").read_bytes(), before)
        frozen_files = {path.name: path.read_bytes() for path in frozen.iterdir()}
        packs.validate_taskpack(frozen)
        with self.assertRaisesRegex(packs.TaskpackValidationError, "frozen"):
            author._canonicalize_codex_taskpack_files(frozen)
        self.assertEqual({path.name: path.read_bytes() for path in frozen.iterdir()}, frozen_files)
        author._canonicalize_codex_taskpack_files(directory)
        self.assertNotIn("task_graph_schema_version", packs.load_taskpack(directory)["backlog"])
        with self.assertRaisesRegex(packs.TaskpackValidationError, "explicitly declare task_graph.v2"):
            author._verify_required_taskpack_files(directory)

    def test_explicit_v1_remains_legacy_without_delivery(self):
        directory, loaded = self.draft(role_routing=False)
        loaded["backlog"]["task_graph_schema_version"] = "task_graph.v1"
        loaded["backlog"].pop("requirement_delivery")
        self.write_json(directory / "backlog.json", loaded["backlog"])
        with patch.object(packs, "TaskGraph", side_effect=AssertionError("no v2 validation for v1")):
            packs.validate_taskpack(directory)
        self.assertNotIn("requirement_delivery", packs.load_taskpack(directory)["backlog"])

    def blueprint(self, loaded):
        declaration = loaded["taskpack"]
        tasks = copy.deepcopy(loaded["backlog"]["items"])
        for task in tasks:
            if "plans/graph.json" not in task.setdefault("input_artifacts", []):
                task["input_artifacts"].append("plans/graph.json")
            task["stop_condition"] = "Stop when the declared evidence is unavailable."
        blueprint = {
            "schema_version": "agentteam_taskpack_blueprint.v1",
            "blueprint_id": declaration["taskpack_id"],
            "source_plan": "plans/goal.md",
            "taskpack": {
                "taskpack_id": declaration["taskpack_id"],
                "goal_kind": declaration["goal_kind"], "goal": declaration["goal"],
                "overall_risk": "L2",
            },
            "approval": {
                "record_path": "plans/approval.json", "schema_path": "plans/review.schema.json",
                "required_decision": "approved", "digest_bindings": ["blueprint", "source_plan"],
            },
            "agents": [{
                "agent_id": agent["agent_id"], "role": agent["role"],
                "runtime_profile": {"adapter": "fake"},
            } for agent in loaded["agent_pool"]["agents"] if agent["role"] not in {"scheduler", "integrator"}],
            "verification": {"command": ["python3", "-m", "unittest", "discover"]},
            "policy": {"allow_merge": False, "operator_review_required": True},
            "tasks": tasks,
        }
        for field in ("task_graph_schema_version", "requirement_delivery"):
            if field in loaded["backlog"]:
                blueprint[field] = copy.deepcopy(loaded["backlog"][field])
        if "semantic_authority" in declaration:
            blueprint["semantic_authority"] = copy.deepcopy(declaration["semantic_authority"])
        self.write_json(self.repo / "plans/graph.json", blueprint)
        self.write_json(self.repo / "plans/goal.md", {"goal": declaration["goal"]})
        self.write_json(self.repo / "plans/review.schema.json", {"type": "object"})
        subprocess.run(["git", "add", "plans"], cwd=self.repo, check=True)
        return blueprint

    def test_blueprint_schema_validation_materialization_and_roundtrip(self):
        _, loaded = self.draft()
        self.declare_delivery(loaded)
        loaded["taskpack"]["semantic_authority"]["semantic_gaps"] = [{
            "gap_id": "GAP-001", "statement": "Confirm the expected behavior.",
            "status": "resolved", "resolved_by_role": "operator",
            "resolution_evidence": ["plans/approved-behavior.md"],
        }]
        blueprint = self.blueprint(loaded)
        packs._validate_taskpack_blueprint_schema(blueprint)
        packs._validate_taskpack_blueprint(blueprint, project_root=self.repo, blueprint_relative_path="plans/graph.json")
        output = self.root / "materialized"
        manifest = packs._generate_taskpack_blueprint(
            blueprint, project_root=self.repo, blueprint_relative_path="plans/graph.json",
            taskpack_dir=output, context={"blueprint_sha256": "a" * 64, "source_plan_sha256": "b" * 64},
            freeze_eligible=False, approval_diagnostics=["No approval claimed by this conversion test."],
        )
        self.assertEqual(manifest["validation_status"], "accepted")
        roundtrip = packs.load_taskpack(output)
        self.assertEqual(roundtrip["backlog"]["items"], blueprint["tasks"])
        self.assertEqual(roundtrip["backlog"]["requirement_delivery"], blueprint["requirement_delivery"])
        self.assertEqual(roundtrip["taskpack"]["semantic_authority"], blueprint["semantic_authority"])
        reconstructed = self.blueprint(roundtrip)
        self.assertEqual(reconstructed, blueprint)
        self.assertEqual(reconstructed["task_graph_schema_version"], "task_graph.v2")
        self.assertEqual(reconstructed["requirement_delivery"], blueprint["requirement_delivery"])
        self.assertEqual(self.graph(roundtrip).contract["semantic_gaps"], blueprint["semantic_authority"]["semantic_gaps"])

    def test_blueprint_rejects_invalid_version_delivery_and_task_references(self):
        _, loaded = self.draft()
        self.declare_delivery(loaded)
        blueprint = self.blueprint(loaded)
        for field, value in (("task_graph_schema_version", "task_graph.v9"), ("requirement_delivery", None)):
            invalid = copy.deepcopy(blueprint)
            invalid[field] = value
            with self.assertRaises(packs.TaskpackValidationError):
                packs._validate_taskpack_blueprint_schema(invalid)
        invalid = copy.deepcopy(blueprint)
        invalid.pop("task_graph_schema_version")
        with self.assertRaises(packs.TaskpackValidationError):
            packs._validate_taskpack_blueprint_schema(invalid)
        invalid = copy.deepcopy(blueprint)
        invalid["requirement_delivery"][0]["task_ids"] = ["UNKNOWN"]
        packs._validate_taskpack_blueprint_schema(invalid)
        with self.assertRaisesRegex(packs.TaskpackValidationError, "delivery task"):
            packs._validate_taskpack_blueprint(invalid, project_root=self.repo, blueprint_relative_path="plans/graph.json")

    def test_legacy_blueprint_materialization_does_not_add_graph_fields(self):
        _, loaded = self.draft()
        loaded["backlog"].pop("task_graph_schema_version")
        loaded["backlog"].pop("requirement_delivery")
        blueprint = self.blueprint(loaded)
        packs._validate_taskpack_blueprint_schema(blueprint)
        output = self.root / "legacy-materialized"
        packs._generate_taskpack_blueprint(
            blueprint, project_root=self.repo, blueprint_relative_path="plans/graph.json",
            taskpack_dir=output, context={"blueprint_sha256": "a" * 64, "source_plan_sha256": "b" * 64},
            freeze_eligible=False, approval_diagnostics=[],
        )
        self.assertNotIn("task_graph_schema_version", packs.load_taskpack(output)["backlog"])
        self.assertNotIn("requirement_delivery", packs.load_taskpack(output)["backlog"])

    def test_semantic_materialization_preserves_task_graph_fields(self):
        skeleton = packs.draft_deterministic_taskpack_skeleton(
            self.repo, "Implement bounded request handling.", self.root / "skeletons",
            taskpack_id="skeleton",
        )
        semantic = packs.derive_semantic_task_from_skeleton(skeleton["taskpack_dir"])
        semantic["acceptance_criteria"] = ["Verify request behavior on the retained baseline."]
        semantic["acceptance_bindings"] = [{
            "criterion": semantic["acceptance_criteria"][0], "requirement_ids": ["REQ-001"],
        }]
        result = packs.materialize_semantic_taskpack(
            skeleton["taskpack_dir"], self.root / "materialized", semantic, taskpack_id="semantic",
        )
        loaded = packs.load_taskpack(result["taskpack_dir"])
        self.assertEqual(loaded["backlog"]["task_graph_schema_version"], "task_graph.v2")
        self.assertEqual(loaded["backlog"]["requirement_delivery"], [])
        for field in packs.TASKPACK_TASK_GRAPH_TASK_FIELDS:
            if field in semantic:
                self.assertEqual(loaded["backlog"]["items"][0][field], semantic[field])

    def test_author_normalization_does_not_invent_v2_mapping_or_drop_delivery(self):
        directory, loaded = self.draft(role_routing=False)
        self.declare_delivery(loaded)
        loaded["backlog"]["items"][0]["risk_target"] = "L2"
        self.write_json(directory / "backlog.json", loaded["backlog"])
        author._canonicalize_codex_taskpack_files(directory)
        normalized = packs.load_taskpack(directory)
        self.assertEqual(normalized["backlog"], loaded["backlog"])
        with self.assertRaises(packs.TaskpackValidationError):
            packs.validate_taskpack(directory)

    def test_v2_normalizer_preserves_invalid_artifacts_dependencies_and_review_contracts(self):
        directory, loaded = self.draft(role_routing=False)
        (self.repo / "existing-directory").mkdir()
        for fields in (
            {"expected_output_artifacts": ["existing-directory/"]},
            {"input_artifacts": [packs.REPO_MAP_HANDOFF_PATH], "depends_on": ["MISSING-REPO-MAP"]},
            {
                "required_role": "reviewer", "work_type": "semantic_review",
                "write_scope": ["review/evidence.json"], "expected_output_artifacts": ["review/evidence.json"],
                "blockers": [author.INDEPENDENT_REVIEW_STRUCTURAL_BLOCKER], "backlog_status": "blocked",
                "required_deliverables": ["authored_independent_review_evidence"],
            },
            {"requirement_ids": [], "acceptance_bindings": []},
        ):
            with self.subTest(fields=fields):
                backlog = copy.deepcopy(loaded["backlog"])
                backlog["items"][0].update(fields)
                self.write_json(directory / "backlog.json", backlog)
                before = (directory / "backlog.json").read_bytes()
                author._canonicalize_codex_taskpack_files(directory)
                self.assertEqual((directory / "backlog.json").read_bytes(), before)
                with self.assertRaises(packs.TaskpackValidationError):
                    packs.validate_taskpack(directory)

    def test_v2_controller_cannot_invent_missing_mapping_bindings(self):
        directory, _ = self.draft(role_routing=False)
        before = {path.name: path.read_bytes() for path in directory.iterdir()}
        with self.assertRaisesRegex(packs.TaskpackValidationError, "explicitly authored mapping task"):
            packs.satisfy_repo_map_with_controller_handoff(directory)
        self.assertEqual({path.name: path.read_bytes() for path in directory.iterdir()}, before)

    def test_v2_target_operator_gates_do_not_require_rewriting_the_authored_graph(self):
        directory, _ = self.draft(role_routing=False)
        runtime = self.repo / "experiments/native_agentteam_runtime/m0_runtime/agentteam_runtime"
        runtime.mkdir(parents=True)
        (runtime / "__init__.py").write_text("", encoding="utf-8")
        before = (directory / "backlog.json").read_bytes()
        author._canonicalize_codex_taskpack_files(directory)
        loaded = packs.load_taskpack(directory)
        policy = loaded["taskpack"]["policy"]
        self.assertFalse(policy["allow_merge"])
        self.assertTrue(policy["operator_review_required"])
        self.assertEqual(policy["source_control_restrictions"], ["no_merge", "no_push", "no_release_activation"])
        self.assertEqual((directory / "backlog.json").read_bytes(), before)
        packs.validate_taskpack(directory)

    def test_routing_conversions_cannot_remove_or_replace_delivery_owners(self):
        directory, loaded = self.draft()
        self.declare_delivery(loaded, [loaded["backlog"]["items"][0]["task_id"]])
        self.write_json(directory / "backlog.json", loaded["backlog"])
        before = (directory / "backlog.json").read_bytes()
        for transform in (
            lambda: packs.reuse_repo_map_handoff_in_taskpack(directory),
            lambda: packs.normalize_taskpack_for_direct_risk(directory, implementation_risk_target="L1"),
            lambda: packs.satisfy_repo_map_with_controller_handoff(directory),
        ):
            with self.assertRaisesRegex(packs.TaskpackValidationError, "requirement_delivery"):
                transform()
            self.assertEqual((directory / "backlog.json").read_bytes(), before)

    def test_open_semantic_gap_still_prevents_freezing_implementation(self):
        directory, loaded = self.draft(role_routing=False)
        loaded["taskpack"]["semantic_authority"]["semantic_gaps"] = [{
            "gap_id": "GAP-001", "statement": "Expected exception behavior is unapproved.",
            "status": "open", "resolution_evidence": [],
        }]
        self.write_json(directory / "taskpack.yaml", loaded["taskpack"])
        packs.validate_taskpack(directory)
        with self.assertRaisesRegex(packs.TaskpackValidationError, "open semantic gaps"):
            packs.freeze_taskpack(directory, self.root / "frozen", expected_authoring_mode="direct_draft")


if __name__ == "__main__":
    unittest.main()
