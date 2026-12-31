"""Inference-first checkpoint screening on the generic workflow engine.

Existing checkpoints are compared with the baseline on one set of development
families before training can be proposed. A scenario holds development families
only. Sealed and training partitions have no field here, so neither the planner
nor the evaluator can receive them.
"""
from contextlib import contextmanager
import json
import math
from pathlib import Path
import sqlite3
from typing import Callable

import modelmm as core

from .artifacts import publish
from .engine import Tool

GATES = ("min_families", "min_gain", "max_retention_drop", "max_latency_ratio", "target_quality", "weights")
FIELDS = {"baseline", "checkpoints", "families", "budget", "training_slots", "costs", *GATES}


class StaleApproval(ValueError):
    """The scenario was revised after this run read it."""


class BudgetWithdrawn(ValueError):
    """The current budget no longer covers the approved work."""


class AlreadyUsed(ValueError):
    """The single sealed evaluation, or this exact request, was already spent."""


def names(value):
    return (isinstance(value, list) and bool(value) and len(value) == len(set(value))
            and all(isinstance(item, str) and item.strip() for item in value))


def number(value):
    return type(value) in {int, float} and math.isfinite(value)


def validate(spec):
    core.require(isinstance(spec, dict) and spec.keys() == FIELDS,
                 "A screening scenario takes exactly these fields: " + ", ".join(sorted(FIELDS)))
    core.check_artifact(spec["baseline"])
    checkpoints = spec["checkpoints"]
    core.require(isinstance(checkpoints, list) and 0 < len(checkpoints) <= 16 and
                 all(isinstance(item, dict) and item.keys() == {"name", "id"} for item in checkpoints),
                 "List one to 16 existing checkpoints with a name and an artifact id")
    core.require(names([item["name"] for item in checkpoints]) and
                 names([item["id"] for item in checkpoints] + [spec["baseline"]]),
                 "Checkpoint names and artifacts must be unique and differ from the baseline")
    core.require(names(spec["families"]), "List unique development families")
    core.require(isinstance(spec["costs"], dict) and spec["costs"].keys() == {"checkpoint", "train"},
                 "Supply the cost of one checkpoint comparison and of one training run")
    core.require(all(type(value) is int and value >= 0 for value in
                     (spec["budget"], spec["training_slots"], *spec["costs"].values())),
                 "Budget, training slots and costs must be nonnegative integers")
    core.require(type(spec["min_families"]) is int and spec["min_families"] >= 2,
                 "Use a minimum of at least two families per category")
    core.require(all(number(spec[key]) and 0 <= spec[key] <= 1 for key in
                     ("min_gain", "max_retention_drop", "target_quality")),
                 "Gain, retention and quality thresholds must be fractions from 0 to 1")
    core.require(number(spec["max_latency_ratio"]) and spec["max_latency_ratio"] > 0,
                 "Latency ratio must be positive and finite")
    core.require(isinstance(spec["weights"], dict) and
                 all(number(value) and value > 0 for value in spec["weights"].values()),
                 "Category weights must be positive and finite")
    return spec


class Ledger:
    """Versioned screening scenarios and cumulative cost reservations by project."""

    def __init__(self, path):
        self.path = Path(path)
        with self.session() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS screening_revisions(
                project TEXT NOT NULL, revision INTEGER NOT NULL, spec TEXT NOT NULL,
                actor TEXT NOT NULL, reason TEXT NOT NULL, PRIMARY KEY(project,revision))""")
            db.execute("""CREATE TABLE IF NOT EXISTS screening_costs(
                key TEXT PRIMARY KEY, project TEXT NOT NULL, revision INTEGER NOT NULL, cost INTEGER NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS screening_attempts(
                key TEXT PRIMARY KEY, project TEXT NOT NULL, kind TEXT NOT NULL, detail TEXT NOT NULL)""")
            # A project gets one sealed evaluation, whatever its outcome.
            db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS screening_one_sealed
                ON screening_attempts(project) WHERE kind='sealed'""")

    @contextmanager
    def session(self):
        db = sqlite3.connect(self.path, timeout=15, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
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

    @staticmethod
    def load(db, project):
        row = db.execute("SELECT * FROM screening_revisions WHERE project=? ORDER BY revision DESC LIMIT 1",
                         (project,)).fetchone()
        if row is None:
            raise LookupError("Unknown screening project")
        spent = db.execute("SELECT COALESCE(SUM(cost),0) FROM screening_costs WHERE project=?",
                           (project,)).fetchone()[0]
        slots = db.execute("SELECT COUNT(*) FROM screening_attempts WHERE project=? AND kind='train'",
                           (project,)).fetchone()[0]
        return row["revision"], json.loads(row["spec"]), spent, slots

    @staticmethod
    def append(db, project, spec, actor, reason):
        core.require(isinstance(project, str) and 0 < len(project) <= 64, "Invalid project name")
        core.require(isinstance(reason, str) and 0 < len(reason.strip()) <= 2000, "A reason is required")
        sealed = db.execute("SELECT 1 FROM screening_attempts WHERE project=? AND kind='sealed'",
                            (project,)).fetchone()
        if sealed:
            previous = Ledger.load(db, project)[1]
            core.require({**previous, "budget": 0} == {**spec, "budget": 0},
                         "Only the budget can change after sealed evaluation starts")
        latest = db.execute("SELECT COALESCE(MAX(revision),0) FROM screening_revisions WHERE project=?",
                            (project,)).fetchone()[0]
        db.execute("INSERT INTO screening_revisions VALUES (?,?,?,?,?)",
                   (project, latest + 1, core.encode(validate(spec)), actor, reason))
        return latest + 1

    def configure(self, project, spec, actor, reason):
        with self.session() as db:
            return self.append(db, project, spec, actor, reason)

    def seed(self, project, build, actor, reason):
        """Create a project once. An existing project keeps its revisions and spending."""
        with self.session() as db:
            if not db.execute("SELECT 1 FROM screening_revisions WHERE project=?", (project,)).fetchone():
                self.append(db, project, build(), actor, reason)

    def set_budget(self, project, budget, actor, reason, *, expected_revision):
        with self.session() as db:
            revision, spec, *_ = self.load(db, project)
            core.require(type(expected_revision) is int and revision == expected_revision,
                         "Scenario changed. Inspect it before revising the budget.")
            return self.append(db, project, {**spec, "budget": budget}, actor, reason)

    def report(self, project):
        with self.session() as db:
            revision, spec, spent, slots = self.load(db, project)
            attempts = [{"kind": row["kind"], **json.loads(row["detail"])} for row in db.execute(
                "SELECT kind,detail FROM screening_attempts WHERE project=? ORDER BY rowid", (project,))]
            history = [dict(row) for row in db.execute(
                "SELECT revision,actor,reason FROM screening_revisions WHERE project=? ORDER BY revision",
                (project,))]
        return {"project": project, "revision": revision, "scenario": spec,
                "resources": resources(spec, spent, slots), "revisions": history, "attempts": attempts}

    def verify(self, db, project, revision, cost):
        """Check an approved request against the current scenario. Call inside one session."""
        current, spec, spent, slots = self.load(db, project)
        if spent + cost > spec["budget"]:
            raise BudgetWithdrawn("The current budget does not cover the approved work")
        if current != revision:
            raise StaleApproval("The scenario changed after this run was planned. Start a new run.")
        return spec, spent, slots

    def reserve(self, project, revision, cost, key, scope):
        with self.session() as db:
            spec, spent, slots = self.verify(db, project, revision, cost)
            core.require(scope == comparison_scope(spec) and cost == screening_cost(spec),
                         "Approved comparison differs from the scenario")
            db.execute("INSERT INTO screening_costs VALUES (?,?,?,?)", (key, project, revision, cost))
            return spec, resources(spec, spent + cost, slots)

    def attempt(self, project, revision, cost, key, kind, detail):
        """Reserve cost and record a training, development or sealed attempt in one transaction."""
        with self.session() as db:
            spec, _, slots = self.verify(db, project, revision, cost)
            core.require(kind != "train" or slots < spec["training_slots"], "No training slot remains")
            try:
                db.execute("INSERT INTO screening_attempts VALUES (?,?,?,?)", (key, project, kind, core.encode(detail)))
            except sqlite3.IntegrityError as exc:
                raise AlreadyUsed("This attempt was already used") from exc
            db.execute("INSERT INTO screening_costs VALUES (?,?,?,?)", (key, project, revision, cost))
            return spec

    def outcome(self, key, **detail):
        with self.session() as db:
            row = db.execute("SELECT detail FROM screening_attempts WHERE key=?", (key,)).fetchone()
            db.execute("UPDATE screening_attempts SET detail=? WHERE key=?",
                       (core.encode({**json.loads(row["detail"]), **detail}), key))


def comparison_scope(spec):
    return {key: spec[key] for key in ("baseline", "checkpoints", "families")}


def screening_cost(spec):
    return spec["costs"]["checkpoint"] * len(spec["checkpoints"])


def resources(spec, spent, slots=0):
    return {"budget": spec["budget"], "spent": spent, "remaining": max(0, spec["budget"] - spent),
            "screening_cost": screening_cost(spec), "training_cost": spec["costs"]["train"],
            "training_slots": max(0, spec["training_slots"] - slots)}


def pass_rate(rows, side, weights):
    """Category-weighted pass rate, matching the estimator behind the paired gain."""
    groups = {}
    for row in rows:
        groups.setdefault(row["category"], []).append(int(row[side]))
    weights = weights or dict.fromkeys(groups, 1)
    return round(sum(weights[name] * sum(values) / len(values) for name, values in groups.items())
                 / sum(weights.values()), 9)


def compare(spec, evaluator):
    """Score every checkpoint and insist that all of them saw identical baseline evidence."""
    gate_spec = {**spec, "families": {"development": spec["families"]}}
    evidence, shared = [], None
    for checkpoint in spec["checkpoints"]:
        raw = evaluator({"action": "development", "baseline": spec["baseline"],
                         "candidate": checkpoint["id"], "families": list(spec["families"])})
        result = core.evaluate(raw, "development", gate_spec, checkpoint["id"])
        suites = {"quality": raw["quality"], **{f"retention/{name}": rows
                                                for name, rows in raw["retention"].items()}}
        for name, rows in suites.items():
            core.require({row["family"] for row in rows} == set(spec["families"]),
                         f"The {name} suite must cover every development family")
        view = core.fingerprint(sorted([name, row["id"], row["family"], row["category"], row["baseline"]]
                                       for name, rows in suites.items() for row in rows))
        core.require(shared in (None, view), "Checkpoints were not compared on the same baseline tasks")
        shared = view
        adequate = result["quality"]["adequate"] and all(item["adequate"]
                                                         for item in result["retention"].values())
        evidence.append({"name": checkpoint["name"], **result, "adequate": adequate,
                         "baseline_quality": pass_rate(raw["quality"], "baseline", spec["weights"]),
                         "candidate_quality": pass_rate(raw["quality"], "candidate", spec["weights"])})
    return evidence, shared


def decide(evidence, policy, budget):
    """Choose the next proposal from measured development evidence. This never starts work."""
    target, baseline = policy["target_quality"], evidence[0]["baseline_quality"]
    safe = [item for item in evidence if item["passed"]]
    # Ties go to the checkpoint listed first. Latency is gated but too noisy to rank by.
    best = max(safe, key=lambda item: item["candidate_quality"], default=None)
    reached = max(baseline, best["candidate_quality"]) if best else baseline
    gap = round(max(0.0, target - reached), 9)
    remaining = budget["remaining"]
    failed = "; ".join(f"{item['name']} failed " + ", ".join(sorted(
        gate for gate, passed in item["gates"].items() if not passed))
        for item in evidence if not item["passed"])
    checkpoint = ""
    if not all(item["adequate"] for item in evidence):
        action = "collect_evidence"
        reason = (f"At least one category has fewer than {policy['min_families']} development families. "
                  "Add families before choosing a checkpoint or training.")
    elif baseline >= target:
        action = "retain_baseline"
        reason = f"The baseline already scores {baseline:.1%} against a target of {target:.1%}."
    elif best and best["candidate_quality"] >= target:
        action, checkpoint = "reuse_checkpoint", best["candidate"]
        reason = (f"{best['name']} scores {best['candidate_quality']:.1%} against a target of {target:.1%} and "
                  "passes every development gate. Training is not justified.")
    elif gap < policy["min_gain"]:
        action = "hold"
        reason = (f"The remaining gap of {gap:.1%} is below the minimum useful gain of "
                  f"{policy['min_gain']:.1%}. Review the target before spending on training.")
    elif budget["training_slots"] < 1 or remaining < budget["training_cost"]:
        action = "hold"
        reason = (f"A {gap:.1%} gap remains, but training needs {budget['training_cost']} units and one slot. "
                  f"{remaining} units and {budget['training_slots']} slots are available.")
    else:
        action = "propose_training"
        reason = (f"No existing checkpoint reaches the {target:.1%} target within the gates. The best eligible "
                  f"score is {reached:.1%}, leaving a measured gap of {gap:.1%}.")
    if failed:
        reason += f" Excluded: {failed}."
    return {"action": action, "checkpoint": checkpoint, "reason": reason, "baseline_quality": baseline,
            "best_eligible_quality": reached, "target_quality": target, "gap": gap}


def ref(name):
    return {"$ref": name}


GRAPH = {
    "name": "checkpoint-screening", "inputs": {"project": "text"},
    "nodes": [
        {"id": "estimate", "tool": "screening_estimate", "args": {"project": ref("input.project")}},
        {"id": "compare", "tool": "screening_compare", "after": ["estimate"], "when": ref("estimate.affordable"),
         "args": {"project": ref("input.project"), "revision": ref("estimate.revision"),
                  "scope": ref("estimate.scope"), "cost": ref("estimate.cost")}},
        {"id": "decide", "tool": "screening_decide", "after": ["estimate", "compare"],
         "args": {"evidence": ref("compare.evidence"), "policy": ref("estimate.policy"),
                  "resources": ref("compare.resources")}},
        *({"id": node, "tool": "screening_record", "after": ["estimate", "compare", "decide"],
           "when": ref(f"decide.{condition}"),
           "args": {"action": action, "project": ref("input.project"), "revision": ref("estimate.revision"),
                    "decision": ref("decide.decision"), "resources": ref("compare.resources"),
                    "evidence": ref("compare.evidence"), "comparison": ref("compare.comparison")}}
          for node, condition, action in (("shortlist", "sufficient", "reuse_checkpoint"),
                                          ("propose-training", "train", "propose_training"))),
    ],
}

NEXT = {
    "reuse_checkpoint": "Set this checkpoint as candidate in a governed fine-tuning scenario. Its development "
                        "check and single sealed evaluation still need their own approvals.",
    "propose_training": "Configure a governed fine-tuning scenario. Rights, leakage and recipe attestations and "
                        "each tool approval are still required before training.",
}


def tools(directory, ledger, evaluator: Callable[[dict], dict], version="1"):
    """Register the screening tools. Change version whenever the evaluator changes."""
    def estimate(args, _request):
        report = ledger.report(args["project"])
        spec, budget = report["scenario"], report["resources"]
        return {"revision": report["revision"], "scope": comparison_scope(spec), "resources": budget,
                "policy": {key: spec[key] for key in GATES}, "cost": budget["screening_cost"],
                "affordable": budget["screening_cost"] <= budget["remaining"]}

    def run_comparison(args, request):
        # Reserve before inference. A failed evaluator still consumes its reservation.
        spec, budget = ledger.reserve(args["project"], args["revision"], args["cost"], request.key, args["scope"])
        evidence, comparison = compare(spec, evaluator)
        return {"evidence": evidence, "comparison": comparison, "resources": budget}

    def choose(args, _request):
        decision = decide(args["evidence"], args["policy"], args["resources"])
        return {"decision": decision, "checkpoint": decision["checkpoint"],
                "sufficient": decision["action"] == "reuse_checkpoint", "train": decision["action"] == "propose_training"}

    def record(args, request):
        action = args["action"]
        core.require(action in NEXT and args["decision"]["action"] == action, "Decision does not match this step")
        cost = args["resources"]["training_cost"] if action == "propose_training" else 0
        with ledger.session() as db:
            ledger.verify(db, args["project"], args["revision"], cost)
            name = publish(directory, f"screening-{request.key}.json", {
                **args, "phase": "development", "training_started": False,
                "sealed_evaluation_used": False, "next_step": NEXT[action]})
        return {"artifact": name}

    return {
        "screening_estimate": Tool("1", {"project": "text"}, {
            "revision": "integer", "scope": "object", "policy": "object", "resources": "object",
            "cost": "integer", "affordable": "boolean"}, estimate),
        "screening_compare": Tool(version, {
            "project": "text", "revision": "integer", "scope": "object", "cost": "integer"},
            {"evidence": "array", "comparison": "text", "resources": "object"}, run_comparison, effect="write"),
        "screening_decide": Tool("2", {"evidence": "array", "policy": "object", "resources": "object"},
                                 {"decision": "object", "checkpoint": "text", "sufficient": "boolean",
                                  "train": "boolean"}, choose),
        "screening_record": Tool("1", {
            "action": "text", "project": "text", "revision": "integer", "decision": "object",
            "resources": "object", "evidence": "array", "comparison": "text"},
            {"artifact": "text"}, record, effect="write"),
    }
