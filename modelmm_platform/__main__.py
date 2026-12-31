"""ModelMM multi-agent command line interface."""
import argparse
import getpass
import json
from pathlib import Path
import sqlite3
import sys

import modelmm as core

from . import service
from .providers import ChatProvider


def nonempty(value):
    if not value.strip() or len(value) > 2000:
        raise argparse.ArgumentTypeError("Enter between 1 and 2000 characters")
    return value.strip()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="platform.sqlite")
    parser.add_argument("--actor", default=getpass.getuser(), type=nonempty)
    commands = parser.add_subparsers(dest="command", required=True)
    config = commands.add_parser("configure")
    config.add_argument("file")
    config.add_argument("--reason", required=True, type=nonempty)
    restore = commands.add_parser("restore")
    restore.add_argument("revision", type=int)
    restore.add_argument("--reason", required=True, type=nonempty)
    attest = commands.add_parser("attest")
    attest.add_argument("check", choices=sorted(service.CHECKS))
    attest.add_argument("--revision", required=True, type=int)
    attest.add_argument("--reference", required=True, type=nonempty)
    attest.add_argument("--withdraw", action="store_true")
    for name in ("approve", "reject", "resolve-failed"):
        review = commands.add_parser(name)
        review.add_argument("action", type=int)
        review.add_argument("--reason", required=True, type=nonempty)
    for name in ("plan", "advance", "serve", "worker"):
        cmd = commands.add_parser(name)
        cmd.add_argument("--llm", action="store_true")
        if name == "serve":
            cmd.add_argument("--port", type=int, default=8095)
            cmd.add_argument("--review-only", action="store_true")
        if name == "worker":
            cmd.add_argument("--once", action="store_true")
    release = commands.add_parser("release-review")
    release.add_argument("decision", choices=("accept", "retain"))
    release.add_argument("--reason", required=True, type=nonempty)
    commands.add_parser("status")
    commands.add_parser("dashboard").add_argument("file")
    demo = commands.add_parser("demo")
    demo.add_argument("--output", default="platform-demo")
    demo.add_argument("--interactive", action="store_true")
    reference = commands.add_parser("reference")
    reference.add_argument("--output", default="reference-run")
    mode = reference.add_mutually_exclusive_group(required=True)
    mode.add_argument("--interactive", action="store_true")
    mode.add_argument("--approve-example", action="store_true")
    benchmark = commands.add_parser("benchmark")
    benchmark.add_argument("--output", default="benchmark-output")
    args = parser.parse_args(argv)
    name = args.command
    provider = ChatProvider.from_env() if getattr(args, "llm", False) else None
    if name == "demo":
        from .example import run
        return run(args.output, args.interactive)
    if name == "reference":
        from .reference import run
        return run(args.output, args.interactive)
    if name == "benchmark":
        from .benchmark import run
        return run(args.output)
    if name == "worker":
        from .worker import work
        return work(args.db, provider, once=args.once)
    if name == "plan":
        return service.plan(args.db, provider)
    if name == "advance":
        return service.advance(args.db, provider)
    if name == "serve":
        from .web import serve
        serve(args.db, args.actor, args.port, provider, review_only=args.review_only)
        return None
    with service.session(args.db) as db:
        if name == "configure":
            return {"revision": service.configure(db, core.load(args.file), args.actor, args.reason)}
        if name == "restore":
            row = db.execute("SELECT spec FROM revisions WHERE id=?", (args.revision,)).fetchone()
            core.require(row is not None, "Unknown revision")
            return {"revision": service.configure(db, json.loads(row["spec"]), args.actor,
                                                   f"Restore revision {args.revision}: {args.reason}")}
        if name == "attest":
            return {"event": service.attest(db, args.actor, args.check, not args.withdraw,
                                           args.reference, expected_revision=args.revision)}
        if name in {"approve", "reject"}:
            service.review(db, args.action, name == "approve", args.actor, args.reason)
            return {"action": args.action, "decision": name}
        if name == "resolve-failed":
            revision, _ = core.current(db)
            core.require(db.execute("UPDATE actions SET state='failed', result=? "
                                    "WHERE id=? AND state='running'",
                                    (core.encode({"operator_resolution": args.reason}),
                                     args.action)).rowcount == 1, "Action is not running")
            return {"event": service.record(db, revision, args.actor, "resolved_failed",
                                            {"action": args.action, "reason": args.reason})}
        if name == "release-review":
            return {"event": service.release_review(db, args.actor, args.decision, args.reason)}
        report = service.report(db)
    if name == "dashboard":
        from .web import render
        Path(args.file).write_text(render(report), encoding="utf-8")
        return {"dashboard": args.file}
    return report


if __name__ == "__main__":
    try:
        output = main()
        if output is not None:
            print(json.dumps(output, indent=2, allow_nan=False))
    except (OSError, sqlite3.Error, ValueError, TypeError, KeyError) as exc:
        sys.exit(f"ModelMM: {exc}")
