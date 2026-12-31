# API and extension reference

ModelMM has three surfaces: a Python runtime, a packaged CLI and a token-scoped REST API. All three run the same workflow engine and registry.

## Python runtime

```python
from pathlib import Path
from modelmm_platform import engine
from modelmm_platform.workflows import TEMPLATES, tool_registry

registry = tool_registry(Path("workspace"))
run = engine.create("ledger.sqlite", TEMPLATES["screen-gap"], {"project": "screen-gap"}, registry)
report = engine.drain("ledger.sqlite", run, registry)
```

| Function | Purpose |
| --- | --- |
| `engine.create(path, spec, inputs, registry)` | Validate a graph and inputs, create a run, return its id. |
| `engine.step(path, run, registry)` | Claim and run one eligible node. Returns the node and status, or `None`. |
| `engine.drain(path, run, registry, limit=192)` | Run eligible nodes until the run blocks or ends, then return a snapshot. |
| `engine.review(path, run, node, approve, reason, *, expected)` | Approve or reject a node awaiting review, checking the request digest. |
| `engine.cancel(path, run)` / `engine.reconcile(path, run, node, reason)` | Stop pending work; resolve an in-flight claim of unknown outcome. |
| `engine.snapshot(path, run, registry=None)` | Nodes, statuses, results and events for a run. |

### Tools and graphs

A tool is `engine.Tool(version, arguments, returns, handler, effect="read", attempts=1)`. `arguments` and `returns` map field names to one of `text, integer, boolean, object, array`. The handler receives the checked arguments and a `Request(run, node, key, attempt)`; `key` is a stable idempotency key. Classify a side effect as `effect="write"`, which forces a review before it runs.

A graph is `{"name", "inputs", "nodes"}`. Each node is `{"id", "tool", "args", "after"?, "when"?, "review"?}`. A value is a literal or a reference `{"$ref": "input.field"}` or `{"$ref": "dependency.field"}`, and a node may read only the outputs of dependencies listed in `after`. See [workflow.example.json](workflow.example.json).

### Extension points

| Point | How |
| --- | --- |
| New workflow | Register handlers in a registry and pass a graph to `engine.create`. |
| Model backend | Implement `models.Backend.complete` and build a `models.Model`, or configure `MODELMM_MODELS` for the OpenAI-compatible adapter. |
| Agent tools | Wrap a read-only `Tool` in `agent.AgentTool` and pass it to `agent.Agent`. |
| Specialist team | Compose `team.Specialist` entries into a `team.Board`. |
| Knowledge backend | Implement the `knowledge.Knowledge` protocol. |
| Fine-tuning lab | Provide a `lifecycle.Lab` with a data source, trainer and sealed evaluator. |
| Dataset source | Pass `datasets=` to `tool_registry` returning `train`, `development` and `targets`. |
| Memory | Use `memory.Memory` with a namespace per tenant. |

## CLI

```sh
python -m modelmm_platform.graph_cli --directory DIR start --template NAME
python -m modelmm_platform.graph_cli --directory DIR drain RUN
python -m modelmm_platform.graph_cli --directory DIR review RUN NODE approve --digest D --reason R
python -m modelmm_platform.graph_cli --directory DIR project PROJECT
python -m modelmm_platform.graph_cli --directory DIR budget PROJECT UNITS --revision N --reason R
python -m modelmm_platform.graph_cli --directory DIR metrics RUN [RUN ...]
```

The fine-tuning runtime keeps its own CLI (`python -m modelmm_platform …`): `configure`, `attest`, `plan`, `approve`, `advance`, `serve`, `worker`, `release-review`, `status`, `dashboard`, `demo`, `reference`, `benchmark`.

## REST API

Send `Authorization: Bearer <token>`. Bodies are JSON. The operator token can write; an optional reader token can only read.

| Method and path | Purpose |
| --- | --- |
| `GET /health` | Liveness, no token. |
| `GET /api/v1/templates` | Graphs, sample inputs and lesson content. |
| `POST /api/v1/runs` | `{"template","input"}` to create a run. |
| `GET /api/v1/runs/{run}` / `.../trace` | Run state; OTLP trace. |
| `POST /api/v1/runs/{run}/step` | Run one node. |
| `POST /api/v1/runs/{run}/review` | `{"node","approve","reason","digest"}`. |
| `POST /api/v1/runs/{run}/cancel` | Stop unscheduled nodes. |
| `GET /api/v1/projects/{project}` | Screening or lifecycle scenario and resources. |
| `POST /api/v1/projects/{project}/budget` | `{"budget","reason","revision"}` to append a revision. |

Read scopes cover the whole workspace. Run separate processes and credentials for teams that must not share records. This is workspace isolation, not per-user tenant authorization.

## Classification

Every capability in [COVERAGE.md](COVERAGE.md) is marked implemented and tested, implemented with limitations, demonstration or simulated, or planned. See [ROADMAP.md](ROADMAP.md) for what remains and [SECURITY.md](SECURITY.md) for the threat model and deployment boundaries.
