"""Small, interchangeable reference workflows and registered application tools."""
import ast
from pathlib import Path

from . import agent_example, dataset, lifecycle, screening, screening_example
from .artifacts import publish
from .engine import Tool
from .knowledge import Document, Knowledge, SqliteKnowledge

KNOWLEDGE_DOCS = (
    Document("P-01", "For dataset access, request read-only access with a named owner and purpose.", ("P-02",)),
    Document("P-02", "Access reviews expire after 30 days. Record reviewer, scope and dataset identifier."),
    Document("P-03", "Sealed evaluation families must be isolated from training and development inputs."),
)
DEFAULTS = {"knowledge": {"question": "How do I request dataset access?"},
            "review": {"source": "def total(items=[]):\n    return sum(items)\n"},
            **{name: {"project": name} for name in screening_example.PROJECTS},
            "agent": agent_example.INPUT, "dataset": {"dataset": "tickets-flawed"},
            "finetune": {"project": lifecycle.PROJECT},
            "team": agent_example.TEAM_INPUT}
def ref(name):
    return {"$ref": name}

TEMPLATES = {
    "knowledge": {
        "name": "knowledge", "inputs": {"question": "text"},
        "nodes": [
            {"id": "retrieve", "tool": "retrieve", "args": {"question": ref("input.question")}},
            {"id": "answer", "tool": "answer", "after": ["retrieve"], "when": ref("retrieve.found"),
             "args": {"documents": ref("retrieve.documents")}},
        ],
    },
    "review": {
        "name": "review", "inputs": {"source": "text"},
        "nodes": [
            {"id": "structure", "tool": "structure", "args": {"source": ref("input.source")}},
            {"id": "style", "tool": "style", "args": {"source": ref("input.source")}},
            {"id": "summarize", "tool": "summary", "after": ["structure", "style"],
             "args": {"syntax": ref("structure.findings"), "style": ref("style.findings")}},
            {"id": "export", "tool": "save", "after": ["summarize"], "when": ref("summarize.has_findings"),
             "args": {"findings": ref("summarize.findings")}},
        ],
    },
    # Both exercises run one graph. Their evidence selects a different branch.
    **dict.fromkeys(screening_example.PROJECTS, screening.GRAPH),
    "agent": agent_example.GRAPH,
    "dataset": dataset.GRAPH,
    "finetune": lifecycle.GRAPH,
    "team": agent_example.TEAM_GRAPH,
}


def screening_ledger(root):
    return screening.Ledger(Path(root) / "screening.sqlite")


def tool_registry(root, knowledge: Knowledge | None = None, evaluator=None, evaluator_version="1",
                  models=None, datasets=None, dataset_version="1", lab=None):
    directory = Path(root)
    directory.mkdir(parents=True, exist_ok=True)
    if knowledge is None:
        knowledge = SqliteKnowledge(directory / "knowledge.sqlite")
        knowledge.replace("example", KNOWLEDGE_DOCS)

    from .memory import Memory
    memory = Memory(directory / "memory.sqlite")
    if not memory.recall("advisor", "onboarding", limit=1):
        memory.write("advisor", "semantic", "Earlier onboarding decision: screening runs before any training is proposed.", ["onboarding"])
    ledger = screening_ledger(directory)
    checkpoints = directory / "checkpoints"
    screening_example.seed(ledger, checkpoints)
    lifecycle.seed(ledger, checkpoints)
    evaluator = evaluator or screening_example.evaluator(checkpoints)

    def retrieve(args, _request):
        docs = knowledge.search("example", args["question"])
        return {"documents": [{"id": doc.id, "text": doc.text} for doc in docs], "found": bool(docs)}

    def answer(args, _request):
        documents = args["documents"]
        # Extractive answering is intentional. Every sentence is grounded and no
        # retrieved text can change orchestration, call a tool, or grant permission.
        return {"answer": " ".join(f'{doc["text"]} [{doc["id"]}]' for doc in documents),
                "sources": [doc["id"] for doc in documents]}

    def structure(args, _request):
        source = args["source"]
        if len(source) > 16000:
            raise ValueError("Code example too large")
        try:
            tree = ast.parse(source)
        except SyntaxError as exc:
            return {"findings": [{"line": exc.lineno or 1, "kind": "syntax", "detail": "Python syntax error"}]}
        findings = []
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if any(isinstance(value, (ast.List, ast.Dict, ast.Set))
                       for value in node.args.defaults + node.args.kw_defaults):
                    findings.append({"line": node.lineno, "kind": "maintainability",
                                     "detail": "Mutable default value is shared between calls"})
        return {"findings": findings}

    def style(args, _request):
        return {"findings": [{"line": index, "kind": "readability", "detail": "Line exceeds 100 characters"}
                             for index, line in enumerate(args["source"].splitlines(), 1) if len(line) > 100]}

    def summary(args, _request):
        findings = sorted(args["syntax"] + args["style"], key=lambda item: (item["line"], item["kind"]))
        return {"findings": findings, "has_findings": bool(findings)}

    def save(args, request):
        return {"artifact": publish(directory, f"review-{request.key}.json", args)}

    lookup = Tool("1", {"question": "text"}, {"documents": "array", "found": "boolean"}, retrieve)
    return {
        "retrieve": lookup,
        "answer": Tool("1", {"documents": "array"}, {"answer": "text", "sources": "array"}, answer),
        "structure": Tool("1", {"source": "text"}, {"findings": "array"}, structure),
        "style": Tool("1", {"source": "text"}, {"findings": "array"}, style),
        "summary": Tool("1", {"syntax": "array", "style": "array"},
                        {"findings": "array", "has_findings": "boolean"}, summary),
        "save": Tool("1", {"findings": "array"}, {"artifact": "text"}, save, effect="write"),
        **screening.tools(directory, ledger, evaluator, evaluator_version),
        **lifecycle.tools(directory, ledger, evaluator, lab or lifecycle.example_lab(checkpoints), evaluator_version),
        **agent_example.tools(directory, agent_example.advisor(ledger, lookup, memory, models=models)),
        **agent_example.team_tools(directory, agent_example.board(ledger, lookup, memory, models)),
        **dataset.tools(directory, datasets or dataset.example, dataset_version),
    }
