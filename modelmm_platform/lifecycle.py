"""The fine-tuning lifecycle on the generic engine, under one budget.

Screening runs first. Training follows only from a measured gap and data that
passes its checks. A project gets one sealed evaluation. Sealed families stay
inside the sealed evaluator, and only aggregate results come back.
"""
from dataclasses import dataclass
import json
import subprocess
from typing import Callable

import modelmm as core

from . import dataset, reference, screening, screening_example
from .artifacts import publish
from .engine import Tool

RECIPES = ({"epochs": 24, "rate": 0.16}, {"epochs": 12, "rate": 0.16}, {"epochs": 24, "rate": 0.08},
           {"epochs": 48, "rate": 0.16})


@dataclass(frozen=True)
class Lab:
    """Domain functions behind the lifecycle. Change version whenever one of them changes.

    data() returns training rows, development rows and allowed targets.
    train(request) returns {"candidate": artifact id}.
    sealed(request) returns the sealed adapter result plus "families" and "independent".
    """
    version: str
    data: Callable[[], dict]
    train: Callable[[dict], dict]
    sealed: Callable[[dict], dict]
    recipes: tuple = RECIPES


def command(argv, timeout=60):
    """Wrap a trusted program that reads one JSON request and writes one JSON result."""
    def call(request):
        done = subprocess.run(argv, input=core.encode(request), text=True, capture_output=True, check=True,
                              timeout=timeout)
        return json.loads(done.stdout)
    return call


def recommend(attempts, recipes, digest):
    """Pick the next untried recipe from earlier development results on the same data."""
    history = [item for item in attempts if item["kind"] == "train" and item["dataset"] == digest]
    tried = [item["recipe"] for item in history]
    untried = [recipe for recipe in recipes if recipe not in tried]
    if not untried:
        return None, "Every configured recipe was tried on this data. Change the data or the target."
    if not history:
        return untried[0], "First experiment on this data. Start with the default recipe."

    def strength(recipe):
        return recipe["epochs"] * recipe["rate"]

    failed = history[-1].get("failed_gates")
    if failed is None:
        return untried[0], "The last run has no development result. Try the next recipe."
    if {"retention", "critical"} & set(failed):
        return min(untried, key=strength), "The last recipe lost existing behavior. Try a gentler one."
    return max(untried, key=strength), "The last recipe did not learn enough. Try a stronger one."


def diagnose(item):
    """Summarize what a trained candidate gained and lost, by category."""
    weakest = min(item["quality"]["by_category"], key=item["quality"]["by_category"].get)
    lost = [f"{suite}/{category}" for suite, result in item["retention"].items()
            for category, delta in result["by_category"].items() if delta < 0]
    return {"failed_gates": sorted(gate for gate, passed in item["gates"].items() if not passed),
            "weakest_category": weakest, "forgotten": lost,
            "note": ("Lost retained behavior in " + ", ".join(lost) + ".") if lost
            else "No retained category declined."}


def ref(name):
    return {"$ref": name}


def scoped(*nodes):
    """Arguments shared by every step that spends budget."""
    return {"project": ref("input.project"), "revision": ref("estimate.revision"), **dict(nodes)}


SEALED_CHECKLIST = ["The scoring oracle is verified", "The sealed families are independent",
                    "The release gates are final"]
GRAPH = {
    "name": "finetune", "inputs": {"project": "text"},
    "nodes": [
        *screening.GRAPH["nodes"][:3],
        {"id": "check-data", "tool": "lifecycle_data", "after": ["decide"], "when": ref("decide.train"),
         "args": {"project": ref("input.project")}},
        {"id": "recommend", "tool": "lifecycle_recommend", "after": ["check-data"], "when": ref("check-data.ready"),
         "args": {"project": ref("input.project"), "dataset": ref("check-data.dataset")}},
        {"id": "train", "tool": "lifecycle_train", "after": ["estimate", "decide", "check-data", "recommend"],
         "when": ref("recommend.available"),
         "args": scoped(("dataset", ref("check-data.dataset")), ("remove", ref("check-data.remove")),
                        ("recipe", ref("recommend.recipe")), ("decision", ref("decide.decision")),
                        ("resources", ref("recommend.resources")),
                        ("checklist", ["Data rights are recorded", "The recipe and its cost are acceptable"]))},
        {"id": "develop", "tool": "lifecycle_develop", "after": ["estimate", "train"],
         "args": scoped(("candidate", ref("train.candidate")), ("training", ref("train.training")))},
        {"id": "sealed-trained", "tool": "lifecycle_sealed", "after": ["estimate", "develop"],
         "when": ref("develop.passed"),
         "args": scoped(("candidate", ref("develop.candidate")), ("gates", ref("estimate.policy")),
                        ("checklist", SEALED_CHECKLIST))},
        {"id": "sealed-existing", "tool": "lifecycle_sealed", "after": ["estimate", "decide"],
         "when": ref("decide.sufficient"),
         "args": scoped(("candidate", ref("decide.checkpoint")), ("gates", ref("estimate.policy")),
                        ("checklist", SEALED_CHECKLIST))},
        *({"id": f"release-{name}", "tool": "lifecycle_release", "after": [f"sealed-{name}"],
           "when": ref(f"sealed-{name}.eligible"),
           "args": {"project": ref("input.project"), "candidate": ref(f"sealed-{name}.candidate"),
                    "result": ref(f"sealed-{name}.result")}} for name in ("trained", "existing")),
    ],
}


def tools(directory, ledger, evaluator, lab, evaluator_version="1"):
    version = f"{lab.version}-{evaluator_version}-{core.fingerprint(list(lab.recipes))[:8]}"

    def check(args, _request):
        result = dataset.inspect(lab.data())
        return {"dataset": core.fingerprint(result["rows"]), "remove": result["remove"],
                "assessment": result["assessment"], "ready": result["assessment"]["ready"]}

    def suggest(args, _request):
        report = ledger.report(args["project"])
        recipe, reason = recommend(report["attempts"], lab.recipes, args["dataset"])
        return {"recipe": recipe or {}, "available": recipe is not None, "reason": reason,
                "resources": report["resources"]}

    def train(args, request):
        rows = dataset.inspect(lab.data())["rows"]
        core.require(core.fingerprint(rows) == args["dataset"], "The training data changed after review")
        core.require(args["recipe"] in lab.recipes, "The recipe is not configured")
        spec = ledger.report(args["project"])["scenario"]
        spec = ledger.attempt(args["project"], args["revision"], spec["costs"]["train"], request.key, "train",
                              {"run": request.run, "recipe": args["recipe"], "dataset": args["dataset"]})
        result = lab.train({"action": "train", "baseline": spec["baseline"], "rows": rows, "recipe": args["recipe"],
                            "key": request.key})
        candidate = core.check_artifact(result["candidate"])
        core.require(candidate != spec["baseline"], "Training returned the baseline")
        ledger.outcome(request.key, candidate=candidate)
        return {"candidate": candidate, "training": request.key}

    def develop(args, request):
        spec = ledger.report(args["project"])["scenario"]
        spec = ledger.attempt(args["project"], args["revision"], spec["costs"]["checkpoint"], request.key,
                              "development", {"run": request.run, "candidate": args["candidate"]})
        (item,), _ = screening.compare({**spec, "checkpoints": [{"name": "trained", "id": args["candidate"]}]},
                                       evaluator)
        diagnosis = diagnose(item)
        passed = item["passed"] and item["adequate"]
        ledger.outcome(request.key, passed=passed)
        ledger.outcome(args["training"], failed_gates=diagnosis["failed_gates"])
        return {"candidate": args["candidate"], "evidence": item, "diagnosis": diagnosis, "passed": passed}

    def sealed(args, request):
        spec = ledger.report(args["project"])["scenario"]
        core.require(args["gates"] == {key: spec[key] for key in screening.GATES}, "Release gates changed")
        # The attempt is spent before any sealed row is read, so a failure cannot be retried.
        spec = ledger.attempt(args["project"], args["revision"], spec["costs"]["checkpoint"], request.key, "sealed",
                              {"run": request.run, "candidate": args["candidate"]})
        raw = lab.sealed({"action": "sealed", "baseline": spec["baseline"], "candidate": args["candidate"]})
        families = raw["families"]
        core.require(screening.names(families) and not set(families) & set(spec["families"]),
                     "Sealed families overlap with development")
        result = core.evaluate(raw, "sealed", {**spec, "families": {"sealed": families}}, args["candidate"])
        result["gates"]["independent"] = raw["independent"] is True
        eligible = result["passed"] = all(result["gates"].values())
        ledger.outcome(request.key, eligible=eligible)
        return {"candidate": args["candidate"], "result": result, "eligible": eligible}

    def release(args, request):
        return {"artifact": publish(directory, f"release-{request.key}.json", {
            **args, "decision": "accepted by reviewer", "deployed": False})}

    spend = {"project": "text", "revision": "integer"}
    return {
        "lifecycle_data": Tool(version, {"project": "text"}, {
            "dataset": "text", "remove": "array", "assessment": "object", "ready": "boolean"}, check),
        "lifecycle_recommend": Tool(version, {"project": "text", "dataset": "text"}, {
            "recipe": "object", "available": "boolean", "reason": "text", "resources": "object"}, suggest),
        "lifecycle_train": Tool(version, {
            **spend, "dataset": "text", "remove": "array", "recipe": "object", "decision": "object",
            "resources": "object", "checklist": "array"},
            {"candidate": "text", "training": "text"}, train, effect="write"),
        "lifecycle_develop": Tool(version, {**spend, "candidate": "text", "training": "text"}, {
            "candidate": "text", "evidence": "object", "diagnosis": "object", "passed": "boolean"},
            develop, effect="write"),
        "lifecycle_sealed": Tool(version, {**spend, "candidate": "text", "gates": "object", "checklist": "array"},
                                 {"candidate": "text", "result": "object", "eligible": "boolean"},
                                 sealed, effect="write"),
        "lifecycle_release": Tool("1", {"project": "text", "candidate": "text", "result": "object"},
                                  {"artifact": "text"}, release, effect="write"),
    }


def example_lab(store):
    """CPU lab on the generated ticket-routing task. It fits a real, very small model."""
    def rows(phase):
        return [{"id": row["id"], "family": row["family"], "category": row["category"], "prompt": row["prompt"],
                 "target": row["target"], "behavior": row["prompt"].split()[1] if row["suite"] == "quality"
                 else "retention"} for row in reference.corpus((phase,))[phase]]

    def data():
        return {"train": rows("train"), "development": rows("development"), "targets": sorted(reference.CLASSES)}

    def train(request):
        baseline = reference.load_artifact(store, request["baseline"])
        return {"candidate": reference.artifact(store, reference.fit(baseline, request["rows"],
                                                                      **request["recipe"]))}

    def sealed(request):
        held_out = reference.corpus(("sealed",))["sealed"]
        baseline, candidate = (reference.load_artifact(store, request[key]) for key in ("baseline", "candidate"))
        return {"baseline": request["baseline"], "candidate": request["candidate"],
                "families": sorted({row["family"] for row in held_out}),
                "independent": not dataset.leakage(rows("train"), rows("sealed"), 0.7),
                **reference.evaluate(held_out, baseline, candidate)}

    return Lab("1", data, train, sealed)


PROJECT = "finetune-tickets"


def seed(ledger, store):
    def build():
        store.mkdir(exist_ok=True)
        return screening_example.scenario(store, ("narrow", "forgetful"))
    ledger.seed(PROJECT, build, "example", "Generated ticket-routing lifecycle")
