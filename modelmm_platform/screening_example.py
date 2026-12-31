"""Two generated CPU projects for the screening workbench exercises.

The "existing" checkpoints are fitted here from generated tickets in their own
prior families. They stand in for models that a team already has on disk.
"""
from . import reference

PROJECTS = {"screen-sufficient": ("narrow", "broad"), "screen-gap": ("narrow", "forgetful")}


def checkpoints():
    base = reference.fit({}, [{"prompt": f"known {label}", "target": label}
                              for label in reference.CLASSES], epochs=32)
    prior = reference.corpus(("prior",))["prior"]
    quality = [row for row in prior if row["suite"] == "quality"]
    # Mislabel the retained behavior so this checkpoint learns new work and loses old work.
    rotate = dict(zip(reference.CLASSES, reference.CLASSES[1:] + reference.CLASSES[:1]))
    damaged = [{**row, "target": rotate[row["target"]]} for row in prior if row["suite"] == "retention"]
    return {"baseline": base,
            "narrow": reference.fit(base, [row for row in quality if row["critical"]]),
            "broad": reference.fit(base, prior),
            "forgetful": reference.fit(base, quality + damaged * 3)}


def development():
    return reference.corpus(("development",))["development"]


def scenario(store, selected):
    ids = {name: reference.artifact(store, weights) for name, weights in checkpoints().items()}
    return {"baseline": ids["baseline"], "checkpoints": [{"name": name, "id": ids[name]} for name in selected],
            "families": sorted({row["family"] for row in development()}),
            "min_families": 5, "min_gain": 0.10, "max_retention_drop": 0.02, "max_latency_ratio": 10.0,
            "target_quality": 0.9, "weights": {}, "budget": 24, "training_slots": 1,
            "costs": {"checkpoint": 1, "train": 3}}


def seed(ledger, store):
    """Create the bundled projects once without resetting revisions or spending."""
    def build(selected):
        store.mkdir(exist_ok=True)
        return scenario(store, selected)

    for project, selected in PROJECTS.items():
        ledger.seed(project, lambda: build(selected), "example", "Generated ticket-routing exercise")


def evaluator(store):
    def evaluate(request):
        rows = [row for row in development() if row["family"] in set(request["families"])]
        baseline, candidate = (reference.load_artifact(store, request[key]) for key in ("baseline", "candidate"))
        return {"baseline": request["baseline"], "candidate": request["candidate"],
                **reference.evaluate(rows, baseline, candidate)}
    return evaluate
