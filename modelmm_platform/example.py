"""Offline examples use the same agents, approvals and adapter runner."""
import json
from pathlib import Path
import sqlite3

from demo import configuration

from . import service
from .web import render


def run(output, interactive=False):
    directory = Path(output)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "platform.sqlite"
    try:
        with path.open("xb"):
            pass
    except FileExistsError as exc:
        raise ValueError("Choose a new output directory for a fresh example") from exc
    actor = "demo-operator"
    spec = configuration("support")
    spec["training_slots"] = 1
    spec["tools"]["train"]["cost"] = 3
    (directory / "scenario.json").write_text(json.dumps(spec, indent=2), encoding="utf-8")
    try:
        with service.session(path) as db:
            revision = service.configure(db, spec, actor, "Synthetic support-ticket workflow")
            for check in sorted(service.CHECKS):
                service.attest(db, actor, check, True, f"synthetic-fixture/{check}",
                               expected_revision=revision)
        next_action = service.plan(path)
        if not interactive:
            for kind in ("generate", "validate", "train", "development", "sealed"):
                if next_action.get("kind") != kind:
                    raise RuntimeError(f"Expected {kind}: {next_action}")
                with service.session(path) as db:
                    service.review(db, next_action["action"], True, actor, "Synthetic demo review")
                step = service.advance(path)
                if step["execution"].get("state") != "done":
                    raise RuntimeError(step)
                next_action = step["next"]
            with service.session(path) as db:
                service.release_review(db, actor, "accept", "Synthetic demonstration only")
        with service.session(path) as db:
            report = service.report(db)
    except sqlite3.Error as exc:
        raise ValueError(f"Demo database error: {exc}") from exc
    html = directory / "dashboard.html"
    html.write_text(render(report), encoding="utf-8")
    return {"db": str(path), "dashboard": str(html), "next": next_action,
            "release_review": report["release_review"]}
