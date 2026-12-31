"""Durable scenario memory, agent coordination and human review."""
from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime, timezone
import json
import time

import modelmm as core

from .agents import deliberate

CHECKS = frozenset({"rights", "leakage", "recipe", "oracle", "holdout", "gates"})


@contextmanager
def session(path):
    with core.database(path) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS platform_events(
            id INTEGER PRIMARY KEY, revision INTEGER NOT NULL,
            time TEXT NOT NULL, actor TEXT NOT NULL, event TEXT NOT NULL,
            artifact TEXT NOT NULL)""")
        yield db


def record(db, revision, actor, event, artifact):
    return db.execute("""INSERT INTO platform_events(revision, time, actor, event, artifact)
        VALUES (?, ?, ?, ?, ?)""", (revision, datetime.now(timezone.utc).isoformat(),
                                    actor, event, core.encode(artifact))).lastrowid


def events(db, revision=None):
    if revision is None:
        rows = db.execute("SELECT * FROM platform_events ORDER BY id")
    else:
        rows = db.execute("SELECT * FROM platform_events WHERE revision=? ORDER BY id", (revision,))
    return [{**dict(row), "artifact": json.loads(row["artifact"])} for row in rows]


def configure(db, spec, actor, reason):
    core.require(not any(item["event"] == "release_review" for item in events(db)),
                 "Release review closed this project. Configure a new database for another cycle.")
    slots = spec.get("training_slots")
    core.require(type(slots) is int and slots >= 0, "Supply nonnegative integer training_slots")
    if "candidate" in spec:
        core.check_artifact(spec["candidate"])
    revision = core.configure(db, spec, reason)
    record(db, revision, actor, "scenario", {"reason": reason, "spec_fingerprint": core.fingerprint(spec)})
    return revision


def attest(db, actor, check, passed, reference, *, expected_revision):
    core.require(check in CHECKS and type(passed) is bool and reference.strip(),
                 "Supply a known attestation and an evidence reference")
    revision, _ = core.current(db)
    core.require(revision == expected_revision, "Scenario changed. Inspect it before attesting.")
    ledger = core.actions(db)
    core.require(not any(a["state"] == "running" for a in ledger), "Wait for the running tool")
    core.require(not any(a["kind"] == "sealed" and a["state"] in {"done", "failed"} for a in ledger),
                 "Attestations are frozen after sealed evaluation")
    db.execute("UPDATE actions SET state='stale' WHERE state IN ('pending','approved')")
    return record(db, revision, actor, "attestation", {"check": check, "passed": passed,
                                                         "reference": reference})


def planning_snapshot(db):
    revision, spec, history, done, spent = core.context(db)
    plan = core.next_step(db)
    if plan["status"] != "propose":
        return plan, None
    core.require(type(spec.get("training_slots")) is int, "Configure training_slots for multi-agent planning")
    recent = events(db, revision)
    checks = dict.fromkeys(sorted(CHECKS), False)
    evidence_refs = {}
    for event in recent:
        if event["event"] == "attestation":
            evidence = event["artifact"]
            checks[evidence["check"]] = evidence["passed"]
            evidence_refs[evidence["check"]] = event["id"]
    consumed_slots = sum(row["kind"] == "train" and row["state"] in {"running", "done", "failed"}
                         for row in history)
    development = done.get("development", {})
    facts = {"stage": plan["kind"], "checks": checks, "validated": "validate" in done,
             "development_passed": development.get("passed", False),
             "development_adequate": bool(development.get("quality", {}).get("adequate")) and
             all(suite["adequate"] for suite in development.get("retention", {}).values()),
             "remaining": spec["budget"] - spent, "cost": spec["tools"][plan["kind"]]["cost"],
             "slots_remaining": max(0, spec["training_slots"] - consumed_slots)}
    # A provider call releases the database lock. Compare the underlying evidence and
    # plan again before committing a proposal so stale advice cannot authorize work.
    return plan, (revision, core.fingerprint([spec, history, evidence_refs]), facts, evidence_refs)


def plan(path, provider=None):
    with session(path) as db:
        suggested, snapshot = planning_snapshot(db)
    if snapshot is None:
        return suggested
    revision, _, facts, references = snapshot
    findings = deliberate(facts, provider)
    with session(path) as db:
        _, latest = planning_snapshot(db)
        if latest != snapshot:
            return {"status": "scenario_changed"}
        trace = [asdict(finding) for finding in findings]
        status = "evidence_requested" if any(item.decision == "hold" for item in findings) else "await_review"
        trace_id = record(db, revision, "supervisor", "deliberation", {
            "stage": facts["stage"], "status": status, "findings": trace,
            "facts": facts, "attestations": references})
        if status == "evidence_requested":
            return {"status": status, "trace": trace_id, "findings": trace}
        proposal = core.propose(db)
        _, spec, history, done, _ = core.context(db)
        action = history[-1]
        request = core.tool_request(action, spec, done)
        preview = {key: value for key, value in request.items() if key != "families"}
        preview["family_count"] = len(request["families"])
        preview["cost"] = action["cost"]
        record(db, revision, "supervisor", "proposal", {
            "action": action["id"], "trace": trace_id, "request_digest": core.fingerprint(request),
            "preview": preview})
        return {**proposal, "trace": trace_id}


def proposal_record(db, action):
    revision, _ = core.current(db)
    proposal = next((event for event in reversed(events(db, revision))
                     if event["event"] == "proposal" and event["artifact"]["action"] == action), None)
    core.require(proposal is not None, "A current multi-agent proposal is required")
    return proposal


def review(db, action, approve, actor, reason):
    proposal = proposal_record(db, action)
    core.review(db, action, approve, reason)
    record(db, proposal["revision"], actor, "approved" if approve else "rejected", {
        "action": action, "trace": proposal["artifact"]["trace"], "reason": reason})


def worker_guard(db, action):
    proposal = proposal_record(db, action["id"])
    _, spec, _, done, _ = core.context(db)
    request_digest = proposal["artifact"].get("request_digest")
    if request_digest is not None:
        core.require(core.fingerprint(core.tool_request(action, spec, done)) == request_digest,
                     "Approved tool arguments changed")
    approved = any(event["event"] == "approved" and event["artifact"]["action"] == action["id"]
                   for event in events(db, action["revision"]))
    core.require(approved, "The multi-agent proposal requires a recorded human approval")
    record(db, action["revision"], "worker", "tool_started", {"action": action["id"], "kind": action["kind"]})


def advance(path, provider=None, *, expected_action=None):
    def guard(db, action):
        core.require(expected_action is None or expected_action == action["id"],
                     "The approved action changed. Reload the dashboard.")
        worker_guard(db, action)

    started = time.monotonic()
    result = core.execute(path, guard=guard)
    if "state" in result:
        with session(path) as db:
            action = next(row for row in core.actions(db) if row["id"] == result["action"])
            record(db, action["revision"], "worker", "tool_completed", {
                "action": action["id"], "state": result["state"],
                "elapsed_ms": round((time.monotonic() - started) * 1000)})
    return {"execution": result, "next": plan(path, provider)}


def release_review(db, actor, decision, reason):
    revision, _ = core.current(db)
    core.require(decision in {"accept", "retain"}, "Choose accept or retain")
    core.require(core.next_step(db)["status"] == "eligible_for_release_review",
                 "A passing sealed evaluation in the current revision is required")
    sealed = next(row for row in core.actions(db) if row["kind"] == "sealed" and row["revision"] == revision)
    proposal_record(db, sealed["id"])
    history = events(db)
    core.require(any(event["event"] == "tool_started" and event["artifact"]["action"] == sealed["id"]
                     for event in history), "The sealed evaluation must run through the governed worker")
    core.require(not any(event["event"] == "release_review" for event in history),
                 "The release review is already recorded")
    return record(db, revision, actor, "release_review", {
        "decision": decision, "reason": reason, "sealed_action": sealed["id"]})


def report(db):
    result = core.inspect(db)
    result["events"] = events(db)
    result["release_review"] = next((item["artifact"] for item in reversed(result["events"])
                                     if item["event"] == "release_review"), None)
    revision, spec = core.current(db)
    result["training_slots"] = spec.get("training_slots")
    result["training_slots_reserved"] = sum(
        row["kind"] == "train" and row["state"] in {"running", "done", "failed"}
        for row in result["history"])
    result["attestations"] = {item["artifact"]["check"]: item["artifact"]
                              for item in result["events"]
                              if item["revision"] == revision and item["event"] == "attestation"}
    return result
