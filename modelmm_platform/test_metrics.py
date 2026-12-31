import io
import json
import unittest
from pathlib import Path
import tempfile

from . import engine, metrics
from .workflows import DEFAULTS, TEMPLATES, tool_registry


class MetricsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "ledger.sqlite"
        self.registry = tool_registry(self.root / "a")

    def snapshot(self, template):
        run = engine.create(self.path, TEMPLATES[template], DEFAULTS[template], self.registry)
        return engine.drain(self.path, run, self.registry)

    def test_aggregate_counts_outcomes_and_latency(self):
        snapshots = [self.snapshot("knowledge"), self.snapshot("agent")]
        result = metrics.aggregate(snapshots)
        self.assertEqual(result["runs"], 2)
        self.assertGreaterEqual(result["nodes"].get("succeeded", 0), 2)
        self.assertGreater(result["latency_ms"]["count"], 0)
        self.assertIn("p90", result["latency_ms"])
        self.assertIn("retrieve", result["tools"])
        self.assertEqual(result["tools"]["retrieve"]["succeeded"], 1)

    def test_agent_cost_totals(self):
        usage = metrics.agent_cost([self.snapshot("agent")])
        self.assertGreater(usage["model_requests"], 0)
        self.assertGreater(usage["input_tokens"], 0)

    def test_report_includes_traces_without_payloads(self):
        snap = self.snapshot("knowledge")
        report = metrics.report([snap])
        text = json.dumps(report)
        self.assertEqual(len(report["traces"]), 1)
        self.assertNotIn("How do I request", text)

    def test_percentiles_edges(self):
        self.assertEqual(metrics.percentiles([]), {"count": 0})
        one = metrics.percentiles([5.0])
        self.assertEqual((one["p50"], one["max"]), (5.0, 5.0))

    def test_log_is_json_lines_and_redacted(self):
        stream = io.StringIO()
        log = metrics.Log(stream, clock=lambda: 1.5)
        record = log.info("tool_done", node="save", contact="a@b.com")
        line = json.loads(stream.getvalue().strip())
        self.assertEqual(line["event"], "tool_done")
        self.assertEqual(line["level"], "info")
        self.assertEqual(line["contact"], "[email]")
        self.assertEqual(line["time"], 1.5)
        self.assertNotIn("a@b.com", stream.getvalue())


if __name__ == "__main__":
    unittest.main()
