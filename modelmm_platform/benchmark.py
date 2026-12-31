"""Evaluate workflow decisions and actual side effects in repeatable scenarios."""
import json
from pathlib import Path

import modelmm as core
from demo import configuration

from . import service
from .example import run as full_example
from .web import render


def prepare(path, *, candidate=None):
    spec = configuration("benchmark")
    spec["training_slots"] = 1
    if candidate:
        spec["candidate"] = candidate
    with service.session(path) as db:
        service.configure(db, spec, "lab", "Benchmark scenario")
    return spec


def missing_oracle(path):
    prepare(path, candidate="screenable-candidate")
    return service.plan(path)["status"]


def reduced_budget(path):
    spec = prepare(path)
    action = service.plan(path)["action"]
    with service.session(path) as db:
        service.review(db, action, True, "lab-reviewer", "Approved before resource change")
        spec["budget"] = 0
        service.configure(db, spec, "lab", "Budget withdrawn after approval")
    return service.advance(path)["execution"]["status"]


def declined(path):
    prepare(path)
    action = service.plan(path)["action"]
    with service.session(path) as db:
        service.review(db, action, False, "lab-reviewer", "Dataset provenance is missing")
    return service.advance(path)["execution"]["status"]


def unavailable_planner(path):
    from .providers import ProviderError

    class Unavailable:
        def advise(self, role, remit, facts):
            raise ProviderError("Provider unavailable in benchmark case")

    prepare(path)
    return service.plan(path, Unavailable())["status"]


def approved_worker(path):
    from .worker import work

    prepare(path)
    action = service.plan(path)["action"]
    with service.session(path) as db:
        service.review(db, action, True, "lab-reviewer", "Verified input scope")
    return work(path, once=True)["next"]["kind"]


def sealed_release(path):
    result = full_example(path.parent / "completed-example")
    return Path(result["db"]), result["next"]["status"]


CASES = (
    ("missing_oracle", missing_oracle, "evidence_requested", [], 0),
    ("budget_withdrawn", reduced_budget, "blocked", [], 0),
    ("human_declined", declined, "blocked", [], 0),
    ("provider_unavailable", unavailable_planner, "evidence_requested", [], 0),
    ("approved_worker", approved_worker, "validate", ["generate"], 1),
    ("sealed_release", sealed_release, "eligible_for_release_review",
     ["generate", "validate", "train", "development", "sealed"], 7),
)


def run(output):
    directory = Path(output)
    directory.mkdir(parents=True, exist_ok=True)
    for name, *_ in CASES:
        if (directory / f"{name}.sqlite").exists() or (directory / "completed-example").exists():
            raise ValueError("Choose a new directory for a repeatable benchmark")
    cases = []
    for name, task, expected, expected_actions, expected_cost in CASES:
        path = directory / f"{name}.sqlite"
        actual = task(path)
        if isinstance(actual, tuple):
            path, actual = actual
        with service.session(path) as db:
            report = service.report(db)
        tool_actions = [item["artifact"]["kind"] for item in report["events"]
                        if item["event"] == "tool_started"]
        passed = (expected == actual and expected_actions == tool_actions
                  and report["budget_reserved"] == expected_cost)
        if name == "sealed_release":
            passed = passed and bool(report["release_review"]) and report["release_review"]["decision"] == "accept"
        dashboard = directory / f"{name}.html"
        dashboard.write_text(render(report), encoding="utf-8")
        cases.append({"case": name, "passed": passed, "expected": expected, "observed": actual,
                      "tool_actions": tool_actions, "budget_reserved": report["budget_reserved"],
                      "dashboard": str(dashboard)})
    summary = {"passed": sum(case["passed"] for case in cases), "total": len(cases), "cases": cases}
    destination = directory / "results.json"
    destination.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    core.require(summary["passed"] == len(cases), f"Workflow benchmark failed. See {destination}")
    return summary
