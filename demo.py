"""Run a synthetic project from dataset generation to sealed evaluation."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
TOOLS = ("generate", "validate", "train", "development", "sealed")


def fixtures(names, improved):
    return [{"id": f"{family}-{index}", "family": family,
             "category": family.split("-")[0], "baseline": "1" if index < 5 else "0",
             "candidate": "1" if index < (7 if improved else 5) else "0"}
            for family in names for index in range(10)]


def adapter():
    request = json.load(sys.stdin)
    action = request["action"]
    if action == "generate":
        return {"dataset": "synthetic-training-examples:v1"}
    if action == "validate":
        return {"dataset": request["dataset"], "validation": "synthetic-validation:v1", "accepted": True}
    if action == "train":
        return {"dataset": request["dataset"], "candidate": "synthetic-checkpoint:v1"}
    return {"candidate": request["candidate"], "baseline": request["baseline"],
            "quality": fixtures(request["families"], True),
            "retention": {"general": fixtures(request["families"], False)},
            "new_critical_failures": 0, "p95_latency_ratio": 1.02}


def configuration(topic):
    return {
        "baseline": f"{topic}-baseline", "budget": 9, "min_families": 4,
        "min_gain": 0.03, "max_retention_drop": 0.02, "max_latency_ratio": 1.1,
        "families": {split: [f"{category}-{split}-{i}" for category in ("core", "edge") for i in range(5)]
                     for split in ("train", "development", "sealed")},
        "weights": {"core": 3, "edge": 1},
        "tools": {kind: {"command": [sys.executable, str(ROOT / "demo.py"), "--adapter"],
                         "cost": 3 if kind == "train" else 1, "timeout": 10}
                  for kind in TOOLS},
    }


def run(output, topic):
    directory = Path(output)
    directory.mkdir(parents=True, exist_ok=True)
    db = directory / "modelmm.sqlite"
    if db.exists():
        raise SystemExit("Choose a new demo output directory to start a fresh project")
    config = directory / "scenario.json"
    config.write_text(json.dumps(configuration(topic), indent=2), encoding="utf-8")

    def command(*args):
        return json.loads(subprocess.check_output(
            [sys.executable, str(ROOT / "modelmm.py"), "--db", str(db), *map(str, args)], text=True))

    command("configure", config, "--reason", "Synthetic workflow demonstration")
    plan = command("plan")
    for kind in TOOLS:
        if plan["kind"] != kind:
            raise RuntimeError(f"Expected {kind}, got {plan}")
        command("approve", plan["action"], "--reason", "Demonstration approval for synthetic tool")
        step = command("advance")
        if step["execution"]["state"] != "done":
            raise RuntimeError(step)
        plan = step["next"]
    if plan["status"] != "eligible_for_release_review":
        raise RuntimeError(plan)
    print(json.dumps({"decision": plan, **command("dashboard", directory / "dashboard.html")}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adapter", action="store_true")
    parser.add_argument("--output", default="demo-output")
    parser.add_argument("--topic", default="support")
    args = parser.parse_args()
    if args.adapter:
        print(json.dumps(adapter()))
    else:
        run(args.output, args.topic)
