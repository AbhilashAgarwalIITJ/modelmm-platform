import copy
import tempfile
import unittest
from pathlib import Path

import modelmm
from demo import configuration, fixtures, run


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "project.sqlite"
        self.spec = configuration("test")
        with modelmm.database(self.path) as db:
            modelmm.configure(db, self.spec, "Test project")

    def test_demo_ends_at_release_review(self):
        output = Path(self.tmp.name) / "demo"
        run(output, "routing")
        with modelmm.database(output / "modelmm.sqlite") as db:
            self.assertEqual(modelmm.next_step(db)["status"], "eligible_for_release_review")
            self.assertEqual(modelmm.inspect(db)["budget_reserved"], 7)
        self.assertIn("Sealed", (output / "dashboard.html").read_text().title())

    def test_unapproved_action_does_not_run(self):
        with modelmm.database(self.path) as db:
            modelmm.propose(db)
        self.assertEqual(modelmm.execute(self.path)["status"], "await_review")

    def test_stale_approval(self):
        with modelmm.database(self.path) as db:
            action = modelmm.propose(db)["action"]
            modelmm.review(db, action, True, "Approved")
            changed = copy.deepcopy(self.spec)
            changed["budget"] = 0
            modelmm.configure(db, changed, "Reduced budget")
        self.assertEqual(modelmm.execute(self.path)["status"], "blocked")
        with modelmm.database(self.path) as db:
            self.assertEqual(modelmm.actions(db)[0]["state"], "stale")

    def test_family_overlap(self):
        with modelmm.database(self.path) as db:
            changed = copy.deepcopy(self.spec)
            changed["families"]["sealed"].append(changed["families"]["train"][0])
            with self.assertRaisesRegex(ValueError, "exactly once"):
                modelmm.configure(db, changed, "Overlapping family")

    def test_wrong_partition_is_rejected(self):
        names = self.spec["families"]["development"]
        with self.assertRaisesRegex(ValueError, "outside"):
            modelmm.paired(fixtures(names, True), set(self.spec["families"]["sealed"]), 4, {})

    def test_underpowered_family_count_blocks_sealed_gate(self):
        names = self.spec["families"]["sealed"]
        request = {"candidate": "candidate", "baseline": self.spec["baseline"],
                   "quality": fixtures(names[:1], True),
                   "retention": {"general": fixtures(names[:1], False)},
                   "new_critical_failures": 0, "p95_latency_ratio": 1}
        self.spec["weights"] = {}
        self.assertFalse(modelmm.evaluate(request, "sealed", self.spec, "candidate")["passed"])

    def test_failed_tool_reserves_resources(self):
        import sys
        self.spec["tools"]["generate"]["command"] = [sys.executable, "-c", "raise SystemExit(1)"]
        with modelmm.database(self.path) as db:
            modelmm.configure(db, self.spec, "Broken adapter")
            action = modelmm.propose(db)["action"]
            modelmm.review(db, action, True, "Test failure")
        self.assertEqual(modelmm.execute(self.path)["state"], "failed")
        with modelmm.database(self.path) as db:
            modelmm.configure(db, self.spec, "Retry after checking adapter")
            self.assertEqual(modelmm.inspect(db)["budget_reserved"], 1)

    def test_rejection_blocks_repeat_proposals(self):
        with modelmm.database(self.path) as db:
            action = modelmm.propose(db)["action"]
            modelmm.review(db, action, False, "Missing rights")
            self.assertEqual(modelmm.propose(db)["status"], "blocked")


if __name__ == "__main__":
    unittest.main()
