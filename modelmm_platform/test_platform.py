import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import modelmm as core
from demo import configuration

from . import service
from .example import run
from .providers import ProviderError, validate_advice
from .web import render


class PlatformTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.path = self.directory / "decision.sqlite"
        self.spec = configuration("test")
        self.spec["training_slots"] = 1

    def configure(self, candidate=False):
        if candidate:
            self.spec["candidate"] = "existing-candidate"
        with service.session(self.path) as db:
            return service.configure(db, self.spec, "operator", "Configure test")

    def execute_next(self):
        plan = service.plan(self.path)
        with service.session(self.path) as db:
            service.review(db, plan["action"], True, "reviewer", "Reviewed")
        return service.advance(self.path)

    def test_full_demo_uses_supervisor_and_persists_release_review(self):
        result = run(self.directory / "full")
        with service.session(result["db"]) as db:
            report = service.report(db)
            with self.assertRaisesRegex(ValueError, "already recorded"):
                service.release_review(db, "reviewer", "retain", "Duplicate")
        self.assertEqual(report["release_review"]["decision"], "accept")
        self.assertEqual(report["training_slots_reserved"], 1)
        self.assertEqual(report["budget_reserved"], 7)
        self.assertEqual(len([event for event in report["events"] if event["event"] == "tool_started"]), 5)
        trace = next(event["artifact"] for event in report["events"] if event["event"] == "deliberation")
        self.assertTrue({"data", "training", "evaluation", "resources", "critic"} <=
                        {item["agent"] for item in trace["findings"]})

    def test_training_stops_for_missing_attestations(self):
        revision = self.configure()
        self.execute_next()
        step = self.execute_next()
        self.assertEqual(step["next"]["status"], "evidence_requested")
        self.assertEqual(step["execution"]["state"], "done")
        with service.session(self.path) as db:
            for check in ("rights", "leakage", "recipe"):
                service.attest(db, "reviewer", check, True, f"proof/{check}", expected_revision=revision)
        self.assertEqual(service.plan(self.path)["kind"], "train")

    def test_lower_budget_invalidates_approval_and_holds(self):
        self.configure()
        plan = service.plan(self.path)
        with service.session(self.path) as db:
            service.review(db, plan["action"], True, "reviewer", "Reviewed before change")
            self.spec["budget"] = 0
            service.configure(db, self.spec, "operator", "Budget removed")
        self.assertEqual(service.advance(self.path)["execution"]["status"], "blocked")
        with service.session(self.path) as db:
            self.assertEqual(core.actions(db)[0]["state"], "stale")
            self.assertEqual(service.report(db)["budget_reserved"], 0)

    def test_evidence_withdrawal_invalidates_a_proposal(self):
        revision = self.configure(candidate=True)
        with service.session(self.path) as db:
            service.attest(db, "reviewer", "oracle", True, "reference", expected_revision=revision)
        proposal = service.plan(self.path)
        with service.session(self.path) as db:
            service.attest(db, "reviewer", "oracle", False, "wrong oracle", expected_revision=revision)
            with self.assertRaisesRegex(ValueError, "current pending"):
                service.review(db, proposal["action"], True, "reviewer", "Old proposal")
        self.assertEqual(service.plan(self.path)["status"], "evidence_requested")

    def test_old_cli_proposal_cannot_execute_through_governed_runner(self):
        self.configure()
        with service.session(self.path) as db:
            action = core.propose(db)
            core.review(db, action["action"], True, "Legacy approval")
        with self.assertRaisesRegex(ValueError, "multi-agent proposal"):
            service.advance(self.path)

    def test_provider_is_bounded_and_cannot_approve(self):
        self.configure()

        class Provider:
            calls = []

            def advise(self, role, remit, facts):
                self.calls.append((role, facts))
                return {"decision": "hold" if role == "resources" else "support", "note": "Test response"}

        provider = Provider()
        result = service.plan(self.path, provider)
        self.assertEqual(result["status"], "evidence_requested")
        self.assertTrue(any(item["agent"] == "resources" and item["source"] == "llm"
                            for item in result["findings"]))
        for _, facts in provider.calls:
            serialized = json.dumps(facts)
            self.assertNotIn("baseline", serialized)
            self.assertNotIn("command", serialized)
            self.assertNotIn("core-train", serialized)
        with service.session(self.path) as db:
            self.assertEqual(core.actions(db), [])
        with self.assertRaises(ProviderError):
            validate_advice({"decision": "approve", "note": "Not allowed"})

    def test_snapshot_rechecked_after_parallel_agent_work(self):
        self.configure()

        def revise(_facts, _provider):
            with service.session(self.path) as db:
                self.spec["budget"] = 0
                service.configure(db, self.spec, "operator", "Change underway")
            return []

        with patch("modelmm_platform.service.deliberate", side_effect=revise):
            self.assertEqual(service.plan(self.path)["status"], "scenario_changed")
        with service.session(self.path) as db:
            self.assertEqual(core.actions(db), [])

    def test_no_plain_html_in_evidence(self):
        revision = self.configure(candidate=True)
        with service.session(self.path) as db:
            service.attest(db, "operator", "oracle", True, "<script>alert(1)</script>", expected_revision=revision)
            page = render(service.report(db))
        self.assertNotIn("<script>", page)
        self.assertIn("&lt;script&gt;", page)

    def test_sealed_review_requires_verified_holdout_and_gates(self):
        revision = self.configure(candidate=True)
        with service.session(self.path) as db:
            service.attest(db, "operator", "oracle", True, "oracle review", expected_revision=revision)
        step = self.execute_next()
        self.assertEqual(step["next"]["status"], "evidence_requested")
        with service.session(self.path) as db:
            service.attest(db, "operator", "holdout", True, "separate families", expected_revision=revision)
            service.attest(db, "operator", "gates", True, "threshold decision", expected_revision=revision)
        self.assertEqual(service.plan(self.path)["kind"], "sealed")
