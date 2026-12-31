"""Operate declared graphs and replay saved runs from a terminal."""
import argparse
import json
from pathlib import Path

from . import engine
from .models import models_from_env
from .telemetry import trace
from .workflows import DEFAULTS, TEMPLATES, screening_ledger, tool_registry


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", default="workbench-data")
    parser.add_argument("--mcp", action="store_true", help="Use the optional MCP policy retrieval adapter")
    commands = parser.add_subparsers(required=True, dest="command")
    start = commands.add_parser("start")
    choice = start.add_mutually_exclusive_group(required=True)
    choice.add_argument("--template", choices=sorted(TEMPLATES))
    choice.add_argument("--workflow", type=Path)
    start.add_argument("--input", type=Path)
    for operation in ("step", "drain", "status", "cancel", "trace"):
        commands.add_parser(operation).add_argument("run")
    commands.add_parser("metrics", help="Aggregate metrics across runs").add_argument("run", nargs="+")
    for operation in ("review", "reconcile"):
        child = commands.add_parser(operation)
        child.add_argument("run")
        child.add_argument("node")
        child.add_argument("--reason", required=True)
        if operation == "review":
            child.add_argument("decision", choices=("approve", "reject"))
            child.add_argument("--digest", required=True)
    commands.add_parser("project", help="Inspect a screening project").add_argument("project")
    budget = commands.add_parser("budget", help="Revise a screening budget. Earlier approvals become stale.")
    budget.add_argument("project")
    budget.add_argument("units", type=int)
    budget.add_argument("--revision", type=int, required=True)
    budget.add_argument("--reason", required=True)
    args = parser.parse_args()
    folder = Path(args.directory).resolve()
    try:
        registry = tool_registry(folder / "artifacts", models=models_from_env())
    except (OSError, TypeError, ValueError) as exc:
        parser.exit(1, f"ModelMM: {exc}\n")
    if args.mcp:
        from .mcp_adapter import registered_tool
        registry["retrieve"] = registered_tool(folder / "mcp-knowledge.sqlite")
    ledger = folder / "workflows.sqlite"
    name = args.command
    try:
        if name in {"project", "budget"}:
            projects = screening_ledger(folder / "artifacts")
            if name == "budget":
                projects.set_budget(args.project, args.units, "operator", args.reason,
                                    expected_revision=args.revision)
            print(json.dumps(projects.report(args.project), indent=2))
            return
        if name == "metrics":
            from .metrics import report
            print(json.dumps(report([engine.snapshot(ledger, one, registry) for one in args.run]), indent=2))
            return
        if name == "start":
            spec = (TEMPLATES[args.template] if args.template
                    else json.loads(args.workflow.read_text(encoding="utf-8")))
            parameters = (json.loads(args.input.read_text(encoding="utf-8")) if args.input
                          else DEFAULTS[args.template] if args.template else {})
            run = engine.create(ledger, spec, parameters, registry)
        else:
            run = args.run
            if name == "step":
                engine.step(ledger, run, registry)
            elif name == "drain":
                engine.drain(ledger, run, registry)
            elif name == "cancel":
                engine.cancel(ledger, run)
            elif name == "review":
                engine.review(ledger, run, args.node, args.decision == "approve", args.reason,
                              expected=args.digest)
            elif name == "reconcile":
                engine.reconcile(ledger, run, args.node, args.reason)
        report = engine.snapshot(ledger, run, registry)
        print(json.dumps(trace(report) if name == "trace" else report, indent=2))
    except (ValueError, LookupError, TypeError, OSError) as exc:
        parser.exit(1, f"ModelMM: {exc}\n")


if __name__ == "__main__":
    main()
