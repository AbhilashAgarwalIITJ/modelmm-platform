import json
from pathlib import Path
import tempfile
import unittest

import modelmm as core

from . import service
from .benchmark import run as benchmark
from .reference import load_artifact, run


class ReferenceTests(unittest.TestCase):
    def test_cpu_training_creates_distinct_model_and_passes_evaluation(self):
        with tempfile.TemporaryDirectory() as directory:
            output = run(directory)
            self.assertEqual(output["next"]["status"], "eligible_for_release_review")
            db_path = output["db"]
            with service.session(db_path) as db:
                report = service.report(db)
                self.assertIsNone(report["release_review"])
                trained = next(row for row in report["history"] if row["kind"] == "train")
                sealed = next(row for row in report["history"] if row["kind"] == "sealed")
                candidate = json.loads(trained["result"])["candidate"]
                metrics = json.loads(sealed["result"])
                self.assertNotEqual(report["baseline"], candidate)
                self.assertGreaterEqual(metrics["quality"]["lower"], 0.1)
                self.assertTrue(all(metrics["gates"].values()))
                artifacts = Path(output["artifacts"])
                self.assertNotEqual(load_artifact(artifacts, report["baseline"]),
                                    load_artifact(artifacts, candidate))

    def test_benchmark_grades_side_effects_in_six_cases(self):
        with tempfile.TemporaryDirectory() as directory:
            results = benchmark(directory)
            self.assertEqual(results["total"], 6)
            self.assertEqual(results["passed"], 6)

    def test_platform_approval_cannot_be_executed_by_legacy_cli(self):
        with tempfile.TemporaryDirectory() as directory:
            output = run(directory, interactive=True)
            with service.session(output["db"]) as db:
                service.review(db, output["next"]["action"], True, "reviewer", "Verified local tool")
            with self.assertRaisesRegex(ValueError, "governed platform worker"):
                core.execute(output["db"])
