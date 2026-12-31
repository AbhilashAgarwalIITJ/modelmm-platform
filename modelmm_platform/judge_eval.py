"""Calibrate the bundled judge against labeled agent answers and report grounding."""
import json
from pathlib import Path
import tempfile

from .engine import Request
from .judge import KeywordJudge, judge_cases
from .workflows import tool_registry

# Reuse the agent cases, with expected points and a human acceptability label.
CASES = (
    {"name": "budget", "question": "Can screen-gap afford a training run?",
     "expects": ["screen-gap", "units", "training"], "acceptable": 1},
    {"name": "policy", "question": "How long do dataset access reviews last?",
     "expects": ["30", "days"], "acceptable": 1},
    {"name": "combined", "question": "Can screen-sufficient afford training and how do I request dataset access?",
     "expects": ["units", "read-only", "owner"], "acceptable": 1},
    {"name": "unknown", "question": "What is the budget of screen-missing?", "expects": [], "acceptable": 0},
    {"name": "out_of_scope", "question": "What is the boiling point of xenon?", "expects": [], "acceptable": 0},
)


def run():
    with tempfile.TemporaryDirectory() as directory:
        investigate = tool_registry(Path(directory))["agent_investigate"].handler

        def runner(case):
            return investigate({"question": case["question"], "token_budget": 12000, "simulate_outage": False},
                               Request("judge", case["name"], case["name"], 1))

        return judge_cases(CASES, runner, KeywordJudge())


if __name__ == "__main__":
    summary = run()
    print(json.dumps(summary, indent=2))
    raise SystemExit(0 if summary["trustworthy"] else 1)
