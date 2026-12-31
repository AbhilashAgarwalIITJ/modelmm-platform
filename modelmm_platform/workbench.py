"""Local teaching console and token-scoped JSON API for declared workflows."""
import argparse
from collections import deque
from contextlib import suppress
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
from threading import BoundedSemaphore, Lock
from time import monotonic
from urllib.parse import urlsplit

from . import engine
from .academy import LESSONS
from .models import models_from_env
from .telemetry import trace
from .workflows import DEFAULTS, TEMPLATES, screening_ledger, tool_registry

RUN_ID = re.compile(r"[a-f0-9]{32}\Z")
MAX_REQUEST = 32768


@dataclass
class Runtime:
    directory: Path
    models: tuple | None = None

    def __post_init__(self):
        self.directory.mkdir(parents=True, exist_ok=True)
        self.db = self.directory / "workflows.sqlite"
        self.registry = tool_registry(self.directory / "artifacts", models=self.models)
        self.projects = screening_ledger(self.directory / "artifacts")


def handler(runtime, operator, reader):
    lock = Lock()
    requests = {"operator": deque(), "reader": deque()}
    capacity = BoundedSemaphore(8)
    nonce = secrets.token_urlsafe(24)

    class Handler(BaseHTTPRequestHandler):
        def send(self, status, payload, kind="application/json"):
            body = payload.encode() if isinstance(payload, str) else json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'none'; connect-src 'self'; "
                             f"script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; frame-ancestors 'none'; "
                             "base-uri 'none'; form-action 'none'")
            self.end_headers()
            with suppress(BrokenPipeError, ConnectionResetError):
                self.wfile.write(body)

        def setup(self):
            super().setup()
            self.connection.settimeout(15)

        def log_message(self, *_args):
            # Paths, payloads and credentials are excluded from console logging.
            pass

        def authorized(self):
            supplied = self.headers.get("Authorization", "").encode("utf-8")
            for role, token in (("operator", operator), ("reader", reader)):
                if token and secrets.compare_digest(supplied, ("Bearer " + token).encode("utf-8")):
                    return role
            return None

        def payload(self):
            if self.headers.get_content_type() != "application/json" or self.headers.get("Transfer-Encoding"):
                raise ValueError("Send application/json with Content-Length")
            length = int(self.headers.get("Content-Length", "0"))
            if not 1 <= length <= MAX_REQUEST:
                raise ValueError("Invalid request length")
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError("Expected a JSON object")
            return data

        def dispatch(self, method):
            parts = urlsplit(self.path)
            if parts.path == "/" and method == "GET":
                self.send(200, page(nonce), "text/html")
                return
            if parts.path == "/health" and method == "GET":
                self.send(200, {"up": True})
                return
            role = self.authorized()
            if role is None:
                self.send(401, {"error": "Bearer token required"})
                return
            if method == "POST" and role != "operator":
                self.send(403, {"error": "Operator permission required"})
                return
            with lock:
                recent = requests[role]
                now = monotonic()
                while recent and recent[0] <= now - 60:
                    recent.popleft()
                allowed = len(recent) < 120
                if allowed:
                    recent.append(now)
            if not allowed:
                self.send(429, {"error": "Request limit reached"})
                return
            if not capacity.acquire(blocking=False):
                self.send(503, {"error": "Server busy"})
                return
            try:
                self.route(method, parts.path, role)
            except LookupError:
                self.send(404, {"error": "Unknown run or template"})
            except (ValueError, TypeError, KeyError, OverflowError):
                self.send(400, {"error": "Invalid request or workflow state. Refresh and inspect the run."})
            finally:
                capacity.release()

        def route(self, method, path, role):
            fields = path.strip("/").split("/")
            if fields == ["api", "v1", "templates"] and method == "GET":
                self.send(200, {"lessons": LESSONS, "inputs": DEFAULTS,
                                "graphs": TEMPLATES})
                return
            if fields[:3] == ["api", "v1", "projects"]:
                if len(fields) == 5 and fields[4] == "budget" and method == "POST":
                    data = self.payload()
                    runtime.projects.set_budget(fields[3], data["budget"], role, data["reason"],
                                                expected_revision=data["revision"])
                elif len(fields) != 4 or method != "GET":
                    self.send(404, {"error": "Unknown endpoint"})
                    return
                self.send(200, runtime.projects.report(fields[3]))
                return
            root = ["api", "v1", "runs"]
            if fields == root and method == "POST":
                data = self.payload()
                name = data["template"]
                run = engine.create(runtime.db, TEMPLATES[name], data["input"], runtime.registry, actor=role)
                self.send(201, engine.snapshot(runtime.db, run, runtime.registry))
                return
            if fields[:3] != root or len(fields) not in {4, 5} or not RUN_ID.fullmatch(fields[3]):
                self.send(404, {"error": "Unknown endpoint"})
                return
            run = fields[3]
            action = fields[4] if len(fields) == 5 else ""
            if method == "GET" and action in {"", "trace"}:
                report = engine.snapshot(runtime.db, run, runtime.registry)
                self.send(200, trace(report) if action == "trace" else report)
                return
            if method != "POST" or action not in {"step", "review", "cancel"}:
                self.send(405, {"error": "Unsupported action"})
                return
            data = self.payload()
            if action == "step":
                engine.step(runtime.db, run, runtime.registry)
            elif action == "review":
                engine.review(runtime.db, run, data["node"], data["approve"], data["reason"], role,
                              expected=data["digest"])
            else:
                engine.cancel(runtime.db, run, role)
            self.send(200, engine.snapshot(runtime.db, run, runtime.registry))

        def do_GET(self):
            self.dispatch("GET")

        def do_POST(self):
            self.dispatch("POST")

    return Handler


def page(nonce):
    return """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ModelMM Architecture Workbench</title>
<style nonce="NONCE">
:root{color:#ecf7ed;background:#102019;font:16px/1.5 system-ui,sans-serif;--panel:#172b23;--line:#3b594b;--accent:#c8f28d}
*{box-sizing:border-box}body{max-width:1270px;margin:auto;padding:22px}header{border-bottom:1px solid var(--line);padding:16px 0}
h1{font-size:clamp(2rem,6vw,4rem);margin:.2em 0;line-height:1.05;letter-spacing:-.055em}p{margin:.5em 0}label{display:block}
input,select,textarea,button{font:inherit;color:inherit;background:var(--panel);padding:8px;border:1px solid var(--line);border-radius:6px;}
textarea{width:100%;min-height:82px}.grid{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.12fr);gap:18px;margin-top:22px}
section,.panel{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:16px;min-width:0}
button{color:var(--accent);cursor:pointer;margin:4px 4px 4px 0}button:disabled{opacity:.4;cursor:default}pre{white-space:pre-wrap;overflow-wrap:anywhere}
small,dt,a{color:var(--accent)}dd{margin:0 0 12px}details{margin:10px 0;border-top:1px solid var(--line);padding:8px 0}
#notice{color:#ffd591}.graph{display:flex;flex-wrap:wrap;gap:8px}.node{border:1px solid var(--line);border-radius:6px;padding:8px}
@media(max-width:780px){.grid{grid-template-columns:1fr}}
</style></head>
<body><header><small>MODE LMM / WORKBENCH</small><h1>Agentic architecture in practice</h1>
<label>Access token <input id="token" type="password" autocomplete="off"></label><button id="connect">Connect</button>
<p id="notice" role="status"></p></header>
<main class="grid"><section><label>Reference workflow <select id="template"></select></label>
<h2 id="title">Concept explorer</h2><dl id="lesson"></dl></section>
<section><h2>Execution</h2><label>Input JSON <textarea id="input" spellcheck="false"></textarea></label>
<button id="start" disabled>Create run</button><button id="step" disabled>Run next node</button>
<button id="refresh" disabled>Refresh trace</button><button id="cancel" disabled>Cancel pending work</button>
<div id="budget" hidden><p id="resources"></p><label>New budget <input id="units" type="number" min="0"></label>
<label>Reason <input id="why" maxlength="2000"></label><button id="revise">Revise budget</button></div>
<p id="run"></p><div id="graph" class="graph"></div><div id="details"></div></section></main>
<script nonce="NONCE">
"use strict";
const el=id=>document.getElementById(id);
let token="", catalog=null, run=null, current=null, working=false, project=null;
function item(parent,tag,value){const node=document.createElement(tag);node.textContent=value;parent.append(node);return node}
async function api(path,payload){
  const headers={Authorization:"Bearer "+token};
  const settings={headers};
  if(payload!==undefined){headers["Content-Type"]="application/json";settings.method="POST";settings.body=JSON.stringify(payload)}
  const response=await fetch("/api/v1/"+path,settings);
  const result=await response.json();
  if(!response.ok)throw Error(result.error);
  return result;
}
function controls(){
  el("start").disabled=working||!catalog;
  el("refresh").disabled=working||!run;
  el("cancel").disabled=working||!run||current.cancelled;
  el("step").disabled=working||!run||current.cancelled||!current.nodes.some(n=>["pending","approved"].includes(n.status));
}
async function act(task){
  if(working)return;
  working=true;controls();el("notice").textContent="";
  try{await task()}catch(error){el("notice").textContent=error.message}
  finally{working=false;controls()}
}
function resources(data){
  project=data;el("budget").hidden=!data;
  if(!data)return;
  const money=data.resources;el("units").value=money.budget;
  el("resources").textContent="Scenario revision "+data.revision+" · "+money.remaining+" of "+money.budget+
    " units left · screening "+money.screening_cost+" · training "+money.training_cost;
}
async function loadProject(){
  const name=catalog.inputs[el("template").value].project;
  resources(name?await api("projects/"+name):null);
}
function lesson(){
  const key=el("template").value;
  el("input").value=JSON.stringify(catalog.inputs[key],null,2);
  const data=catalog.lessons[key],target=el("lesson");target.replaceChildren();
  el("title").textContent=data.title;
  for(const [heading,key] of [["Concept","concept"],["Why","why"],["When to use","when"],["Trade-off","avoid"],
      ["Inputs and outputs","io"],["Try a failure","failure"],["Production","production"],["Interview question","question"],
      ["Senior answer","answer"],["Exercise","exercise"],["Source","source"]]){
    item(target,"dt",heading);const body=item(target,"dd",data[key]);
    if(key==="source"){
      const link=document.createElement("a");link.textContent=data[key];
      link.href="https://github.com/AbhilashAgarwalIITJ/modelmm-platform/blob/main/"+data[key];body.replaceChildren(link);
    }
  }
  const graph=catalog.graphs[key].nodes.map(n=>n.id+(n.after?" ← "+n.after.join(", "):""));
  item(target,"dt","Dependency diagram");item(target,"dd",graph.join(" · "));
}
function draw(report){
  current=report;run=report.run;el("run").textContent="Run "+run;
  const graph=el("graph"),details=el("details");graph.replaceChildren();details.replaceChildren();
  for(const node of report.nodes){
    item(graph,"div",node.node+" · "+node.status).className="node";
    const block=item(details,"details","");
    item(block,"summary",node.node+"  /  "+node.tool+"  /  "+node.status);
    item(block,"p","Dependencies: "+(node.after.join(", ")||"start")+" · Attempts: "+node.attempts);
    if(node.result&&node.result.usage){
      const use=node.result.usage;
      item(block,"p","Outcome: "+node.result.status+" · Model requests: "+use.model_requests+" · Tokens: "+
        (use.input_tokens+use.output_tokens)+" of "+use.token_budget+(use.estimated?" (partly estimated)":"")+
        " · Cost: $"+(use.cost_microusd/1e6).toFixed(6));
      for(const step of node.result.steps)item(block,"p",step.model+" · "+(step.outcome||step.calls.map(
        call=>call.tool+" "+call.outcome+(call.evidence?" "+call.evidence:"")).join(", "))+" · "+step.elapsed_ms+" ms");
    }
    if(node.result!==null)item(block,"pre",JSON.stringify(node.result,null,2));
    if(node.status==="await_review"){
      block.open=true;item(block,"pre",JSON.stringify(node.request_preview,null,2));
      const reason=item(block,"input","");reason.placeholder="Review reason";reason.maxLength=2000;
      for(const approve of [true,false]){
        item(block,"button",approve?"Approve":"Reject").onclick=()=>act(async()=>draw(await api("runs/"+run+"/review",
          {node:node.node,digest:node.request_digest,approve,reason:reason.value})));
      }
    }
  }
  const trace=item(details,"details","");trace.open=true;item(trace,"summary","Execution trace");
  for(const event of report.events)item(trace,"p",event.sequence+" · "+(event.node||"run")+" · "+event.event+
    ("elapsed_ms" in event.meta?" · "+event.meta.elapsed_ms+" ms":"")+(event.meta.error?" · "+event.meta.error:""));
}
el("connect").onclick=()=>act(async()=>{
 token=el("token").value;
 catalog=await api("templates");el("token").value="";
 el("template").replaceChildren();for(const name of Object.keys(catalog.inputs))item(el("template"),"option",name);
 lesson();await loadProject();
});
el("template").onchange=()=>act(async()=>{if(catalog){lesson();await loadProject()}});
el("revise").onclick=()=>act(async()=>resources(await api("projects/"+project.project+"/budget",
  {budget:Number(el("units").value),reason:el("why").value,revision:project.revision})));
el("start").onclick=()=>act(async()=>draw(await api("runs",{template:el("template").value,input:JSON.parse(el("input").value)})));
el("step").onclick=()=>act(async()=>{draw(await api("runs/"+run+"/step",{}));await loadProject()});
el("refresh").onclick=()=>act(async()=>{draw(await api("runs/"+run));await loadProject()});
el("cancel").onclick=()=>act(async()=>draw(await api("runs/"+run+"/cancel",{})));
</script></body></html>""".replace("NONCE", nonce).replace("MODE LMM", "MODELMM")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", default="workbench-data")
    parser.add_argument("--port", type=int, default=8100)
    parser.add_argument("--bind", choices=("127.0.0.1", "0.0.0.0"), default="127.0.0.1")
    args = parser.parse_args()
    operator = os.environ.get("MODELMM_OPERATOR_TOKEN")
    reader = os.environ.get("MODELMM_READER_TOKEN")
    for token in (operator, reader):
        if token is not None and (len(token) < 24 or not token.isascii()
                                  or any(not 33 <= ord(char) <= 126 for char in token)):
            parser.error("Tokens must be at least 24 visible ASCII characters")
    if not operator or operator == reader:
        parser.error("Configure MODELMM_OPERATOR_TOKEN and a different optional reader token")
    try:
        runtime = Runtime(Path(args.directory), models_from_env())
    except (OSError, TypeError, ValueError) as exc:
        parser.error(str(exc))
    with ThreadingHTTPServer((args.bind, args.port), handler(runtime, operator, reader)) as server:
        print(f"ModelMM workbench, port {server.server_port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
