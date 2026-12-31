from concurrent.futures import ThreadPoolExecutor
from importlib.util import find_spec
import json
from pathlib import Path
import tempfile
from threading import Barrier, Event, Thread
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from http.server import ThreadingHTTPServer

from . import engine
from .knowledge import Document, SqliteKnowledge
from .telemetry import trace
from .workbench import Runtime, handler
from .workflows import DEFAULTS, TEMPLATES, tool_registry


class EngineTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "ledger.sqlite"
        self.registry = tool_registry(self.root / "artifacts")

    def create(self, name, parameters=None):
        return engine.create(self.path, TEMPLATES[name], parameters or DEFAULTS[name], self.registry)

    def test_knowledge_sources_and_abstention(self):
        result = engine.drain(self.path, self.create("knowledge"), self.registry)["nodes"][-1]
        self.assertEqual(result["result"]["sources"], ["P-01", "P-02"])
        run = self.create("knowledge", {"question": "heliosphere"})
        self.assertEqual(engine.drain(self.path, run, self.registry)["nodes"][-1]["status"], "skipped")

    def test_namespace_isolation_and_replacement(self):
        db = SqliteKnowledge(self.root / "evidence.sqlite")
        db.replace("a", [Document("a", "access is restricted", ("b",))])
        db.replace("b", [Document("b", "other access policy")])
        self.assertEqual([item.id for item in db.search("a", "access")], ["a"])
        db.replace("a", [])
        self.assertEqual(db.search("a", "access"), [])
        self.assertEqual([item.id for item in db.search("b", "access")], ["b"])

    def test_rejected_write_has_no_artifact(self):
        run = self.create("review")
        report = engine.drain(self.path, run, self.registry)
        export = report["nodes"][-1]
        self.assertEqual(export["status"], "await_review")
        self.assertIn("Mutable default", export["request_preview"]["findings"][0]["detail"])
        with self.assertRaisesRegex(ValueError, "stale"):
            engine.review(self.path, run, "export", True, "Approval", expected="incorrect")
        engine.review(self.path, run, "export", False, "Declined", expected=export["request_digest"])
        self.assertIsNone(engine.step(self.path, run, self.registry))
        self.assertEqual(list((self.root / "artifacts").glob("review-*.json")), [])

    def test_resume_after_review_and_only_one_write_under_concurrency(self):
        run = self.create("review")
        report = engine.drain(self.path, run, self.registry)
        export = report["nodes"][-1]
        engine.review(self.path, run, "export", True, "Reviewed", expected=export["request_digest"])
        fresh_registry = tool_registry(self.root / "artifacts")
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(lambda _: engine.step(self.path, run, fresh_registry), range(2)))
        self.assertEqual(sum(result is not None for result in outcomes), 1)
        final = engine.snapshot(self.path, run)
        self.assertEqual(final["nodes"][-1]["status"], "succeeded")
        artifact = self.root / "artifacts" / final["nodes"][-1]["result"]["artifact"]
        self.assertTrue(artifact.is_file())
        self.assertEqual(len(list(artifact.parent.glob("review-*.json"))), 1)

    def test_parallel_reads_and_join(self):
        run = self.create("review")
        rendezvous = Barrier(2)
        for name in ("style", "structure"):
            original = self.registry[name]

            def worker(args, request, tool=original):
                rendezvous.wait(timeout=5)
                return tool.handler(args, request)

            self.registry[name] = engine.Tool("1", original.arguments, original.returns, worker)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: engine.step(self.path, run, self.registry), range(2)))
        self.assertEqual({step["node"] for step in results}, {"style", "structure"})
        self.assertEqual(engine.step(self.path, run, self.registry)["node"], "summarize")

    def test_cancellation_waits_for_inflight_and_blocks_descendants(self):
        began, resume = Event(), Event()
        original = self.registry["retrieve"]

        def wait(args, request):
            began.set()
            self.assertTrue(resume.wait(5))
            return original.handler(args, request)

        self.registry["retrieve"] = engine.Tool("1", original.arguments, original.returns, wait)
        run = self.create("knowledge")
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(engine.step, self.path, run, self.registry)
            self.assertTrue(began.wait(5))
            try:
                engine.cancel(self.path, run)
            finally:
                resume.set()
            self.assertEqual(future.result(timeout=10)["status"], "succeeded")
        self.assertEqual(engine.snapshot(self.path, run)["nodes"][-1]["status"], "cancelled")

    def test_known_retry_and_unknown_no_retry(self):
        calls = []

        def flaky(_args, request):
            calls.append(request.key)
            if len(calls) == 1:
                raise engine.Retryable()
            return {"ok": True}

        graph = {"name": "one", "inputs": {}, "nodes": [{"id": "only", "tool": "flaky", "args": {}}]}
        registry = {"flaky": engine.Tool("1", {}, {"ok": "boolean"}, flaky, attempts=2)}
        run = engine.create(self.path, graph, {}, registry)
        self.assertEqual(engine.step(self.path, run, registry)["status"], "pending")
        self.assertEqual(engine.step(self.path, run, registry)["status"], "succeeded")
        self.assertEqual(calls[0], calls[1])
        run = engine.create(self.path, graph, {}, registry)
        with engine.database(self.path) as db:
            self.assertIsNotNone(engine.claim(db, run, registry))
        self.assertIsNone(engine.step(self.path, run, registry))
        engine.reconcile(self.path, run, "only", "Worker confirmed stopped")
        self.assertIsNone(engine.step(self.path, run, registry))

    def test_contract_drift_and_invalid_graph(self):
        run = self.create("knowledge")
        old = self.registry["answer"]
        self.registry["answer"] = engine.Tool("2", old.arguments, old.returns, old.handler)
        with self.assertRaisesRegex(ValueError, "changed"):
            engine.step(self.path, run, self.registry)
        graph = {"name": "bad", "inputs": {},
                 "nodes": [{"id": "one", "tool": "answer", "args": {"documents": {"$ref": "one.documents"}}}]}
        with self.assertRaisesRegex(ValueError, "dependency"):
            engine.create(self.path, graph, {}, self.registry)

    def test_trace_excludes_input_and_review_content(self):
        run = self.create("knowledge", {"question": "dataset access unique_private_token"})
        report = engine.drain(self.path, run, self.registry)
        telemetry = trace(report)
        encoded = json.dumps(telemetry)
        self.assertNotIn("unique_private_token", encoded)
        spans = telemetry["resourceSpans"][0]["scopeSpans"][0]["spans"]
        self.assertEqual(len(spans), 3)
        self.assertEqual(spans[1]["parentSpanId"], spans[0]["spanId"])

    @unittest.skipUnless(find_spec("mcp"), "Optional MCP extra is not installed")
    def test_mcp_client_server_as_workflow_tool(self):
        from .mcp_adapter import registered_tool
        with self.assertRaises(ValueError):
            registered_tool(self.root / "policy.sqlite", allowlisted="different_tool")
        self.registry["retrieve"] = registered_tool(self.root / "policy.sqlite")
        report = engine.drain(self.path, self.create("knowledge"), self.registry)
        self.assertEqual(report["nodes"][-1]["result"]["sources"], ["P-01", "P-02"])

    def test_http_permissions_create_resume_and_approve(self):
        runtime = Runtime(self.root / "api")
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler(runtime, "operator-x", "reader-x"))
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_port}/api/v1/"

        def call(path, token, data=None):
            headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}
            payload = json.dumps(data).encode() if data is not None else None
            with urlopen(Request(url + path, data=payload, headers=headers), timeout=5) as response:
                return json.load(response)

        listing = call("templates", "reader-x")
        self.assertEqual(set(listing["lessons"]), {"knowledge", "review"})
        with self.assertRaises(HTTPError) as error:
            call("runs", "reader-x", {"template": "review", "input": DEFAULTS["review"]})
        self.assertEqual(error.exception.code, 403)
        with self.assertRaises(HTTPError) as error:
            call("templates", "wrong")
        self.assertEqual(error.exception.code, 401)
        run = call("runs", "operator-x", {"template": "review", "input": DEFAULTS["review"]})["run"]
        target = "runs/" + run
        for _ in range(4):
            report = call(target + "/step", "operator-x", {})
        export = report["nodes"][-1]
        self.assertEqual(export["status"], "await_review")
        call(target + "/review", "operator-x", {"node": "export", "approve": True,
                                             "reason": "Checked", "digest": export["request_digest"]})
        call(target + "/step", "operator-x", {})
        self.assertEqual(call(target, "reader-x")["nodes"][-1]["status"], "succeeded")
        self.assertIn("resourceSpans", call(target + "/trace", "reader-x"))
