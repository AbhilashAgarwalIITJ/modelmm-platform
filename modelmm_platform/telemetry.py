"""Payload-minimized OTLP JSON trace export for the local workflow ledger."""
from hashlib import sha256


def trace(report):
    run = report["run"]
    events = report["events"]
    first = events[0]["time_ns"]
    last = max(first + 1, events[-1]["time_ns"])
    names = {"created", "await_review", "approved", "rejected", "running", "pending", "failed",
             "succeeded", "cancelled", "skipped", "cancellation_requested"}

    def label(key, value):
        return {"key": key, "value": {"stringValue": value}}

    def span_id(value):
        return sha256(value.encode()).hexdigest()[:16]

    root = span_id(run)
    entries = [{"traceId": run, "spanId": root, "name": report["workflow"], "kind": 1,
                "startTimeUnixNano": str(first), "endTimeUnixNano": str(last), "events": []}]
    active = {}
    for event in events:
        node, name, at = event["node"], event["event"], event["time_ns"]
        if name in names:
            tags = [label("workflow.node", node)] if node else []
            entries[0]["events"].append({"timeUnixNano": str(at), "name": name, "attributes": tags})
        if name == "running":
            active[node] = (at, event["sequence"])
        elif node in active and name in {"pending", "failed", "succeeded", "cancelled"}:
            start, seq = active.pop(node)
            entries.append({"traceId": run, "spanId": span_id(f"{run}/{seq}"), "parentSpanId": root,
                            "name": node, "kind": 1, "startTimeUnixNano": str(start),
                            "endTimeUnixNano": str(max(start + 1, at)),
                            "attributes": [label("workflow.outcome", name)],
                            "status": {"code": 2 if name in {"failed", "pending"} else 0}})
    return {"resourceSpans": [{"resource": {"attributes": [
        label("service.name", "modelmm")]}, "scopeSpans": [{
        "scope": {"name": "modelmm.workflow"}, "spans": entries}]}]}
