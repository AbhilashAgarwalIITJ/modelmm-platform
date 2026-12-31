"""Dependency-free supervised fine-tuning reference on a tiny next-token model.

Input is a matched dataset manifest with explicit family partitions. Prediction
uses a bag of prompt tokens to estimate the next token from a small label set.
"""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import statistics
import sys
import time

import modelmm as core

from . import service
from .web import render

CLASSES = ("billing", "account", "technical")


def corpus(phases=("train", "development", "sealed")):
    signals = {"billing": ("invoice", "refund", "charge"),
               "account": ("password", "login", "profile"),
               "technical": ("crash", "error", "install")}
    partitions = {}
    for phase in phases:
        rows = []
        for label, terms in signals.items():
            for family in range(5):
                for index, signal in enumerate(terms):
                    rows.append({"id": f"{phase}-{label}-{family}-{index}",
                                 "family": f"{phase}-{label}-{family}", "category": label,
                                 "prompt": f"route {signal} for {phase} workspace-{family} case-{index}",
                                 "target": label, "suite": "quality", "critical": index == 0})
                rows.append({"id": f"{phase}-{label}-{family}-retention",
                             "family": f"{phase}-{label}-{family}", "category": label,
                             "prompt": f"known {label} retention {phase} workspace-{family}",
                             "target": label, "suite": "retention", "critical": True})
        partitions[phase] = rows
    return partitions


def features(prompt):
    return Counter(prompt.casefold().split())


def predict(weights, counts):
    return [sum(weights.get(word, (0, 0, 0))[i] * count
                for word, count in counts.items()) for i in range(len(CLASSES))]


def fit(baseline, rows, epochs=24, rate=0.16):
    weights = {key: list(vector) for key, vector in baseline.items()}
    for _ in range(epochs):
        for row in rows:
            tokens = features(row["prompt"])
            scores = predict(weights, tokens)
            shift = max(scores)
            probabilities = [math.exp(value - shift) for value in scores]
            total = sum(probabilities)
            gradient = [float(label == row["target"]) - p / total
                        for label, p in zip(CLASSES, probabilities)]
            for token, count in tokens.items():
                vector = weights.setdefault(token, [0.0] * len(CLASSES))
                for index, delta in enumerate(gradient):
                    vector[index] += rate * count * delta
    return weights


def artifact(directory, value):
    identity = core.fingerprint(value)
    path = directory / f"{identity}.json"
    if not path.exists():
        with path.open("x", encoding="utf-8") as file:
            file.write(core.encode(value))
    return identity


def load_artifact(directory, identity):
    core.require(isinstance(identity, str) and len(identity) == 64
                 and all(char in "0123456789abcdef" for char in identity), "Invalid artifact ID")
    data = core.load(directory / f"{identity}.json")
    core.require(core.fingerprint(data) == identity, "Artifact contents changed")
    return data


def validate(rows):
    core.require(bool(rows), "Need a training dataset")
    core.require(all(isinstance(row["prompt"], str) and row["prompt"].strip()
                     and row["target"] in CLASSES and isinstance(row["id"], str) for row in rows),
                 "Invalid training row")
    core.require(len({row["id"] for row in rows}) == len(rows), "Duplicate training ID")
    core.require(len({row["prompt"].casefold() for row in rows}) == len(rows), "Duplicate training prompt")
    core.require({row["target"] for row in rows} == set(CLASSES), "Training is missing a class")


def score(weights, row):
    tokens = features(row["prompt"])
    before = time.perf_counter_ns()
    logits = predict(weights, tokens)
    result = CLASSES[max(range(len(CLASSES)), key=logits.__getitem__)]
    return str(int(result == row["target"])), max(1, time.perf_counter_ns() - before)


def evaluate(rows, baseline, candidate):
    suites = {"quality": [], "retention": []}
    times = ([], [])
    critical = 0
    for row in rows:
        base_pass, base_time = score(baseline, row)
        candidate_pass, candidate_time = score(candidate, row)
        times[0].append(base_time)
        times[1].append(candidate_time)
        suites[row["suite"]].append({name: row[name] for name in ("id", "family", "category")} |
                                   {"baseline": base_pass, "candidate": candidate_pass})
        critical += int(row["critical"] and base_pass == "1" and candidate_pass == "0")
    return {"quality": suites["quality"], "retention": {"routing": suites["retention"]},
            "new_critical_failures": critical,
            "p95_latency_ratio": statistics.quantiles(times[1], n=20)[-1] /
            statistics.quantiles(times[0], n=20)[-1]}


def adapter(directory, request):
    action = request["action"]
    families = set(request["families"])
    if action == "generate":
        rows = core.load(directory.parent / "inputs" / "train.json")
        core.require({row["family"] for row in rows} == families, "Training family selection changed")
        return {"dataset": artifact(directory, rows)}
    if action in {"validate", "train"}:
        dataset = request["dataset"]
        rows = load_artifact(directory, dataset)
        core.require({row["family"] for row in rows} == families, "Training partition mismatch")
        validate(rows)
        if action == "validate":
            return {"dataset": dataset, "accepted": True, "validation":
                    artifact(directory, {"dataset": dataset, "rows": len(rows), "checks": "router-v1"})}
        validation = load_artifact(directory, request["validation"])
        core.require(validation["dataset"] == dataset, "Validation evidence refers to another dataset")
        baseline = load_artifact(directory, request["baseline"])
        candidate = artifact(directory, fit(baseline, rows))
        return {"dataset": dataset, "candidate": candidate}
    core.require(action in {"development", "sealed"}, "Unknown reference action")
    data = core.load(directory.parent / "inputs" / f"{action}.json")
    core.require({row["family"] for row in data} == families, "Evaluation family selection changed")
    baseline = load_artifact(directory, request["baseline"])
    candidate = load_artifact(directory, request["candidate"])
    return {"baseline": request["baseline"], "candidate": request["candidate"],
            **evaluate(data, baseline, candidate)}


def initialize(output):
    directory = Path(output).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "platform.sqlite"
    try:
        with path.open("xb"):
            pass
    except FileExistsError as exc:
        raise ValueError("Choose a new directory for the reference run") from exc
    artifacts = directory / "artifacts"
    artifacts.mkdir()
    inputs = directory / "inputs"
    inputs.mkdir()
    partitions = corpus()
    for phase, rows in partitions.items():
        (inputs / f"{phase}.json").write_text(core.encode(rows), encoding="utf-8")
    base_rows = [{"prompt": f"known {label}", "target": label} for label in CLASSES]
    baseline = artifact(artifacts, fit({}, base_rows, epochs=32))
    spec = {"baseline": baseline, "budget": 9, "training_slots": 1, "min_families": 5,
            "min_gain": 0.10, "max_retention_drop": 0.02, "max_latency_ratio": 10.0,
            "families": {key: sorted({row["family"] for row in rows}) for key, rows in partitions.items()},
            "tools": {kind: {"command": [sys.executable, "-m", "modelmm_platform.reference",
                                        "--adapter", str(artifacts)],
                             "cost": 3 if kind == "train" else 1, "timeout": 20}
                      for kind in ("generate", "validate", "train", "development", "sealed")}}
    (directory / "scenario.json").write_text(json.dumps(spec, indent=2), encoding="utf-8")
    with service.session(path) as db:
        revision = service.configure(db, spec, "reference-operator", "CPU ticket-routing project")
        references = {
            "gates": "scenario.json: fixed quality, retention and latency thresholds",
            "holdout": "inputs/sealed.json: independent family IDs in a controlled fixture",
            "rights": "Generated fixture produced by ModelMM reference.py",
            "oracle": "Fixture target token and exact-match oracle",
            "recipe": "reference.py: fixed supervised cross-entropy updates",
            "leakage": "Distinct partition families and exact-prompt validation; shared vocabulary is intentional",
        }
        for check, reference in references.items():
            service.attest(db, "reference-operator", check, True, reference, expected_revision=revision)
    return path


def run(output, interactive=False):
    path = initialize(output)
    proposal = service.plan(path)
    if not interactive:
        for kind in ("generate", "validate", "train", "development", "sealed"):
            core.require(proposal.get("kind") == kind, f"Reference stopped at {proposal}")
            with service.session(path) as db:
                service.review(db, proposal["action"], True, "reference-operator",
                               "Opt-in approval for local CPU example")
            step = service.advance(path)
            core.require(step["execution"].get("state") == "done", f"Adapter failed: {step['execution']}")
            proposal = step["next"]
    with service.session(path) as db:
        report = service.report(db)
    dashboard = path.with_name("dashboard.html")
    dashboard.write_text(render(report), encoding="utf-8")
    return {"db": str(path), "dashboard": str(dashboard), "next": proposal,
            "artifacts": str(path.parent / "artifacts")}


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--adapter", required=True, type=Path)
    options = args.parse_args()
    print(core.encode(adapter(options.adapter, json.load(sys.stdin))))
