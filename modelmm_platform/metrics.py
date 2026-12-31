"""Local, payload-free metrics and structured logging over the workflow ledger.

Metrics are derived from the run events already persisted by the engine, so they
add no new storage and leak no payloads. Logs are one JSON object per line with
redaction applied, suitable for a collector without a running service.
"""
import json
import sys
import time

import modelmm as core

from .redaction import scrub
from .telemetry import trace


def aggregate(snapshots):
    """Counts, outcomes and latency percentiles across one or more run snapshots."""
    nodes = {}
    tools = {}
    latencies = []
    runs = 0
    for snapshot in snapshots:
        runs += 1
        timings = {}
        for event in snapshot["events"]:
            node, name = event["node"], event["event"]
            if name == "running":
                timings[node] = event["time_ns"]
            elif node in timings and name in {"succeeded", "failed", "cancelled", "pending"}:
                latencies.append((event["time_ns"] - timings.pop(node)) / 1e6)
        for item in snapshot["nodes"]:
            status = item["status"]
            nodes[status] = nodes.get(status, 0) + 1
            entry = tools.setdefault(item["tool"], {"runs": 0, "succeeded": 0, "failed": 0})
            if status in {"succeeded", "failed"}:
                entry["runs"] += 1
                entry[status] += 1
    return {"runs": runs, "nodes": dict(sorted(nodes.items())),
            "tools": dict(sorted(tools.items())), "latency_ms": percentiles(latencies)}


def percentiles(values):
    if not values:
        return {"count": 0}
    ordered = sorted(values)

    def at(fraction):
        return round(ordered[min(len(ordered) - 1, int(fraction * len(ordered)))], 3)

    return {"count": len(ordered), "p50": at(0.5), "p90": at(0.9), "p99": at(0.99), "max": round(ordered[-1], 3)}


def agent_cost(snapshots):
    """Token and cost totals from agent and team results in the snapshots."""
    totals = {"model_requests": 0, "input_tokens": 0, "output_tokens": 0, "cost_microusd": 0}
    for snapshot in snapshots:
        for item in snapshot["nodes"]:
            usage = (item.get("result") or {}).get("usage")
            if isinstance(usage, dict):
                for key in totals:
                    totals[key] += usage.get(key, 0)
    return totals


class Log:
    """Structured JSON-lines logger. Every record is redacted before it is written."""

    def __init__(self, stream=None, clock=time.time):
        self.stream = stream if stream is not None else sys.stderr
        self.clock = clock

    def emit(self, level, event, **fields):
        clean, _ = scrub(fields)
        record = {"time": round(self.clock(), 3), "level": level, "event": event, **clean}
        self.stream.write(json.dumps(record, sort_keys=True, allow_nan=False) + "\n")
        self.stream.flush()
        return record

    def info(self, event, **fields):
        return self.emit("info", event, **fields)

    def error(self, event, **fields):
        return self.emit("error", event, **fields)


def report(snapshots):
    """A full operational report: counts, latency, agent cost and an OTLP trace per run."""
    return {"metrics": aggregate(snapshots), "agent_usage": agent_cost(snapshots),
            "traces": [trace(snapshot) for snapshot in snapshots]}
