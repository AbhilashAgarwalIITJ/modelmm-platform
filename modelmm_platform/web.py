"""Local dashboard, JSON audit endpoint and review queue."""
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import secrets
from urllib.parse import parse_qs

from . import service


def value(item):
    return escape(str(item))


def render(report, token=None, review_only=False):
    next_step = report["next"]
    timeline = []
    selected = []
    stats = ""
    proposals = {item["artifact"]["action"]: item["artifact"]
                 for item in report["events"] if item["event"] == "proposal"}
    current = proposals.get(next_step.get("action"), {})
    preview = current.get("preview")
    if preview:
        selected.append(f'<p><strong>Tool request</strong></p><pre>{value(json.dumps(preview, indent=2))}</pre>')
    latest_trace = next((item["id"] for item in reversed(report["events"])
                         if item["event"] == "deliberation" and item["revision"] == report["revision"]), None)
    for item in reversed(report["events"]):
        if item["event"] == "deliberation":
            trace = item["artifact"]
            messages = []
            for msg in trace["findings"]:
                citations = []
                for reference in msg["evidence"]:
                    key = reference.removeprefix("evidence:")
                    attestation = trace["attestations"].get(key) if reference.startswith("evidence:") else None
                    citations.append(f'<a href="#event-{attestation}">{value(reference)}</a>'
                                     if attestation else value(reference))
                messages.append(
                    f'<li><strong>{value(msg["agent"].title())}</strong> · {value(msg["decision"])} '
                    f'<small>{value(msg["source"])}</small><br>{value(msg["note"])}'
                    f'<br><small>{", ".join(citations)}</small></li>')
            card = (f'<details><summary>{value(trace["stage"].title())} · {value(trace["status"].replace("_", " "))}'
                    f' <small>Trace {item["id"]} · Revision {item["revision"]}</small></summary>'
                    f'<ul class="messages">{"".join(messages)}</ul></details>')
            if current.get("trace") == item["id"] or (
                    not current and next_step["status"] == "propose" and trace["status"] == "evidence_requested"
                    and item["id"] == latest_trace):
                selected.append(card.replace("<details>", "<details open>", 1))
            else:
                timeline.append(card)
        else:
            timeline.append(f'<details id="event-{item["id"]}"><summary>{value(item["event"].replace("_", " ").title())} '
                            f'<small>{value(item["actor"])} · {item["id"]}</small></summary>'
                            f'<pre>{value(json.dumps(item["artifact"], indent=2))}</pre></details>')
    for row in reversed(report["history"]):
        result = json.loads(row["result"]) if row["result"] else {}
        if "quality" in result:
            quality = result["quality"]
            gates = "".join(f'<span>{value(key.title())} · {"Pass" if passed else "Fail"}</span>'
                            for key, passed in result["gates"].items())
            stats += (f'<div class="evaluation"><strong>{value(row["kind"].title())} · Action {row["id"]}</strong>'
                      f'<p class="gain">{quality["delta"]:+.1%}</p><p>Paired quality gain across '
                      f'{quality["families"]} families and {quality["tasks"]} tasks</p>'
                      f'<p>95% interval [{quality["lower"]:+.1%}, {quality["upper"]:+.1%}]</p>'
                      f'<div class="gates">{gates}</div></div>')
    controls = ""
    if token:
        action = next_step.get("action", "")
        status = next_step["status"]
        options = {
            "propose": [("plan", "Consult agents")],
            "await_review": [("approve", "Approve"), ("reject", "Reject")],
            "ready": [] if review_only else [("advance", "Run approved tool")],
            "eligible_for_release_review": [("accept", "Accept for release"), ("retain", "Retain baseline")],
        }.get(status, [])
        if report["release_review"]:
            options = []
        if options:
            needs_reason = status in {"await_review", "eligible_for_release_review"}
            reason = '<label>Review reason<input name="reason" maxlength="2000" required></label>' if needs_reason else ""
            buttons = "".join(f'<button name="operation" value="{op}">{label}</button>' for op, label in options)
            controls = (f'<form action="/action" method="post"><input type="hidden" name="token" value="{value(token)}">'
                        f'<input type="hidden" name="action" value="{value(action)}">'
                        f'<input type="hidden" name="revision" value="{report["revision"]}">{reason}{buttons}</form>')
    final = report["release_review"]
    status_text = ("Release review · " + final["decision"]) if final else next_step["status"].replace("_", " ")
    audit = '<a href="/api/status">View JSON audit</a>' if token else ""
    if review_only and next_step["status"] == "ready":
        controls = "<p>Approved tool is waiting for the worker.</p>"
    return f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>ModelMM Decision Workspace</title>
<style>
:root{{color-scheme:dark;background:#0b1916;color:#eff5e8;font:16px/1.6 system-ui,sans-serif}}
*{{box-sizing:border-box}}body{{max-width:1080px;margin:auto;padding:36px 22px 72px}}
a,small{{color:#abc5b7}}header{{display:flex;align-items:center;justify-content:space-between;border-bottom:1px solid #315046}}
header strong{{font-size:24px}}h1{{font-size:clamp(32px,6vw,62px);line-height:1.02;letter-spacing:-.04em}}
h2{{font-size:21px;margin-top:0}}section,details,.meter{{border:1px solid #315046;border-radius:14px;background:#132621}}
section{{padding:24px;margin:18px 0}}details{{padding:12px 16px;margin:8px 0}}details:target{{border-color:#b8f282}}summary{{cursor:pointer}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px}}.meter{{padding:16px}}
.gain,.meter b{{display:block;color:#b8f282;font-size:30px;margin:.2em 0}}.gates{{display:flex;flex-wrap:wrap;gap:8px}}
.gates span{{background:#263e34;border-radius:10px;padding:3px 8px}}.evaluation+.evaluation{{border-top:1px solid #315046;margin-top:18px;padding-top:18px}}
form{{margin-top:16px}}button{{font:inherit;font-weight:650;background:#b8f282;color:#122219;border:0;border-radius:8px;padding:8px 16px;margin:8px 8px 0 0;cursor:pointer}}
input{{display:block;width:min(100%,520px);padding:9px;font:inherit;border:1px solid #507364;border-radius:8px}}
pre{{white-space:pre-wrap;overflow-wrap:anywhere}}.messages li{{margin:8px 0}}summary small{{margin-left:8px}}
</style>
<header><strong>ModelMM</strong>{audit}</header>
<main><h1>Decision workspace</h1>
<div class="grid"><div class="meter">Revision<b>{report["revision"]}</b>{value(report["baseline"])}</div>
<div class="meter">Budget reserved<b>{report["budget_reserved"]} / {report["budget"]}</b>Budget units</div>
<div class="meter">Training slots reserved<b>{report["training_slots_reserved"]} / {value(report["training_slots"])}</b>Across revisions</div></div>
<section><h2>{value(status_text.title())}</h2><p>{value(next_step.get("reason", ""))}</p>{''.join(selected)}{controls}</section>
{f'<section><h2>Evaluation results</h2>{stats}</section>' if stats else ''}
<section><h2>Decision history</h2>{''.join(timeline)}</section></main></html>"""


def serve(path, actor, port, provider=None, *, review_only=False):
    token = secrets.token_urlsafe(32)

    class Handler(BaseHTTPRequestHandler):
        def send(self, status, body, kind="text/html; charset=utf-8"):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy",
                             "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def allowed_host(self):
            return self.headers.get("Host") in {f"localhost:{server.server_port}",
                                                 f"127.0.0.1:{server.server_port}"}

        def do_GET(self):
            if not self.allowed_host() or self.path not in {"/", "/api/status"}:
                self.send(404, b"Page not found.", "text/plain")
                return
            try:
                with service.session(path) as db:
                    report = service.report(db)
                if self.path == "/api/status":
                    self.send(200, json.dumps(report).encode(), "application/json")
                else:
                    self.send(200, render(report, token, review_only).encode())
            except (ValueError, OSError):
                self.send(409, b"Configure a project before serving it.", "text/plain")

        def do_POST(self):
            if (not self.allowed_host() or self.path != "/action"
                    or self.headers.get("Origin") != f'http://{self.headers.get("Host")}'
                    or self.headers.get_content_type() != "application/x-www-form-urlencoded"):
                self.send(403, b"Local form required.", "text/plain")
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 12000:
                    raise ValueError("Invalid form length")
                data = parse_qs(self.rfile.read(length).decode(), max_num_fields=6)
                if not secrets.compare_digest(data["token"][0], token):
                    self.send(403, b"Invalid form token.", "text/plain")
                    return
                action = data["operation"][0]
                reason = data.get("reason", [""])[0].strip()
                revision = int(data["revision"][0])
                with service.session(path) as db:
                    if service.core.current(db)[0] != revision:
                        raise ValueError("Scenario changed. Reload the dashboard.")
                    if action in ("approve", "reject", "accept", "retain") and not 0 < len(reason) <= 2000:
                        raise ValueError("Enter a review reason")
                    if action in ("approve", "reject"):
                        service.review(db, int(data["action"][0]), action == "approve", actor, reason)
                    if action in ("accept", "retain"):
                        service.release_review(db, actor, action, reason)
                if action == "plan":
                    service.plan(path, provider)
                if action == "advance":
                    if review_only:
                        raise ValueError("This review server does not run tools. Use the worker.")
                    service.advance(path, provider, expected_action=int(data["action"][0]))
                if action not in {"plan", "advance", "approve", "reject", "accept", "retain"}:
                    raise ValueError("Unknown action")
                self.send_response(303)
                self.send_header("Location", "/")
                self.end_headers()
            except (ValueError, KeyError, OSError) as exc:
                self.send(409, str(exc).encode(), "text/plain; charset=utf-8")

    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        print(f"http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()
