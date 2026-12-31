"""Project advisor: an agent that combines policy text with live screening state.

The bundled models are rule-based stand-ins, not language models. They read the
same messages and return the same tool calls as a real backend, which keeps the
loop, routing and failure handling runnable offline.
"""
import json
import re

from .agent import Agent, AgentTool
from .artifacts import publish
from .engine import Tool
from .models import Call, Model, Reply, estimate_tokens
from .memory import Memory, compress
from .providers import ProviderError


class StandIn:
    def complete(self, messages, tools, max_output, timeout):
        question = next(item["content"] for item in messages if item["role"] == "user")
        called = [call["function"]["name"] for item in messages for call in item.get("tool_calls", ())]
        found = {}
        for item in messages:
            if item["role"] == "tool":
                data = json.loads(item["content"])
                if "evidence" in data:
                    found[data["evidence"]] = data["result"]
        call = self.choose(question, called, found)
        return Reply((call,), estimate_tokens(messages, tools), estimate_tokens(call.arguments))

    @staticmethod
    def choose(question, called, found):
        project = re.search(r"\bscreen-[a-z-]+", question)
        if project and "inspect_project" not in called:
            return Call("inspect_project", {"project": project[0]})
        if "recall_memory" not in called and re.search(r"earlier|before|last time|previous|decide", question, re.I):
            return Call("recall_memory", {"query": question})
        if "search_policy" not in called and re.search(r"access|polic|review|sealed|request", question, re.I):
            return Call("search_policy", {"question": question})
        notes, sources = [], []
        for identity, result in found.items():
            if "remaining" in result:
                enough = result["remaining"] >= result["training_cost"] and result["training_slots"] > 0
                notes.append(f"{result['project']} has {result['remaining']} units and {result['training_slots']} "
                             f"training slots left. One training run costs {result['training_cost']} units, so the "
                             f"budget {'covers' if enough else 'does not cover'} it.")
                sources.append(identity)
            elif result.get("found"):
                notes.append(" ".join(item["text"] for item in result["documents"]))
                sources.append(identity)
            elif result.get("notes"):
                notes.append(result["context"])
                sources.append(identity)
        return Call("finish", {"answer": " ".join(notes) or "The available tools returned no relevant evidence.",
                               "sources": sources, "answered": bool(sources)})


class Outage:
    def complete(self, messages, tools, max_output, timeout):
        raise ProviderError("Simulated outage")


STAND_INS = (Model("stand-in-small", "1", StandIn(), 16000, quality=1, input_price=100, output_price=400),
             Model("stand-in-large", "1", StandIn(), 64000, quality=2, input_price=1000, output_price=4000))


def ref(name):
    return {"$ref": name}


INPUT = {"question": "Can screen-gap afford a training run, how do I request dataset access, and what did we decide earlier about onboarding?",
         "token_budget": 12000, "simulate_outage": False}
GRAPH = {
    "name": "project-advisor",
    "inputs": {"question": "text", "token_budget": "integer", "simulate_outage": "boolean"},
    "nodes": [
        {"id": "investigate", "tool": "agent_investigate", "args": {
            "question": ref("input.question"), "token_budget": ref("input.token_budget"),
            "simulate_outage": ref("input.simulate_outage")}},
        {"id": "save-answer", "tool": "agent_save", "after": ["investigate"], "when": ref("investigate.answered"),
         "args": {"question": ref("input.question"), "answer": ref("investigate.answer"),
                  "evidence": ref("investigate.evidence")}},
    ],
}


def advisor(ledger, retrieve, memory, namespace="advisor", models=None):
    """Build the advisor. Its tools expose budget facts only, never family names or artifacts."""
    def inspect(args, _request):
        report = ledger.report(args["project"])
        budget = report["resources"]
        return {"project": args["project"], "revision": report["revision"],
                **{key: budget[key] for key in ("budget", "remaining", "training_cost", "training_slots")}}

    def recall(args, _request):
        packed = compress(memory.recall(namespace, args["query"], limit=5))
        return {"context": packed["context"], "sources": packed["sources"], "notes": packed["notes"]}

    return Agent(models or STAND_INS, {
        "search_policy": AgentTool(retrieve, "Search the policy documents for access, review and data rules."),
        "recall_memory": AgentTool(Tool("1", {"query": "text"}, {
            "context": "text", "sources": "array", "notes": "integer"}, recall),
            "Recall earlier notes saved for this workspace."),
        "inspect_project": AgentTool(Tool("1", {"project": "text"}, {
            "project": "text", "revision": "integer", "budget": "integer", "remaining": "integer",
            "training_cost": "integer", "training_slots": "integer"}, inspect),
            "Read the current budget of a checkpoint screening project by name."),
    })


def tools(directory, agent):
    def investigate(args, request):
        models = agent.models
        if args["simulate_outage"]:
            # Fault drill: the preferred model fails, so the run must fall back or stop.
            first = min(models, key=lambda item: item.cost(1000, 1000))
            broken = Model(*first.identity()[:2], Outage(), *first.identity()[2:])
            drill = Agent([broken if item is first else item for item in models], agent.tools, agent.limits,
                          agent.prefer)
            return drill.run(args["question"], request, token_budget=args["token_budget"])
        return agent.run(args["question"], request, token_budget=args["token_budget"])

    def save(args, request):
        return {"artifact": publish(directory, f"answer-{request.key}.json", args)}

    return {
        "agent_investigate": Tool(agent.version, GRAPH["inputs"], {
            "status": "text", "answered": "boolean", "answer": "text", "sources": "array", "evidence": "array",
            "steps": "array", "usage": "object"}, investigate),
        "agent_save": Tool("1", {"question": "text", "answer": "text", "evidence": "array"},
                           {"artifact": "text"}, save, effect="write"),
    }
