# ModelMM reference platform

ModelMM brings together a governed LLM improvement lifecycle and a configurable agentic workflow runtime that can be used in other domains. The workbench pairs concepts and interview exercises with the actual run, trace and approval request.

## Quick start

Use Python 3.10 or later. Start the workbench from the repository root. Set a token with at least 24 visible ASCII characters. The example generates a local key and prints it for entry into the console.

```sh
export MODELMM_OPERATOR_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
printf '%s\n' "$MODELMM_OPERATOR_TOKEN"
python -m modelmm_platform.workbench
```

Open http://127.0.0.1:8100. Enter the token, select **knowledge** or **review**, create a run and advance one node at a time. Inspect the dependency diagram, source links, inputs, outputs and decision trace. Review export before running it. A reader token, if configured via `MODELMM_READER_TOKEN`, can inspect runs but cannot start, advance, approve or cancel them.

The workbench accepts the two bundled templates. Trusted extension authors can load a custom graph from disk through the CLI or embed the runtime in a service. Installing the package adds the `modelmm-graph` and `modelmm-workbench` commands.

## Architecture

```mermaid
flowchart TD
  A["CLI or workbench API"] --> B["Graph and run ledger"]
  B --> C["Approval and claim"]
  C --> D["Typed tool registry"]
  D --> E["Result and trace"]
  E --> B
```

| Layer | Source | Contract |
| --- | --- | --- |
| Graph and execution | [engine.py](modelmm_platform/engine.py) | Trusted manifest, typed arguments, ordered dependencies, typed conditional edges, terminal state and transactional claims |
| Domain tools | [workflows.py](modelmm_platform/workflows.py) | Versioned `Tool` entries with input/output types, effect classification and callable handlers |
| Retrieval | [knowledge.py](modelmm_platform/knowledge.py) | `Knowledge.search` contract and namespace-scoped SQLite lexical retrieval, with optional one-hop linked evidence |
| Optional interoperability | [mcp_adapter.py](modelmm_platform/mcp_adapter.py) | Local stdio client and server through the upstream MCP SDK. The allowlisted named read tool has its own input/output validation. |
| Model provider | [providers.py](modelmm_platform/providers.py) | Existing fine-tuning specialists can receive bounded structured advice from an OpenAI-compatible endpoint. |
| Evidence and policy | [service.py](modelmm_platform/service.py) | Fine-tuning evidence attestations, budget reservations, specialist advice and release review |
| Observability | [telemetry.py](modelmm_platform/telemetry.py) | Correlated local events and offline OTLP JSON trace export |
| Interfaces | [workbench.py](modelmm_platform/workbench.py), [graph_cli.py](modelmm_platform/graph_cli.py) | Scoped REST and interactive browser for example graphs, packaged CLI and importable Python runtime |

Independent nodes can be claimed by different workers concurrently. Review and execution share a resolved request fingerprint. The registry must remain pinned for the run. A generation whose external effects are uncertain remains in flight until an operator reconciles it. Resources used by a tool remain the adapter operator's responsibility. Read tools may auto-retry only on explicit `Retryable` outcomes. Cancellation stops pending work and preserves actual results from already-running tools.

## Use it in a product

1. Copy [workflow.example.json](workflow.example.json). Replace the field schema and graph steps. Each reference has form `{"$ref":"input.question"}` or `{"$ref":"previous.field"}`. A step can only read the outputs of dependencies declared under `after`. A boolean `when` controls skipping.
2. Register handlers with `engine.Tool(version, arguments, returns, handler, effect=...)`. The handler receives checked input and a `Request` with a stable idempotency key, run/node IDs and attempt number. Use explicit versions when behavior or configuration changes. Classify writes as `effect="write"`.
3. Embed `engine.create`, `step`, `review`, `cancel` and `snapshot` in the application. Exercise the same manifest across environments. Build approved enterprise APIs behind these handlers with their own credentials, quotas, timeouts and tenant authorization.
4. For the LLM lifecycle, start with the [fine-tuning platform guide](MULTI_AGENT.md). Set an existing candidate to screen it before training. If the measured gap warrants training, retest within a fresh development revision before sealing a release candidate. The included CPU and synthetic workflows keep this lifecycle usable without infrastructure.

```sh
python -m modelmm_platform.graph_cli start --template knowledge
python -m modelmm_platform.graph_cli drain RUN_ID
python -m modelmm_platform.graph_cli trace RUN_ID > tool-trace.json
```

For the review workflow, copy `request_digest` while the export is waiting for approval. Then run:

```sh
python -m modelmm_platform.graph_cli review RUN_ID export approve \
  --digest REQUEST_DIGEST --reason "Reviewed findings and output scope"
python -m modelmm_platform.graph_cli drain RUN_ID
```

### MCP

Install with `python -m pip install '.[mcp]'`. Use `graph_cli --mcp start --template knowledge` and `graph_cli --mcp drain RUN_ID`. The graph keeps the MCP adapter version in its digest. The tool server can also run as a separate stdio process with `python -m modelmm_platform.mcp_adapter server PATH` for a compatible host. The client initializes the session, discovers the tool, checks fields and validates the structured response before the workflow consumes it. The example does not auto-authorize discovered tools or expose remote HTTP MCP.

## REST API

Use `Authorization: Bearer <token>`. Requests with bodies use `Content-Type: application/json`.

| Method and path | Payload or response |
| --- | --- |
| GET `/api/v1/templates` | Templates, sample inputs, lesson content |
| POST `/api/v1/runs` | `{"template":"knowledge","input":{"question":"dataset access"}}` |
| GET `/api/v1/runs/{run}` | Node state, result, current review preview and events |
| POST `/api/v1/runs/{run}/step` | `{}` to claim and run one eligible node |
| POST `/api/v1/runs/{run}/review` | `{"node":"export","approve":true,"reason":"Reviewed scope","digest":"..."}` |
| POST `/api/v1/runs/{run}/cancel` | `{}` to stop unscheduled nodes |
| GET `/api/v1/runs/{run}/trace` | OTLP JSON with validated IDs, event timing and outcomes. Payload and review text are excluded. |

Read scopes apply to the entire configured workspace. Operate separate workbench processes, backing directories and credentials for teams that must not share records. This is workspace-level isolation, not per-user tenant authorization.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| The workflow is waiting | Check for a pending approval or a running worker. Refresh before reviewing. |
| Digest mismatch | Resume with the same graph and versioned registry. Start a new run for changed tool contracts. |
| Worker interrupted | Check the external result and stop verification before using `reconcile`. Automatic replay of a possibly completed effect is intentionally unavailable. |
| MCP response not accepted | Install the pinned optional extra, confirm the configured server, and inspect schema and version. |
| Console returns 401 or 403 | Use the correct workspace token and operation capability. |
| No knowledge answer | Inspect retrieval output before changing the model. Try a query using terminology in the example corpus. |

## Glossary

A **node** is a graph step. A **tool** is a registered function that validates input and output. An **attestation** is human-backed evidence for a fine-tuning decision. A **claim** reserves a node for one worker. An **idempotency key** identifies an effect across known retries. A **trace** records decisions and state transitions. A **sealed set** is reserved for the selected candidate's release evaluation.
