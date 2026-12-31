from dataclasses import replace
import json
from pathlib import Path
import sys
import tempfile
import unittest

import modelmm as core

from . import engine, lifecycle, reference, service
from .workflows import screening_ledger, tool_registry


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path, self.artifacts = self.root / "ledger.sqlite", self.root / "artifacts"
        self.lab = lifecycle.example_lab(self.artifacts / "checkpoints")
        self.use()

    def use(self, **changes):
        self.registry = tool_registry(self.artifacts, lab=replace(self.lab, **changes))
        self.ledger = screening_ledger(self.artifacts)

    def advance(self, run, until=None):
        """Approve each waiting step until the named one is waiting or the run ends."""
        while True:
            nodes = {item["node"]: item for item in engine.drain(self.path, run, self.registry)["nodes"]}
            waiting = next((name for name, item in nodes.items() if item["status"] == "await_review"), None)
            if waiting is None or waiting == until:
                return nodes
            self.approve(run, nodes, waiting)

    def approve(self, run, nodes, name):
        engine.review(self.path, run, name, True, "Checked", expected=nodes[name]["request_digest"])

    def start(self, until=None, project=lifecycle.PROJECT):
        run = engine.create(self.path, lifecycle.GRAPH, {"project": project}, self.registry)
        return run, self.advance(run, until)

    def error(self, run, node):
        return next(item["meta"]["error"] for item in engine.snapshot(self.path, run)["events"]
                    if item["node"] == node and item["event"] == "failed")

    def report(self):
        return self.ledger.report(lifecycle.PROJECT)

    def test_full_run_matches_the_governed_runtime(self):
        _, nodes = self.start()
        self.assertEqual(nodes["release-trained"]["status"], "succeeded")
        self.assertEqual({nodes[name]["status"] for name in ("sealed-existing", "release-existing")}, {"skipped"})
        old = reference.run(self.root / "old")
        with service.session(old["db"]) as db:
            history = {row["kind"]: json.loads(row["result"]) for row in service.report(db)["history"]}
        self.assertEqual(nodes["train"]["result"]["candidate"], history["train"]["candidate"])
        for step, kind, key in (("develop", "development", "evidence"), ("sealed-trained", "sealed", "result")):
            for field in ("quality", "retention", "critical_failures"):
                self.assertEqual(nodes[step]["result"][key][field], history[kind][field])
        report = self.report()
        self.assertEqual((report["resources"]["spent"], report["resources"]["training_slots"]), (7, 0))
        self.assertEqual([item["kind"] for item in report["attempts"]], ["train", "development", "sealed"])
        release, = self.artifacts.glob("release-*.json")
        self.assertFalse(json.loads(release.read_text(encoding="utf-8"))["deployed"])

    def test_sufficient_checkpoint_skips_training(self):
        _, nodes = self.start(project="screen-sufficient")
        self.assertEqual(nodes["release-existing"]["status"], "succeeded")
        self.assertEqual({nodes[name]["status"] for name in ("check-data", "train", "develop", "sealed-trained")},
                         {"skipped"})

    def test_one_sealed_evaluation_per_project_even_after_failure(self):
        def broken(_request):
            raise OSError("sealed service down")

        self.use(sealed=broken)
        run, nodes = self.start()
        self.assertEqual((nodes["sealed-trained"]["status"], nodes["release-trained"]["status"]),
                         ("failed", "skipped"))
        spec = self.report()["scenario"]
        with self.assertRaisesRegex(ValueError, "Only the budget"):
            self.ledger.configure(lifecycle.PROJECT, {**spec, "min_gain": 0.0}, "lab", "Relax gate")
        self.ledger.set_budget(lifecycle.PROJECT, 40, "lab", "More budget", expected_revision=1)
        with self.assertRaises(lifecycle.screening.AlreadyUsed):
            self.ledger.attempt(lifecycle.PROJECT, 2, 1, "other-key", "sealed", {})
        spent = self.report()["resources"]["spent"]
        self.assertEqual(spent, 7)

    def test_sealed_data_stays_with_its_evaluator(self):
        requests = []

        def sealed(request):
            requests.append(request)
            return self.lab.sealed(request)

        self.use(sealed=sealed)
        run, _ = self.start()
        self.assertEqual(set(requests[0]), {"action", "baseline", "candidate"})
        state = json.dumps([engine.snapshot(self.path, run), self.report()])
        self.assertNotIn("sealed-billing", state)
        self.assertNotIn("sealed workspace", state)

    def test_contaminated_or_overlapping_sealed_data_is_not_eligible(self):
        self.use(sealed=lambda request: {**self.lab.sealed(request), "independent": False})
        _, nodes = self.start()
        self.assertFalse(nodes["sealed-trained"]["result"]["eligible"])
        self.assertEqual(nodes["release-trained"]["status"], "skipped")

    def test_sealed_families_cannot_reuse_development(self):
        self.use(sealed=lambda request: {**self.lab.sealed(request),
                                         "families": self.report()["scenario"]["families"]})
        _, nodes = self.start()
        self.assertEqual(nodes["sealed-trained"]["status"], "failed")

    def test_forgetting_blocks_sealed_and_changes_the_next_recipe(self):
        def damaging(request):
            wrong = [{**row, "target": "billing"} for row in request["rows"]]
            return self.lab.train({**request, "rows": wrong})

        self.use(train=damaging)
        _, nodes = self.start()
        result = nodes["develop"]["result"]
        self.assertFalse(result["passed"])
        self.assertIn("retention", result["diagnosis"]["failed_gates"])
        self.assertTrue(result["diagnosis"]["forgotten"])
        self.assertEqual(nodes["sealed-trained"]["status"], "skipped")
        self.ledger.configure(lifecycle.PROJECT, {**self.report()["scenario"], "training_slots": 2}, "lab", "Retry")
        _, nodes = self.start(until="train")
        self.assertIn("gentler", nodes["recommend"]["result"]["reason"])
        self.assertEqual(nodes["recommend"]["result"]["recipe"], {"epochs": 12, "rate": 0.16})

    def test_no_slot_or_changed_data_or_budget_stops_training(self):
        calls = []

        def train(request):
            calls.append(request)
            return self.lab.train(request)

        self.use(train=train)
        run, nodes = self.start(until="train")
        self.approve(run, nodes, "train")
        self.ledger.set_budget(lifecycle.PROJECT, 2, "lab", "Withdrawn", expected_revision=1)
        self.advance(run)
        self.assertEqual(self.error(run, "train"), "BudgetWithdrawn")
        self.ledger.configure(lifecycle.PROJECT, {**self.report()["scenario"], "budget": 24}, "lab", "Restored")
        data = self.lab.data()
        self.use(train=train, data=lambda: data)
        run, nodes = self.start(until="train")
        self.approve(run, nodes, "train")
        data["train"].pop()
        self.advance(run)
        self.assertEqual(self.error(run, "train"), "ValueError")
        self.assertEqual((calls, self.report()["resources"]["training_slots"]), ([], 1))

    def test_flawed_data_stops_before_training(self):
        data = self.lab.data()
        data["train"] = [row for row in data["train"] if row["behavior"] != "crash"]
        self.use(data=lambda: data)
        _, nodes = self.start()
        self.assertFalse(nodes["check-data"]["result"]["ready"])
        self.assertEqual({nodes[name]["status"] for name in ("recommend", "train")}, {"skipped"})

    def test_recipe_recommendations(self):
        def attempt(recipe, **extra):
            return {"kind": "train", "dataset": "d", "recipe": recipe, **extra}

        recipes = lifecycle.RECIPES
        self.assertEqual(lifecycle.recommend([], recipes, "d")[0], recipes[0])
        self.assertEqual(lifecycle.recommend([attempt(recipes[0])], recipes, "new")[0], recipes[0])
        weak = [attempt(recipes[0], failed_gates=["quality"])]
        self.assertEqual(lifecycle.recommend(weak, recipes, "d")[0]["epochs"], 48)
        self.assertIsNone(lifecycle.recommend([attempt(item) for item in recipes], recipes, "d")[0])

    def test_command_adapter(self):
        echo = lifecycle.command([sys.executable, "-c", "import json,sys;d=json.load(sys.stdin);"
                                  "print(json.dumps({'candidate':d['key']}))"])
        self.assertEqual(echo({"key": "abc"}), {"candidate": "abc"})
        with self.assertRaises(Exception):
            lifecycle.command([sys.executable, "-c", "raise SystemExit(1)"])({})
        self.assertEqual(core.fingerprint(lifecycle.GRAPH), core.fingerprint(json.loads(json.dumps(lifecycle.GRAPH))))


if __name__ == "__main__":
    unittest.main()
