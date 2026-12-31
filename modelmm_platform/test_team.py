import json
from pathlib import Path
import tempfile
import unittest

from . import engine
from .agent import AgentTool, Limits
from .models import Call, Reply, Model
from .team import Board, Specialist, decide
from .agent_example import TEAM_GRAPH, TEAM_INPUT
from .workflows import tool_registry


class Script:
    def __init__(self, *turns):
        self.turns = list(turns)
    def complete(self, messages, tools, max_output, timeout):
        system = messages[0]["content"] + messages[1]["content"]
        for key, calls in self.turns:
            if key in system and not any(key in str(m) for m in messages if m["role"] == "assistant"):
                pass
        # Decide by which specialist prompt this is and how far along.
        made = [c["function"]["name"] for m in messages for c in m.get("tool_calls", ())]
        for marker, steps in self.turns:
            if marker in system:
                index = len(made)
                turn = steps[min(index, len(steps) - 1)]
                return Reply(tuple(turn), 10, 5)
        return Reply((Call("finish", {"answer": "n/a", "sources": [], "answered": False}),), 10, 5)


def model(script):
    return Model("m", "1", script, 50000)


class TeamTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "ledger.sqlite"

    def tool(self, name):
        return AgentTool(engine.Tool("1", {"q": "text"}, {"v": "text"},
                                     lambda a, _r: {"v": f"{name}:{a['q']}"}), f"{name} tool")

    def board(self, script, *specialists, **kw):
        registry = {"alpha": self.tool("alpha"), "beta": self.tool("beta")}
        return Board((model(script),), registry, specialists, Limits(steps=4), **kw)

    def test_router_selects_by_trigger_and_always(self):
        board = self.board(Script(), Specialist("a", "", ("alpha",), ("budget",)),
                           Specialist("b", "", ("beta",), always=True))
        self.assertEqual([s.name for s in board.select("what is the budget")], ["b", "a"])
        self.assertEqual([s.name for s in board.select("unrelated")], ["b"])
        self.assertEqual({s.name for s in board.select("x")}, {"b"})

    def test_parallel_specialists_agree(self):
        answer = lambda who: [[Call("alpha", {"q": "x"})], [Call("finish", {"answer": who, "sources": ["E1"], "answered": True})]]
        script = Script(("a specialist", answer("a-ans")), ("b specialist", answer("b-ans")))
        board = self.board(script, Specialist("a", "a specialist", ("alpha",), always=True),
                           Specialist("b", "b specialist", ("alpha",), always=True))
        result = board.investigate("question", engine.Request("r", "n", "k", 1))
        self.assertEqual(result["confidence"], "agreed")
        self.assertEqual(sorted(result["answered"]), ["a", "b"])
        self.assertFalse(result["disagreement"])
        self.assertEqual(result["usage"]["input_tokens"], 40)

    def test_disagreement_is_preserved(self):
        script = Script(
            ("a specialist", [[Call("alpha", {"q": "x"})], [Call("finish", {"answer": "found", "sources": ["E1"], "answered": True})]]),
            ("b specialist", [[Call("finish", {"answer": "cannot", "sources": [], "answered": False})]]))
        board = self.board(script, Specialist("a", "a specialist", ("alpha",), always=True),
                           Specialist("b", "b specialist", ("beta",), always=True))
        result = board.investigate("q", engine.Request("r", "n", "k", 1))
        self.assertTrue(result["disagreement"])
        self.assertEqual(result["confidence"], "contested")
        self.assertEqual((result["answered"], result["dissenting"]), (["a"], ["b"]))
        self.assertIn("Review the dissent", result["verdict"])

    def test_no_answer_verdict(self):
        result = decide([Specialist("a", "", ("x",))],
                        {"a": {"status": "abstained", "answer": "no", "sources": [], "evidence": [],
                               "usage": {"input_tokens": 1, "output_tokens": 1, "cost_microusd": 0}}})
        self.assertEqual(result["confidence"], "none")

    def test_specialist_cannot_use_tools_outside_its_subset(self):
        board = self.board(Script(), Specialist("a", "", ("alpha",)))
        agent = board.agent_for(board.specialists[0])
        self.assertEqual(set(agent.tools), {"alpha"})
        with self.assertRaisesRegex(ValueError, "unregistered tool"):
            self.board(Script(), Specialist("a", "", ("missing",)))

    def test_team_workflow_records_after_investigation(self):
        registry = tool_registry(self.root / "a")
        run = engine.create(self.path, TEAM_GRAPH, TEAM_INPUT, registry)
        nodes = {item["node"]: item for item in engine.drain(self.path, run, registry)["nodes"]}
        result = nodes["investigate"]["result"]
        self.assertIn("budget", result["question_specialists"])
        self.assertIn("policy", result["question_specialists"])
        self.assertTrue(result["reports"])
        self.assertEqual(nodes["record"]["status"], "await_review")
        engine.review(self.path, run, "record", True, "Reviewed", expected=nodes["record"]["request_digest"])
        engine.drain(self.path, run, registry)
        self.assertEqual(len(list((self.root / "a").glob("team-*.json"))), 1)


if __name__ == "__main__":
    unittest.main()
