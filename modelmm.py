"""Local, human-governed orchestration for model improvement."""
import argparse
from contextlib import contextmanager
import hashlib
import html
import json
import math
from pathlib import Path
import random
import sqlite3
import subprocess
import sys


def encode(value):
    return json.dumps(value, sort_keys=True, allow_nan=False)


def fingerprint(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


@contextmanager
def database(path):
    with sqlite3.connect(path, timeout=10, isolation_level=None) as db:
        db.row_factory = sqlite3.Row
        db.executescript("""
          CREATE TABLE IF NOT EXISTS revisions(
            id INTEGER PRIMARY KEY, spec TEXT NOT NULL, reason TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS actions(
            id INTEGER PRIMARY KEY, revision INTEGER NOT NULL, kind TEXT NOT NULL,
            signature TEXT NOT NULL, cost INTEGER NOT NULL, state TEXT NOT NULL,
            rationale TEXT NOT NULL, result TEXT);
        """)
        db.execute("BEGIN IMMEDIATE")
        yield db
        db.commit()


def current(db):
    row = db.execute("SELECT * FROM revisions ORDER BY id DESC LIMIT 1").fetchone()
    require(row is not None, "Initialize a project with configure first")
    return row["id"], json.loads(row["spec"])


def actions(db):
    return [dict(row) for row in db.execute("SELECT * FROM actions ORDER BY id")]


def configure(db, spec, reason):
    require(type(spec["budget"]) is int and spec["budget"] >= 0, "Use a nonnegative integer budget")
    require(isinstance(spec["baseline"], str) and spec["baseline"], "Provide a baseline identifier")
    require(type(spec["min_families"]) is int and spec["min_families"] >= 2,
            "Use a minimum of at least two families per category")
    require(0 <= spec["min_gain"] <= 1, "Minimum gain must be a fraction from 0 to 1")
    require(0 <= spec["max_retention_drop"] <= 1, "Retention tolerance must be from 0 to 1")
    require(math.isfinite(spec["max_latency_ratio"]) and spec["max_latency_ratio"] > 0,
            "Latency ratio must be positive and finite")
    require(isinstance(spec.get("weights", {}), dict) and
            all(math.isfinite(weight) and weight > 0 for weight in spec.get("weights", {}).values()),
            "Category weights must be positive and finite")
    partitions = spec["families"]
    require(set(partitions) == {"train", "development", "sealed"},
            "Define train, development and sealed partitions")
    families = []
    for names in partitions.values():
        require(isinstance(names, list) and names and
                all(isinstance(name, str) and name for name in names), "Provide nonempty family lists")
        families.extend(names)
    require(len(families) == len(set(families)), "Each family must appear exactly once")
    tools = spec["tools"]
    require(set(tools) <= {"generate", "validate", "train", "development", "sealed"},
            "Unknown tool name")
    for tool in tools.values():
        command = tool["command"]
        require(isinstance(command, list) and command and
                all(isinstance(part, str) and part for part in command),
                "Provide an argument array for each tool")
        require(type(tool["cost"]) is int and tool["cost"] >= 0, "Tool costs must be nonnegative integers")
        require(0 < tool.get("timeout", 60) <= 86400, "Invalid tool timeout")
    history = actions(db)
    require(not any(row["state"] == "running" for row in history),
            "Wait for the active tool or resolve it before revising")
    frozen = any(row["kind"] == "sealed" and row["state"] in {"running", "done", "failed"}
                 for row in history)
    if frozen:
        _, previous = current(db)
        require(all(spec.get(key) == previous.get(key) for key in (
            "families", "baseline", "weights", "min_families", "min_gain",
            "max_latency_ratio", "max_retention_drop") if key in spec or key in previous),
            "Evaluation scope and gates are fixed after sealed evaluation starts")
    db.execute("UPDATE actions SET state='stale' WHERE state IN ('pending','approved')")
    return db.execute("INSERT INTO revisions(spec, reason) VALUES (?,?)",
                      (encode(spec), reason)).lastrowid


def paired(rows, allowed, min_families, weights, *, one_sided=False):
    groups = {}
    seen = set()
    family_category = {}
    for row in rows:
        identity = row["id"]
        require(identity and identity not in seen, "Each paired result needs a unique task ID")
        seen.add(identity)
        family, category = row["family"], row["category"]
        require(family in allowed and category, "Result outside its evaluation partition")
        require(family_category.setdefault(family, category) == category,
                "One family must belong to one category within a suite")
        require(row["baseline"] in ("0", "1") and row["candidate"] in ("0", "1"),
                "Paired outcomes must be binary")
        score = int(row["candidate"]) - int(row["baseline"])
        groups.setdefault(category, {}).setdefault(family, []).append(score)
    require(groups, "Provide at least one paired result")
    adequate = all(len(families) >= min_families for families in groups.values())
    require(not weights or groups.keys() == weights.keys(), "Weights must cover the observed categories")
    category_weights = weights or dict.fromkeys(groups, 1)
    total_weight = sum(category_weights.values())

    def estimate(by_category):
        return sum(category_weights[category] * sum(scores) / len(scores)
                   for category, scores in by_category.items()) / total_weight

    ordered = {category: [scores for _, scores in sorted(families.items())]
               for category, families in sorted(groups.items())}
    observed = estimate({category: [score for block in blocks for score in block]
                         for category, blocks in ordered.items()})
    rng = random.Random(1729)
    draws = sorted(estimate({category: [score for block in rng.choices(blocks, k=len(blocks))
                                        for score in block]
                             for category, blocks in ordered.items()}) for _ in range(2000))
    return {"tasks": len(seen), "families": len(family_category), "adequate": adequate,
            "delta": observed, "lower": draws[100 if one_sided else 50],
            "upper": draws[1950], "by_category":
            {category: sum(map(sum, blocks)) / sum(map(len, blocks))
             for category, blocks in ordered.items()}}


def evaluate(result, kind, spec, candidate):
    require(result["baseline"] == spec["baseline"] and result["candidate"] == candidate,
            "Evaluator returned a different baseline or candidate")
    allowed = set(spec["families"][kind])
    quality = paired(result["quality"], allowed, spec["min_families"], spec.get("weights", {}))
    retention = {suite: paired(rows, allowed, spec["min_families"], {}, one_sided=True)
                 for suite, rows in result["retention"].items()}
    require(retention and all(isinstance(suite, str) and suite for suite in retention),
            "At least one named retention suite is required")
    critical_count, latency = result["new_critical_failures"], result["p95_latency_ratio"]
    require(type(critical_count) is int and critical_count >= 0, "Invalid critical-failure count")
    require(math.isfinite(latency) and latency > 0, "Invalid p95 latency ratio")
    gates = {"critical": critical_count == 0, "latency": latency <= spec["max_latency_ratio"]}
    if kind == "sealed":
        gates.update(quality=quality["adequate"] and quality["delta"] >= spec["min_gain"]
                     and quality["lower"] > 0,
                     retention=all(item["adequate"] and item["lower"] > -spec["max_retention_drop"]
                                   for item in retention.values()))
    else:
        gates.update(quality=quality["delta"] > 0,
                     retention=all(item["delta"] >= -spec["max_retention_drop"]
                                   for item in retention.values()))
    return {"candidate": candidate, "quality": quality, "retention": retention,
            "gates": gates, "passed": all(gates.values()), "critical_failures": critical_count,
            "p95_latency_ratio": latency}


def context(db):
    revision, spec = current(db)
    history = actions(db)
    same_revision = [row for row in history if row["revision"] == revision]
    done = {row["kind"]: json.loads(row["result"]) for row in same_revision if row["state"] == "done"}
    spent = sum(row["cost"] for row in history if row["state"] in {"running", "done", "failed"})
    return revision, spec, history, done, spent


def next_step(db):
    revision, spec, history, done, spent = context(db)
    if any(row["state"] == "running" for row in history):
        return {"status": "await_tool"}
    unresolved = next((row for row in history if row["revision"] == revision
                       and row["state"] in {"pending", "approved"}), None)
    if unresolved:
        return {"status": "await_review" if unresolved["state"] == "pending" else "ready",
                "action": unresolved["id"], "kind": unresolved["kind"]}
    sealed = next((row for row in history if row["kind"] == "sealed"
                   and row["state"] in {"done", "failed"}), None)
    if sealed:
        eligible = sealed["state"] == "done" and json.loads(sealed["result"])["passed"]
        return {"status": "eligible_for_release_review" if eligible and sealed["revision"] == revision
                else "retain_baseline"}
    if "development" in done and not done["development"]["passed"]:
        return {"status": "retain_baseline", "reason": "Development gates failed. Revise the scenario to iterate."}
    ordered = (("generate", "validate", "train") if not spec.get("candidate") else ()) + ("development", "sealed")
    for kind in ordered:
        if kind in done:
            continue
        if kind not in spec["tools"]:
            return {"status": "blocked", "reason": f"Register a {kind} adapter"}
        if spent + spec["tools"][kind]["cost"] > spec["budget"]:
            return {"status": "blocked", "reason": f"Insufficient budget for {kind}"}
        if any(row["revision"] == revision and row["kind"] == kind and
               row["state"] in {"rejected", "failed"} for row in history):
            return {"status": "blocked", "reason": f"Review the {kind} outcome and revise the scenario"}
        return {"status": "propose", "kind": kind, "budget_remaining": spec["budget"] - spent}
    raise RuntimeError("Inconsistent workflow state")


def propose(db, *, use_llm=False):
    plan = next_step(db)
    if plan["status"] != "propose":
        return plan
    revision, spec, _, done, _ = context(db)
    kind = plan["kind"]
    rationale = {
        "generate": "Create training examples within the approved train partition.",
        "validate": "Check dataset correctness, rights and leakage before training.",
        "train": "Train on the validated dataset within the approved resource budget.",
        "development": "Compare the candidate against the baseline on development families.",
        "sealed": "Freeze the screened candidate and gates before the single sealed evaluation.",
    }[kind]
    if use_llm:
        from llm_planner import explain
        suggestion = explain(kind, plan["budget_remaining"],
                             {key: value["gates"] for key, value in done.items() if "gates" in value})
        rationale = suggestion["reason"]
        if suggestion["decision"] == "request_evidence":
            return {"status": "evidence_requested", "kind": kind, "rationale": rationale}
    cost = spec["tools"][kind]["cost"]
    action = db.execute("""
        INSERT INTO actions(revision,kind,signature,cost,state,rationale)
        VALUES (?,?,?,?,'pending',?)
        """, (revision, kind, fingerprint(spec), cost, rationale)).lastrowid
    return {"status": "await_review", "action": action, "kind": kind, "cost": cost, "rationale": rationale}


def review(db, action, approve, reason):
    revision, _ = current(db)
    updated = db.execute("""UPDATE actions SET state=?, rationale=rationale || ?
                          WHERE id=? AND revision=? AND state='pending'""",
                         ("approved" if approve else "rejected", "\nReview: " + reason,
                          action, revision)).rowcount
    require(updated == 1, "Only a current pending proposal can be reviewed")


def check_artifact(obj):
    require(isinstance(obj, str) and obj.strip(), "Adapter must return an artifact identifier")
    return obj


def tool_request(action, spec, done):
    kind = action["kind"]
    candidate = spec.get("candidate") or done.get("train", {}).get("candidate")
    family_scope = kind if kind in {"development", "sealed"} else "train"
    request = {"action": kind, "action_id": action["id"], "baseline": spec["baseline"],
               "candidate": candidate, "revision": action["revision"],
               "families": spec["families"][family_scope]}
    if kind in {"validate", "train"}:
        request["dataset"] = done["generate"]["dataset"]
    if kind == "train":
        request["validation"] = done["validate"]["validation"]
    return request


def execute(path, *, guard=None):
    with database(path) as db:
        plan = next_step(db)
        if plan["status"] != "ready":
            return plan
        revision, spec, history, done, spent = context(db)
        action = next(row for row in history if row["id"] == plan["action"])
        kind = action["kind"]
        require(action["signature"] == fingerprint(spec)
                and action["revision"] == revision, "Approval is stale")
        require(spent + action["cost"] <= spec["budget"], "Insufficient budget")
        require(guard is not None or "training_slots" not in spec,
                "Execute this project through the governed platform worker")
        adapter = spec["tools"][kind]
        if guard is not None:
            guard(db, action)
        request = tool_request(action, spec, done)
        candidate = request["candidate"]
        db.execute("UPDATE actions SET state='running' WHERE id=?", (action["id"],))
    try:
        process = subprocess.run(adapter["command"], input=encode(request), text=True,
                                 capture_output=True, check=True, timeout=adapter.get("timeout", 60))
        result = json.loads(process.stdout)
        if kind == "generate":
            result = {"dataset": check_artifact(result["dataset"])}
        elif kind == "validate":
            require(result["accepted"] is True and result["dataset"] == request["dataset"],
                    "Dataset validation failed")
            result = {"validation": check_artifact(result["validation"])}
        elif kind == "train":
            require(result["dataset"] == request["dataset"], "Training returned a different dataset")
            result = {"candidate": check_artifact(result["candidate"])}
        else:
            result = evaluate(result, kind, spec, candidate)
        state = "done"
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError, AttributeError) as error:
        state = "failed"
        result = {"error_type": type(error).__name__}
        if isinstance(error, (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError)):
            result["diagnostic"] = "Inspect local adapter logs. Output is excluded from the audit record."
    finish(path, action["id"], state, result)
    return {"action": action["id"], "state": state, "result": result}


def finish(path, action_id, state, result):
    with database(path) as db:
        require(db.execute("UPDATE actions SET state=?,result=? WHERE id=? AND state='running'",
                           (state, encode(result), action_id)).rowcount == 1, "Action no longer running")


def inspect(db):
    revision, spec, history, _, spent = context(db)
    return {"revision": revision, "baseline": spec["baseline"], "budget": spec["budget"],
            "budget_reserved": spent, "next": next_step(db), "history": history,
            "revisions": [dict(row) for row in db.execute("SELECT id,reason FROM revisions")]}


def dashboard(report, path):
    def escape(value):
        return html.escape(str(value))

    cards = []
    for action in reversed(report["history"]):
        result = json.loads(action["result"]) if action["result"] else {}
        gates = "".join(f"<li>{escape(gate)}: {'Pass' if passed else 'Fail'}</li>"
                        for gate, passed in result.get("gates", {}).items())
        metric = ""
        if "quality" in result:
            quality = result["quality"]
            metric = (f"<p>Paired gain {quality['delta']:+.1%} across {quality['families']} families. "
                      f"95% interval [{quality['lower']:+.1%}, {quality['upper']:+.1%}].</p>")
        cards.append(f"<section><h2>{escape(action['kind'])} · {escape(action['state'])}</h2>"
                     f"<p>{escape(action['rationale'])}</p>{metric}<ul>{gates}</ul></section>")
    status = escape(report["next"]["status"].replace("_", " "))
    next_details = escape(report["next"].get("reason", report["next"].get("kind", "")))
    body = (f"<h1>ModelMM</h1><p>Scenario {report['revision']} · {report['budget_reserved']} of "
            f"{report['budget']} units reserved</p><h2>{status.title()}</h2><p>{next_details}</p>"
            + "".join(cards))
    Path(path).write_text("""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width"><title>ModelMM decision dashboard</title>
<style>body{background:#f5f7fa;color:#172338;font:16px/1.6 system-ui;max-width:52rem;margin:3rem auto;padding:0 1rem}
section{background:white;border:1px solid #d3dce6;border-radius:.6rem;margin:1rem 0;padding:1rem 1.4rem}
h1,h2{line-height:1.2}p{white-space:pre-wrap}</style><main>""" + body + "</main></html>", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="modelmm.sqlite")
    commands = parser.add_subparsers(dest="command", required=True)
    config = commands.add_parser("configure")
    config.add_argument("file")
    config.add_argument("--reason", required=True)
    restore = commands.add_parser("restore")
    restore.add_argument("revision", type=int)
    restore.add_argument("--reason", required=True)
    for name in ("approve", "reject", "resolve-failed"):
        sub = commands.add_parser(name)
        sub.add_argument("action", type=int)
        sub.add_argument("--reason", required=True)
    for name in ("plan", "advance"):
        commands.add_parser(name).add_argument("--llm", action="store_true")
    commands.add_parser("status")
    commands.add_parser("dashboard").add_argument("output")
    args = parser.parse_args()
    require(args.command != "resolve-failed" or args.reason.strip(), "Enter a resolution reason")
    if args.command == "advance":
        execution = execute(args.db)
        with database(args.db) as db:
            return {"execution": execution, "next": propose(db, use_llm=args.llm)}
    if args.command == "resolve-failed":
        finish(args.db, args.action, "failed", {"operator_resolution": args.reason})
        return {"action": args.action, "state": "failed"}
    with database(args.db) as db:
        if args.command == "configure":
            return {"revision": configure(db, load(args.file), args.reason)}
        if args.command == "restore":
            row = db.execute("SELECT spec FROM revisions WHERE id=?", (args.revision,)).fetchone()
            require(row is not None, "Unknown revision")
            return {"revision": configure(db, json.loads(row["spec"]),
                                          f"Restore revision {args.revision}: {args.reason}")}
        if args.command in {"approve", "reject"}:
            review(db, args.action, args.command == "approve", args.reason)
            return {"action": args.action, "review": args.command}
        if args.command == "plan":
            return propose(db, use_llm=args.llm)
        report = inspect(db)
        if args.command == "dashboard":
            dashboard(report, args.output)
            return {"dashboard": args.output}
        return report


if __name__ == "__main__":
    try:
        print(json.dumps(main(), indent=2, allow_nan=False))
    except (ValueError, KeyError, TypeError, OSError, sqlite3.Error) as error:
        sys.exit(f"ModelMM: {error}")
