import copy
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import modelmm as core

from . import engine, screening, screening_example
from .telemetry import trace
from .workbench import Runtime, handler
from .workflows import DEFAULTS, TEMPLATES, screening_ledger, tool_registry


def rows(families, passes, *, count=10, baseline=5):
    return [{"id": f"{family}-{index}", "family": family, "category": family.split("-")[0],
             "baseline": str(int(index < baseline)), "candidate": str(int(index < passes))}
            for family in families for index in range(count)]


class ScreeningTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path, self.artifacts = self.root / "ledger.sqlite", self.root / "artifacts"
        self.requests = []
        self.use(None)

    def use(self, evaluator):
        """Register an evaluator that records each request it receives."""
        inner = evaluator or screening_example.evaluator(self.artifacts / "checkpoints")

        def recorded(request):
            self.requests.append(request)
            return inner(request)

        self.registry = tool_registry(self.artifacts, evaluator=recorded)
        self.ledger = screening_ledger(self.artifacts)

    def start(self, project):
        run = engine.create(self.path, screening.GRAPH, {"project": project}, self.registry)
        return run, self.drain(run)

    def drain(self, run):
        return {item["node"]: item for item in engine.drain(self.path, run, self.registry)["nodes"]}

    def approve(self, run, nodes, name):
        engine.review(self.path, run, name, True, "Reviewed scope and cost",
                      expected=nodes[name]["request_digest"])

    def error(self, run, node):
        return next(item["meta"]["error"] for item in reversed(engine.snapshot(self.path, run)["events"])
                    if item["node"] == node and item["event"] == "failed")

    def records(self):
        return [json.loads(path.read_text(encoding="utf-8"))
                for path in self.artifacts.glob("screening-*.json")]

    def spent(self, project="screen-gap"):
        return self.ledger.report(project)["resources"]["spent"]

    def withdraw(self, budget, project="screen-gap"):
        self.ledger.set_budget(project, budget, "lab", "Budget revised after approval",
                               expected_revision=self.ledger.report(project)["revision"])

    def scenario(self, project="synthetic", **changes):
        families = [f"{category}-{index}" for category in ("core", "edge") for index in range(5)]
        spec = {"baseline": "base", "checkpoints": [{"name": "one", "id": "ckpt-1"},
                                                     {"name": "two", "id": "ckpt-2"}],
                "families": families, "budget": 9, "training_slots": 1, "costs": {"checkpoint": 1, "train": 3},
                "min_families": 5, "min_gain": 0.1, "max_retention_drop": 0.02, "max_latency_ratio": 1.1,
                "target_quality": 0.9, "weights": {}, **changes}
        self.ledger.configure(project, spec, "lab", "Synthetic scenario")
        return spec

    def outcomes(self, passes, **changes):
        """Return an adapter with a fixed number of passing tasks per checkpoint."""
        def evaluate(request):
            return {"baseline": request["baseline"], "candidate": request["candidate"],
                    "quality": rows(request["families"], passes[request["candidate"]]),
                    "retention": {"general": rows(request["families"], 5)},
                    "new_critical_failures": 0, "p95_latency_ratio": 1.0, **changes}
        return evaluate

    def decision(self, passes, scenario=None, **changes):
        self.use(self.outcomes(passes, **changes))
        self.projects = getattr(self, "projects", 0) + 1  # Spending accumulates within a project.
        project = f"synthetic-{self.projects}"
        self.scenario(project, **(scenario or {}))
        run, nodes = self.start(project)
        self.approve(run, nodes, "compare")
        nodes = self.drain(run)
        self.assertEqual(nodes["compare"]["status"], "succeeded")
        return nodes["decide"]["result"]["decision"], nodes

    def test_existing_checkpoint_is_sufficient(self):
        run, nodes = self.start("screen-sufficient")
        self.assertEqual(nodes["compare"]["status"], "await_review")
        self.assertEqual((self.requests, self.spent("screen-sufficient")), ([], 0))
        self.approve(run, nodes, "compare")
        nodes = self.drain(run)
        broad = nodes["compare"]["result"]["evidence"][1]
        self.assertEqual(broad["name"], "broad")
        self.assertEqual(nodes["decide"]["result"]["decision"]["checkpoint"], broad["candidate"])
        self.assertEqual(nodes["propose-training"]["status"], "skipped")
        self.assertEqual(nodes["shortlist"]["status"], "await_review")
        self.assertEqual(self.records(), [])
        self.approve(run, nodes, "shortlist")
        self.assertEqual(self.drain(run)["shortlist"]["status"], "succeeded")
        record, = self.records()
        self.assertEqual(record["action"], "reuse_checkpoint")
        self.assertFalse(record["sealed_evaluation_used"])
        self.assertEqual(self.spent("screen-sufficient"), 2)

    def test_measured_gap_proposes_but_does_not_start_training(self):
        run, nodes = self.start("screen-gap")
        self.approve(run, nodes, "compare")
        nodes = self.drain(run)
        narrow, forgetful = nodes["compare"]["result"]["evidence"]
        self.assertTrue(narrow["passed"])
        self.assertEqual(forgetful["candidate_quality"], 1)
        self.assertFalse(forgetful["gates"]["retention"] or forgetful["gates"]["critical"])
        self.assertEqual(nodes["shortlist"]["status"], "skipped")
        self.approve(run, nodes, "propose-training")
        self.assertEqual(self.drain(run)["propose-training"]["status"], "succeeded")
        record, = self.records()
        self.assertAlmostEqual(record["decision"]["gap"], 0.9 - narrow["candidate_quality"])
        self.assertIn("forgetful failed critical, retention", record["decision"]["reason"])
        self.assertEqual(record["resources"]["training_cost"], 3)
        self.assertEqual(record["resources"]["remaining"], 22)
        self.assertFalse(record["training_started"])
        self.assertEqual(self.spent(), 2)

    def test_all_checkpoints_use_the_same_development_families_only(self):
        run, nodes = self.start("screen-gap")
        self.approve(run, nodes, "compare")
        nodes = self.drain(run)
        self.approve(run, nodes, "propose-training")
        self.drain(run)
        families = self.ledger.report("screen-gap")["scenario"]["families"]
        self.assertEqual([request["families"] for request in self.requests], [families, families])
        self.assertTrue(all(name.startswith("development-") for name in families))
        self.assertEqual({request["action"] for request in self.requests}, {"development"})
        sealed = {row["family"] for row in screening_example.reference.corpus(("sealed",))["sealed"]}
        state = json.dumps([engine.snapshot(self.path, run), self.requests, self.records(),
                            self.ledger.report("screen-gap")])
        self.assertFalse([name for name in sealed if name in state])
        with self.assertRaisesRegex(ValueError, "exactly these fields"):
            self.scenario(sealed=["core-sealed-1"])
        with self.assertRaises(ValueError):
            self.scenario(families={"development": families, "sealed": sorted(sealed)})

    def test_stale_approval_runs_no_inference(self):
        run, nodes = self.start("screen-gap")
        self.approve(run, nodes, "compare")
        self.withdraw(20)
        nodes = self.drain(run)
        self.assertEqual(nodes["compare"]["status"], "failed")
        self.assertEqual(self.error(run, "compare"), "StaleApproval")
        self.assertEqual(nodes["decide"]["status"], "skipped")
        self.assertEqual((self.requests, self.spent(), self.records()), ([], 0, []))
        run, nodes = self.start("screen-gap")
        with self.assertRaisesRegex(ValueError, "stale"):
            engine.review(self.path, run, "compare", True, "Old digest", expected="0" * 64)

    def test_budget_withdrawn_after_approval_runs_no_inference(self):
        run, nodes = self.start("screen-gap")
        self.approve(run, nodes, "compare")
        self.withdraw(0)
        self.drain(run)
        self.assertEqual(self.error(run, "compare"), "BudgetWithdrawn")
        self.assertEqual((self.requests, self.spent()), ([], 0))
        _, nodes = self.start("screen-gap")
        self.assertEqual(nodes["compare"]["status"], "skipped")

    def test_training_proposal_rechecks_revision_and_budget(self):
        for budget, error in ((20, "StaleApproval"), (4, "BudgetWithdrawn")):
            run, nodes = self.start("screen-gap")
            self.approve(run, nodes, "compare")
            nodes = self.drain(run)
            self.approve(run, nodes, "propose-training")
            self.withdraw(budget)
            self.assertEqual(self.drain(run)["propose-training"]["status"], "failed")
            self.assertEqual(self.error(run, "propose-training"), error)
        self.assertEqual(self.records(), [])

    def test_failed_development_tool_consumes_budget_and_proposes_nothing(self):
        def broken(_request):
            raise OSError("adapter unavailable")

        self.use(broken)
        run, nodes = self.start("screen-gap")
        self.approve(run, nodes, "compare")
        nodes = self.drain(run)
        self.assertEqual(nodes["compare"]["status"], "failed")
        self.assertEqual({nodes[name]["status"] for name in ("decide", "shortlist", "propose-training")},
                         {"skipped"})
        self.assertEqual((len(self.requests), self.spent(), self.records()), (1, 2, []))

    def test_failed_development_gates_exclude_every_checkpoint(self):
        for changes, gate in (({"new_critical_failures": 1}, "critical"), ({"p95_latency_ratio": 2.0}, "latency")):
            decision, nodes = self.decision({"ckpt-1": 10, "ckpt-2": 10}, **changes)
            self.assertEqual((decision["action"], decision["checkpoint"]), ("propose_training", ""))
            self.assertEqual(decision["best_eligible_quality"], 0.5)
            self.assertIn(f"one failed {gate}", decision["reason"])
            self.assertEqual(nodes["shortlist"]["status"], "skipped")

    def test_evidence_and_resources_can_stop_a_training_proposal(self):
        weak = {"ckpt-1": 6, "ckpt-2": 6}
        for passes, scenario, action, note in (
                (weak, {"min_families": 6}, "collect_evidence", "fewer than 6"),
                (weak, {"target_quality": 0.5}, "retain_baseline", "already scores"),
                (weak, {"target_quality": 0.65}, "hold", "below the minimum useful gain"),
                (weak, {"budget": 4}, "hold", "training needs 3"),
                (weak, {"training_slots": 0}, "hold", "0 slots")):
            with self.subTest(note):
                decision, nodes = self.decision(passes, scenario)
                self.assertEqual(decision["action"], action)
                self.assertIn(note, decision["reason"])
                self.assertEqual({nodes[name]["status"] for name in ("shortlist", "propose-training")}, {"skipped"})

    def test_weighted_selection_prefers_best_eligible_checkpoint(self):
        decision, nodes = self.decision({"ckpt-1": 9, "ckpt-2": 10}, {"weights": {"core": 3, "edge": 1}})
        self.assertEqual(decision["checkpoint"], "ckpt-2")
        for item in nodes["compare"]["result"]["evidence"]:
            self.assertAlmostEqual(item["quality"]["delta"], item["candidate_quality"] - item["baseline_quality"])

    def test_mismatched_or_incomplete_comparisons_are_rejected(self):
        base = self.outcomes({"ckpt-1": 9, "ckpt-2": 9})

        def drifting(request):
            result = base(request)
            if request["candidate"] == "ckpt-2":
                result["quality"] = rows(request["families"], 9, baseline=4)
            return result

        def partial(request):
            return {**base(request), "quality": rows(request["families"][:-1], 9)}

        def partial_retention(request):
            return {**base(request), "retention": {"general": rows(request["families"][:-1], 5)}}

        for evaluator in (drifting, partial, partial_retention):
            self.use(evaluator)
            self.scenario()
            run, nodes = self.start("synthetic")
            self.approve(run, nodes, "compare")
            self.assertEqual(self.drain(run)["compare"]["status"], "failed")

    def test_scenario_validation_and_persistent_projects(self):
        spec = self.scenario()
        for changes in ({"checkpoints": []}, {"checkpoints": [{"name": "same", "id": "base"}]},
                        {"budget": True}, {"budget": -1}, {"target_quality": float("nan")},
                        {"families": ["a", "a"]}, {"costs": {"checkpoint": 1}}, {"weights": {"core": 0}}):
            with self.subTest(changes), self.assertRaises(ValueError):
                self.ledger.configure("bad", {**copy.deepcopy(spec), **changes}, "lab", "Invalid")
        with self.assertRaises(LookupError):
            self.ledger.report("bad")
        self.withdraw(1)
        self.use(None)
        self.assertEqual(self.ledger.report("screen-gap")["scenario"]["budget"], 1)
        with self.assertRaisesRegex(ValueError, "changed"):
            self.ledger.set_budget("screen-gap", 9, "lab", "Old view", expected_revision=1)

    def test_shortlisted_checkpoint_enters_governed_runtime_at_development(self):
        from demo import configuration
        from . import service
        decision, _ = self.decision({"ckpt-1": 6, "ckpt-2": 10})
        spec = {**configuration("handoff"), "training_slots": 1, "candidate": decision["checkpoint"]}
        with service.session(self.root / "platform.sqlite") as db:
            revision = service.configure(db, spec, "lab", "Shortlisted checkpoint")
            service.attest(db, "lab", "oracle", True, "Synthetic oracle", expected_revision=revision)
        self.assertEqual(service.plan(self.root / "platform.sqlite")["kind"], "development")

    def test_trace_excludes_evidence(self):
        run, nodes = self.start("screen-gap")
        self.approve(run, nodes, "compare")
        self.drain(run)
        encoded = json.dumps(trace(engine.snapshot(self.path, run)))
        self.assertNotIn("Reviewed scope", encoded)
        self.assertNotIn("development-billing", encoded)

    def test_workbench_api_budget_control_and_roles(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler(Runtime(self.root / "api"), "operator-x", "reader-x"))
        Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        def call(path, token, data=None):
            payload = json.dumps(data).encode() if data is not None else None
            with urlopen(Request(f"http://127.0.0.1:{server.server_port}/api/v1/{path}", data=payload, headers={
                    "Authorization": "Bearer " + token, "Content-Type": "application/json"}), timeout=5) as response:
                return json.load(response)

        change = {"budget": 0, "reason": "Withdrawn", "revision": 1}
        for token, path, data, code in (("reader-x", "projects/screen-gap/budget", change, 403),
                                        ("operator-x", "projects/unknown", None, 404),
                                        ("operator-x", "projects/screen-gap/budget", {**change, "revision": 9}, 400)):
            with self.assertRaises(HTTPError) as error:
                call(path, token, data)
            self.assertEqual(error.exception.code, code)
        run = call("runs", "operator-x", {"template": "screen-gap", "input": DEFAULTS["screen-gap"]})["run"]
        for _ in range(2):
            report = call(f"runs/{run}/step", "operator-x", {})
        call(f"runs/{run}/review", "operator-x", {"node": "compare", "approve": True, "reason": "Checked",
                                                  "digest": report["nodes"][1]["request_digest"]})
        self.assertEqual(call("projects/screen-gap/budget", "operator-x", change)["resources"]["remaining"], 0)
        report = call(f"runs/{run}/step", "operator-x", {})
        self.assertEqual(report["nodes"][1]["status"], "failed")
        self.assertEqual(call("projects/screen-gap", "reader-x")["resources"]["spent"], 0)

    def test_both_exercises_share_one_graph(self):
        self.assertIs(TEMPLATES["screen-gap"], TEMPLATES["screen-sufficient"])
        self.assertEqual(core.fingerprint(TEMPLATES["screen-gap"]), core.fingerprint(screening.GRAPH))


if __name__ == "__main__":
    unittest.main()
