"""Local checkpointed workflow engine with typed tools and reviewed effects."""
from contextlib import contextmanager
from dataclasses import dataclass
import json
import re
import sqlite3
import time
from typing import Callable
from uuid import uuid4

from modelmm import encode, fingerprint, require

IDENT = re.compile(r"[a-z][a-z0-9_-]{0,63}\Z")
TERMINAL = {"succeeded", "failed", "rejected", "skipped", "cancelled"}
LIMIT = 131072
TYPES = {"text": str, "integer": int, "boolean": bool, "object": dict, "array": list}


def checked(value, schema):
    require(isinstance(value, dict) and value.keys() == schema.keys(), "Unexpected or missing fields")
    for key, kind in schema.items():
        require(kind in TYPES and type(value[key]) is TYPES[kind], f"Invalid field: {key}")
    require(len(encode(value).encode()) <= LIMIT, "Payload too large")
    return value


class Retryable(RuntimeError):
    """Known failure with no committed effect. Only read tools can auto-retry."""


@dataclass(frozen=True)
class Request:
    run: str
    node: str
    key: str
    attempt: int


@dataclass(frozen=True)
class Tool:
    version: str
    arguments: dict[str, str]
    returns: dict[str, str]
    handler: Callable[[dict, Request], dict]
    effect: str = "read"
    attempts: int = 1

    def __post_init__(self):
        require(self.effect in {"read", "write"} and 1 <= self.attempts <= 3, "Invalid tool policy")
        require(self.effect == "read" or self.attempts == 1, "Write tools cannot automatically retry")


class Graph:
    def __init__(self, spec, registry):
        require(isinstance(spec, dict) and set(spec) == {"name", "inputs", "nodes"}, "Invalid workflow")
        self.name = spec["name"]
        require(isinstance(self.name, str) and IDENT.fullmatch(self.name), "Invalid workflow name")
        require(isinstance(spec["inputs"], dict) and set(spec["inputs"].values()) <= TYPES.keys(),
                "Invalid input schema")
        require(isinstance(spec["nodes"], list) and 0 < len(spec["nodes"]) <= 64, "Invalid graph size")
        require(len(encode(spec).encode()) <= LIMIT, "Workflow manifest is too large")
        self.inputs = spec["inputs"]
        self.nodes = {}
        versions = {}
        for node in spec["nodes"]:
            require(set(node) >= {"id", "tool", "args"} and
                    set(node) <= {"id", "tool", "args", "after", "when", "review"}, "Unknown node fields")
            name, tool_name = node["id"], node["tool"]
            require(isinstance(name, str) and IDENT.fullmatch(name) and name != "input" and name not in self.nodes,
                    "Duplicate or invalid node name")
            require(tool_name in registry, f"Unregistered tool: {tool_name}")
            tool = registry[tool_name]
            require(type(node.get("review", False)) is bool, "Review must be boolean")
            deps = node.get("after", [])
            require(isinstance(deps, list) and set(deps) <= self.nodes.keys(), "Dependencies must precede the node")
            require(isinstance(node["args"], dict) and node["args"].keys() == tool.arguments.keys(),
                    "Tool arguments must match its schema")
            for key, value in node["args"].items():
                self.check_binding(value, tool.arguments[key], deps, registry)
            if "when" in node:
                self.check_binding(node["when"], "boolean", deps, registry)
            self.nodes[name] = node
            versions[tool_name] = [tool.version, tool.effect, tool.attempts, tool.arguments, tool.returns]
        self.digest = fingerprint([spec, versions])

    def check_binding(self, value, kind, deps, registry):
        if isinstance(value, dict) and "$ref" in value:
            require(set(value) == {"$ref"} and isinstance(value["$ref"], str), "Invalid reference")
            source, sep, key = value["$ref"].partition(".")
            require(bool(sep) and (source == "input" or source in deps), "Reference undeclared dependency")
            schema = self.inputs if source == "input" else registry[self.nodes[source]["tool"]].returns
            require(schema.get(key) == kind, "Reference type does not match tool schema")
        else:
            checked({"value": value}, {"value": kind})


@contextmanager
def database(path):
    db = sqlite3.connect(path, timeout=15)
    db.row_factory = sqlite3.Row
    try:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS workflow_runs(
          id TEXT PRIMARY KEY, graph TEXT NOT NULL, digest TEXT NOT NULL, input TEXT NOT NULL,
          cancelled INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS workflow_nodes(
          run TEXT NOT NULL, node TEXT NOT NULL, status TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
          request TEXT, result TEXT, claim TEXT, PRIMARY KEY(run,node));
        CREATE TABLE IF NOT EXISTS workflow_events(
          sequence INTEGER PRIMARY KEY, run TEXT NOT NULL, time_ns INTEGER NOT NULL,
          node TEXT, event TEXT NOT NULL, actor TEXT NOT NULL, meta TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS workflow_event_run ON workflow_events(run,sequence);
        """)
        db.execute("BEGIN IMMEDIATE")
        try:
            yield db
        except BaseException:
            db.rollback()
            raise
        else:
            db.commit()
    finally:
        db.close()


def event(db, run, name, *, node=None, actor="engine", **meta):
    db.execute("INSERT INTO workflow_events(run,time_ns,node,event,actor,meta) VALUES (?,?,?,?,?,?)",
               (run, time.time_ns(), node, name, actor, encode(meta)))


def create(path, spec, parameters, registry, actor="operator"):
    graph = Graph(spec, registry)
    checked(parameters, graph.inputs)
    run = uuid4().hex
    with database(path) as db:
        db.execute("INSERT INTO workflow_runs(id,graph,digest,input) VALUES (?,?,?,?)",
                   (run, encode(spec), graph.digest, encode(parameters)))
        db.executemany("INSERT INTO workflow_nodes(run,node,status) VALUES (?,?,'pending')",
                       [(run, node) for node in graph.nodes])
        event(db, run, "created", actor=actor, workflow=graph.name)
    return run


def load(db, run):
    row = db.execute("SELECT * FROM workflow_runs WHERE id=?", (run,)).fetchone()
    if row is None:
        raise LookupError("Unknown run")
    states = {item["node"]: dict(item) for item in db.execute(
        "SELECT * FROM workflow_nodes WHERE run=? ORDER BY rowid", (run,))}
    return row, states


def bind(value, parameters, states):
    if not isinstance(value, dict) or "$ref" not in value:
        return value
    source, key = value["$ref"].split(".", 1)
    return parameters[key] if source == "input" else json.loads(states[source]["result"])[key]


def update(db, run, node, state, **metadata):
    db.execute("UPDATE workflow_nodes SET status=? WHERE run=? AND node=?", (state, run, node))
    event(db, run, state, node=node, **metadata)


def claim(db, run, registry):
    row, states = load(db, run)
    if row["cancelled"]:
        return None
    spec, parameters = json.loads(row["graph"]), json.loads(row["input"])
    graph = Graph(spec, registry)
    require(graph.digest == row["digest"], "Workflow or registered tool contract changed")
    for name, step in graph.nodes.items():
        state = states[name]
        if state["status"] not in {"pending", "approved"}:
            continue
        dependencies = [states[key]["status"] for key in step.get("after", [])]
        if any(status in {"failed", "rejected", "skipped", "cancelled"} for status in dependencies):
            state["status"] = "skipped"
            update(db, run, name, "skipped", reason="dependency")
            continue
        if any(status != "succeeded" for status in dependencies):
            continue
        if not bind(step.get("when", True), parameters, states):
            state["status"] = "skipped"
            update(db, run, name, "skipped", reason="condition")
            continue
        tool = registry[step["tool"]]
        arguments = checked({key: bind(value, parameters, states) for key, value in step["args"].items()},
                            tool.arguments)
        digest = fingerprint([row["digest"], run, name, step["tool"], arguments])
        if tool.effect == "write" or step.get("review", False):
            if state["status"] == "pending":
                db.execute("UPDATE workflow_nodes SET request=? WHERE run=? AND node=?", (digest, run, name))
                update(db, run, name, "await_review", tool=step["tool"], request_digest=digest)
                continue
            require(digest == state["request"], "Tool request changed after approval")
        token, attempt = uuid4().hex, state["attempts"] + 1
        db.execute("UPDATE workflow_nodes SET attempts=?,claim=?,request=? WHERE run=? AND node=?",
                   (attempt, token, digest, run, name))
        update(db, run, name, "running", tool=step["tool"], attempt=attempt)
        return name, token, tool, arguments, Request(run, name, digest, attempt)
    return None


def step(path, run, registry):
    with database(path) as db:
        work = claim(db, run, registry)
    if work is None:
        return None
    name, token, tool, arguments, request = work
    started = time.monotonic_ns()
    result = None
    error = None
    try:
        result = checked(tool.handler(arguments, request), tool.returns)
        status = "succeeded"
    except Retryable:
        status = "pending" if tool.effect == "read" and request.attempt < tool.attempts else "failed"
        error = "retryable"
    except Exception as exc:
        status, error = "failed", type(exc).__name__
    with database(path) as db:
        row, states = load(db, run)
        require(states[name]["claim"] == token and states[name]["status"] == "running",
                "Claim was reconciled. Inspect the external outcome.")
        db.execute("UPDATE workflow_nodes SET result=?,claim=NULL WHERE run=? AND node=?",
                   (encode(result) if result is not None else None, run, name))
        if row["cancelled"] and status == "pending":
            status = "cancelled"
        update(db, run, name, status, attempt=request.attempt, error=error,
               elapsed_ms=round((time.monotonic_ns() - started) / 1e6, 3))
    return {"node": name, "status": status}


def review(path, run, node, approve, reason, actor="reviewer", *, expected):
    require(type(approve) is bool and isinstance(reason, str) and 0 < len(reason.strip()) <= 2000,
            "A review decision and reason are required")
    with database(path) as db:
        row, states = load(db, run)
        state = states.get(node)
        require(not row["cancelled"] and state and state["status"] == "await_review"
                and expected and state["request"] == expected, "Review is stale or request digest is incorrect")
        update(db, run, node, "approved" if approve else "rejected",
               actor=actor, reason=reason, request_digest=expected)


def cancel(path, run, actor="operator"):
    with database(path) as db:
        row, states = load(db, run)
        if row["cancelled"] or all(state["status"] in TERMINAL for state in states.values()):
            return
        db.execute("UPDATE workflow_runs SET cancelled=1 WHERE id=?", (run,))
        for name, state in states.items():
            if state["status"] not in TERMINAL | {"running"}:
                update(db, run, name, "cancelled", actor=actor)
        event(db, run, "cancellation_requested", actor=actor)


def reconcile(path, run, node, reason, actor="operator"):
    require(isinstance(reason, str) and 0 < len(reason.strip()) <= 2000, "A reconciliation reason is required")
    with database(path) as db:
        _, states = load(db, run)
        require(node in states and states[node]["status"] == "running", "Node has no in-flight claim")
        db.execute("UPDATE workflow_nodes SET claim=NULL WHERE run=? AND node=?", (run, node))
        update(db, run, node, "failed", actor=actor, reason=reason, error="unknown_outcome")


def snapshot(path, run, registry=None):
    with database(path) as db:
        row, states = load(db, run)
        spec, parameters = json.loads(row["graph"]), json.loads(row["input"])
        events = [{**dict(item), "meta": json.loads(item["meta"])} for item in db.execute(
            "SELECT sequence,time_ns,node,event,actor,meta FROM workflow_events WHERE run=? ORDER BY sequence", (run,))]
    nodes = []
    if registry is not None:
        require(Graph(spec, registry).digest == row["digest"], "Workflow or registered tool contract changed")
    for config in spec["nodes"]:
        item = states[config["id"]]
        request_preview = None
        if registry is not None and item["status"] in {"await_review", "approved"}:
            request_preview = {key: bind(value, parameters, states) for key, value in config["args"].items()}
        nodes.append({"node": config["id"], "tool": config["tool"], "after": config.get("after", []),
                      "status": item["status"], "attempts": item["attempts"], "request_digest": item["request"],
                      "request_preview": request_preview,
                      "result": json.loads(item["result"]) if item["result"] else None})
    return {"run": run, "workflow": spec["name"], "cancelled": bool(row["cancelled"]),
            "nodes": nodes, "events": events}


def drain(path, run, registry, *, limit=192):
    for _ in range(limit):
        if step(path, run, registry) is None:
            return snapshot(path, run, registry)
    return snapshot(path, run, registry)
