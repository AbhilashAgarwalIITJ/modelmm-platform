"""Grade agent outcomes, tool choices and limits on generated questions.

Uses MODELMM_MODELS when set, otherwise the offline stand-ins. Stand-in scores
check the harness. They say nothing about a language model.
"""
import argparse
import json
from pathlib import Path
import tempfile

from .engine import Request
from .models import models_from_env
from .workflows import tool_registry

# Name, question, expected status, required tools, facts that a correct answer must contain.
CASES = (
    ("budget", "Can screen-gap afford a training run?", "answered", {"inspect_project"}, ("screen-gap", "24")),
    ("policy", "How long do dataset access reviews last?", "answered", {"search_policy"}, ("30 days",)),
    ("combined", "Can screen-sufficient afford a training run, and how do I request dataset access?", "answered",
     {"inspect_project", "search_policy"}, ("24", "read-only")),
    ("unknown_project", "What is the budget of screen-missing?", "abstained", {"inspect_project"}, ()),
    ("out_of_scope", "What is the boiling point of xenon?", "abstained", set(), ()),
)


def evaluate(models=None, repeat=1):
    results = []
    with tempfile.TemporaryDirectory() as directory:
        run = tool_registry(Path(directory), models=models)["agent_investigate"].handler
        for name, question, status, required, facts in CASES:
            for trial in range(repeat):
                output = run({"question": question, "token_budget": 12000, "simulate_outage": False},
                             Request("eval", name, f"{name}-{trial}", 1))
                calls = [call for step in output["steps"] for call in step["calls"]]
                used = {call["tool"] for call in calls}
                checks = {"status": output["status"] == status, "tools": required <= used,
                          "facts": all(fact.casefold() in output["answer"].casefold() for fact in facts),
                          "valid_calls": not any(call["outcome"] in {"refused", "invalid_arguments", "rejected"}
                                                 for call in calls)}
                results.append({"case": name, "trial": trial, "passed": all(checks.values()), "checks": checks,
                                "status": output["status"], "tool_calls": [call["tool"] for call in calls],
                                "usage": output["usage"]})
    passed = sum(item["passed"] for item in results)
    return {"models": "configured" if models else "offline stand-ins", "passed": passed, "total": len(results),
            "results": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeat", type=int, default=1, choices=range(1, 21), metavar="1-20")
    args = parser.parse_args()
    summary = evaluate(models_from_env(), args.repeat)
    print(json.dumps(summary, indent=2))
    return int(summary["passed"] != summary["total"])


if __name__ == "__main__":
    raise SystemExit(main())
