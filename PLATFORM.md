# ModelMM reference platform

ModelMM brings together a governed LLM improvement lifecycle and a configurable agentic workflow runtime that can be used in other domains. The workbench pairs concepts and interview exercises with the actual run, trace and approval request.

## Quick start

Use Python 3.10 or later. Start the workbench from the repository root. Set a token with at least 24 visible ASCII characters. The example generates a local key and prints it for entry into the console.

```sh
export MODELMM_OPERATOR_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
printf '%s\n' "$MODELMM_OPERATOR_TOKEN"
python -m modelmm_platform.workbench
```

Open http://127.0.0.1:8100. Enter the token, select **knowledge**, **review**, **screen-sufficient**, **screen-gap**, **agent**, **dataset**, **finetune** or **team**, create a run and advance one node at a time. Inspect the dependency diagram, source links, inputs, outputs and decision trace. Review export before running it. A reader token, if configured via `MODELMM_READER_TOKEN`, can inspect runs but cannot start, advance, approve or cancel them.

The workbench accepts the bundled templates. Trusted extension authors can load a custom graph from disk through the CLI or embed the runtime in a service. Installing the package adds the `modelmm-graph` and `modelmm-workbench` commands.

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
| Checkpoint screening | [screening.py](modelmm_platform/screening.py), [screening_example.py](modelmm_platform/screening_example.py) | Versioned development-only scenario, cost reservations, shared-family comparison, decision policy and two generated exercises |
| Fine-tuning lifecycle | [lifecycle.py](modelmm_platform/lifecycle.py) | Screening, data checks, recipe choice, training, development, one sealed evaluation and release review under one budget |
| Dataset checks | [dataset.py](modelmm_platform/dataset.py) | Target validation, near-copy search, development leakage, behavior coverage and reviewed cleaning |
| Judging and grounding | [judge.py](modelmm_platform/judge.py) | Grounding of an answer in cited evidence, judge calibration against labels, threshold selection and disagreement reporting |
| Multi-agent team | [team.py](modelmm_platform/team.py) | Trigger-based specialist selection, parallel scoped investigation, and a verdict that preserves disagreement |
| Agent loop | [agent.py](modelmm_platform/agent.py), [agent_example.py](modelmm_platform/agent_example.py) | Model-chosen read tools, argument checks, evidence ids, limits and named stop reasons |
| Memory and retrieval | [memory.py](modelmm_platform/memory.py), [redaction.py](modelmm_platform/redaction.py) | Namespaced working, episodic and semantic memory, overlap-and-recency recall, consolidation, bounded compression and identifier redaction |
| Model routing | [models.py](modelmm_platform/models.py) | `Backend` contract, capability and cost routing, fallback, and an OpenAI-compatible tool-calling adapter |
| Retrieval | [knowledge.py](modelmm_platform/knowledge.py) | `Knowledge.search` contract and namespace-scoped SQLite lexical retrieval, with optional one-hop linked evidence |
| Optional interoperability | [mcp_adapter.py](modelmm_platform/mcp_adapter.py) | Local stdio client and server through the upstream MCP SDK. The allowlisted named read tool has its own input/output validation. |
| Model provider | [providers.py](modelmm_platform/providers.py) | Existing fine-tuning specialists can receive bounded structured advice from an OpenAI-compatible endpoint. |
| Evidence and policy | [service.py](modelmm_platform/service.py) | Fine-tuning evidence attestations, budget reservations, specialist advice and release review |
| Observability | [telemetry.py](modelmm_platform/telemetry.py) | Correlated local events and offline OTLP JSON trace export |
| Metrics and logging | [metrics.py](modelmm_platform/metrics.py) | Payload-free run metrics, latency percentiles, agent token and cost totals, and redacted JSON-lines logs |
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

Aggregate metrics across one or more runs without a running service:

```sh
python -m modelmm_platform.graph_cli --directory workbench-data metrics RUN_ID [RUN_ID ...]
```

The report holds node and tool counts, latency percentiles, agent token and cost totals, and an OTLP trace per run. It is derived from the persisted events, so it stores nothing new and excludes payloads. `metrics.Log` writes one redacted JSON object per line for a collector.

For the review workflow, copy `request_digest` while the export is waiting for approval. Then run:

```sh
python -m modelmm_platform.graph_cli review RUN_ID export approve \
  --digest REQUEST_DIGEST --reason "Reviewed findings and output scope"
python -m modelmm_platform.graph_cli drain RUN_ID
```

## Screen checkpoints before training

Both screening exercises run the same graph on generated ticket-routing tasks. Inference and scoring are real and run on a CPU. The "existing" checkpoints are small linear models fitted when the workspace is created.

```mermaid
flowchart TD
  A["estimate: scope and cost"] --> B["compare: approval, reserve, inference"]
  B --> C["decide: gates and gap"]
  C -->|"target met"| D["shortlist: approval"]
  C -->|"measured gap"| E["propose-training: approval"]
  C -->|"otherwise"| F["stop with a reason"]
```

| Exercise | Evidence | Next decision |
| --- | --- | --- |
| `screen-sufficient` | The broad checkpoint reaches the target and passes every gate. | Shortlist it. No training is proposed. |
| `screen-gap` | The narrow checkpoint is safe but below target. The forgetful one scores well but fails retention and critical-failure gates. | Propose training, with the measured gap and cost. |

```sh
python -m modelmm_platform.graph_cli --directory screening-demo start --template screen-gap
python -m modelmm_platform.graph_cli --directory screening-demo drain RUN_ID
python -m modelmm_platform.graph_cli --directory screening-demo review RUN_ID compare approve \
  --digest REQUEST_DIGEST --reason "Reviewed families and cost"
python -m modelmm_platform.graph_cli --directory screening-demo drain RUN_ID
```

Copy `run` and the `request_digest` of the waiting node from the printed JSON. Review `propose-training` or `shortlist` in the same way, then drain again. The record is saved as `artifacts/screening-<digest>.json` with the evidence, the resource estimate and the reason. An approved proposal does not start training or use sealed data.

To test an approval that no longer holds, approve `compare`, revise the budget, and then drain:

```sh
python -m modelmm_platform.graph_cli --directory screening-demo project screen-gap
python -m modelmm_platform.graph_cli --directory screening-demo budget screen-gap 0 \
  --revision 1 --reason "Budget withdrawn"
```

Any scenario revision makes earlier approvals stale. The failed step reports `BudgetWithdrawn` or `StaleApproval` in its trace, runs no inference and reserves nothing. Start a new run to use the revised scenario. Spending accumulates across runs in a project. Once inference starts, its cost stays reserved even if the evaluator fails.

The policy stops without a proposal in these cases:

- `collect_evidence`: a category has too few families.
- `retain_baseline`: the baseline already meets the target.
- `hold`: the gap is smaller than `min_gain`, or training is unaffordable.

**Use your own checkpoints.** Call `screening_ledger(root).configure(project, scenario, actor, reason)` with the fields in `screening.FIELDS`. Then pass `tool_registry(root, evaluator=..., evaluator_version=...)` a function that follows the `development` [adapter contract](README.md#connect-your-tools). Change the version whenever the evaluator changes. Each checkpoint must return the same baseline tasks and cover every listed family. A scenario has no field for training or sealed families. List development families only, because the platform cannot tell what a family name refers to.

**Continue in the governed runtime.** For a shortlisted checkpoint, set its identifier as `candidate` in a [fine-tuning scenario](MULTI_AGENT.md). It then repeats the development check before the single sealed evaluation. For a training proposal, leave `candidate` unset and record the required attestations. This handoff is manual, and the two runtimes keep separate budgets. To avoid both, use the `finetune` template, which continues in the same run.

## Consult a team of agents

The `team` template routes a question to the specialists it needs, runs them in parallel, and writes a verdict that keeps any disagreement. The bundled team has a budget specialist and a policy specialist, each with its own tools.

```sh
python -m modelmm_platform.graph_cli --directory team-demo start --template team
python -m modelmm_platform.graph_cli --directory team-demo drain RUN_ID
```

Each specialist runs the same bounded agent loop over its own tool subset, so one cannot use another's tools. When specialists disagree, the verdict is marked `contested` and names the dissenters rather than forcing a consensus. Saving the report needs approval. Define your own team with `team.Board` and `team.Specialist`.

## Check training data

The `dataset` template profiles a training set, runs the copy and leakage checks as independent steps, and reports whether the data is ready. Saving the cleaned copy needs approval. The bundled `tickets-flawed` set has planted defects, and `tickets-clean` has none.

```sh
python -m modelmm_platform.graph_cli --directory data-demo start --template dataset
python -m modelmm_platform.graph_cli --directory data-demo drain RUN_ID
```

To check your own data, pass `tool_registry(root, datasets=load)`. The function takes a dataset name and returns `train` and `development` rows plus the allowed `targets`. Rows need the fields in `dataset.FIELDS`. The run stops if the data changes after it was profiled.

Similarity uses overlapping three-word sequences, so it finds copies and small edits but not paraphrases. The checks never see sealed data. Overlap between training and sealed data must be tested by the sealed evaluator.

## Run the fine-tuning lifecycle

The `finetune` template connects the whole flagship lifecycle in one run and one budget. The bundled project fits a very small real model on a CPU in under a second.

```mermaid
flowchart TD
  A["compare existing checkpoints"] --> B["decide"]
  B -->|"target met"| S["sealed evaluation, once"]
  B -->|"measured gap"| C["check training data"]
  C -->|"ready"| D["recommend a recipe"]
  D --> E["train: approval"]
  E --> F["development and diagnosis"]
  F -->|"passes"| S
  F -->|"fails"| G["stop, inform the next recipe"]
  S -->|"eligible"| R["release review"]
```

```sh
python -m modelmm_platform.graph_cli --directory tune-demo start --template finetune
python -m modelmm_platform.graph_cli --directory tune-demo drain RUN_ID
```

Review each waiting step with its `request_digest`, then drain again, as in the screening example. Comparison, training, development and sealed evaluation each reserve budget and need approval. Training also uses a slot.

- **One sealed evaluation.** The project's single attempt is spent before any sealed row is read, so a failed evaluation is not retried. Afterwards only the budget can change. The sealed families stay inside the evaluator, which also reports whether training text overlaps with them.
- **Learning from failure.** When development fails, the run stops with a diagnosis. The next run recommends a gentler recipe after lost behavior, or a stronger one after a weak gain.
- **Your own trainer.** Pass `tool_registry(root, evaluator=..., lab=Lab(...))`. `Lab` holds four things: a version, the data source, the trainer and the sealed evaluator. `lifecycle.command([...])` wraps a trusted program that reads and writes JSON, such as a LoRA script. No GPU trainer has been tested.

The earlier commands (`demo`, `reference`, `serve`) still work and keep their own database. A test confirms that both runtimes produce the same model, and the same development and sealed quality, retention and critical-failure results.

## Run a bounded agent

The `agent` template lets a model choose which read tool to call next. The example answers questions about screening budgets and access policy. It then waits for a review before saving the answer.

```mermaid
flowchart TD
  A["Question and token budget"] --> B["Route to an eligible model"]
  B --> C["Model picks one tool"]
  C --> D["Check allowlist and arguments"]
  D -->|"result or error"| B
  C -->|"finish"| E["Check cited evidence ids"]
  E -->|"rejected"| B
  E --> F["save-answer: approval"]
```

```sh
python -m modelmm_platform.graph_cli --directory agent-demo start --template agent
python -m modelmm_platform.graph_cli --directory agent-demo drain RUN_ID
python -m modelmm_platform.agent_eval
```

By default this uses two offline stand-ins. They are fixed rules that return tool calls in the same shape as a model, with example prices. They show how the loop behaves and say nothing about model quality.

Every run ends with one status:

| Status | Meaning |
| --- | --- |
| `answered` | The answer cites evidence ids from successful calls. |
| `abstained` | The model reported that the tools cannot answer. |
| `budget_exhausted` | The next request could exceed the token or cost budget. |
| `models_unavailable` | Every model failed, or made two mistakes in a row. |
| `no_progress`, `step_limit`, `deadline`, `context_limit` | A loop, request, time or context limit was reached. |

Set `simulate_outage` to `true` in the input to see a fallback. Set `token_budget` to `500` to see a budget stop.

**Use real models.** Copy [models.example.json](models.example.json), edit it, and set `MODELMM_MODELS` to its path. The file names the environment variable that holds each key and never contains the key. Prices are micro-USD per 1,000 tokens and are your own figures. The question and tool results are sent to the configured endpoint. A network failure moves the run to the next model and keeps the failed request's full reservation, because the provider may still bill it. No live endpoint has been qualified. Run `agent_eval --repeat 5` against yours first.

**Memory and privacy.** The advisor can call `recall_memory`, and every tool result is redacted before it reaches the model, while the reviewer still sees the original in the evidence. `memory.Memory` keeps namespaced working, episodic and semantic notes. `recall` ranks by term overlap and recency, `consolidate` folds old episodes into a summary, and `compress` fits notes into a character budget with citations. Redaction masks emails, phone numbers, card numbers, IP addresses and token-like strings only. It is not a complete privacy control, and it does not catch names or paraphrased identifiers.

**Add a tool.** Wrap a read-only `engine.Tool` in `AgentTool` with a description, and pass it to `Agent`. Write tools are refused. Put each effect in a later workflow step, as `save-answer` does. The prompt, model list, tool versions and limits are part of the tool version, so a run cannot resume after they change.

The citation check confirms that the cited evidence exists. It does not prove that the evidence supports the answer, so the reviewer sees both. The whole loop is one workflow step, so an interrupted investigation must be reconciled and started again.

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
| GET `/api/v1/projects/{project}` | Screening scenario, revision history and resources |
| POST `/api/v1/projects/{project}/budget` | `{"budget":0,"reason":"Withdrawn","revision":1}` to append a scenario revision |
| GET `/api/v1/runs/{run}/trace` | OTLP JSON with validated IDs, event timing and outcomes. Payload and review text are excluded. |

Read scopes apply to the entire configured workspace. Operate separate workbench processes, backing directories and credentials for teams that must not share records. This is workspace-level isolation, not per-user tenant authorization.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| The workflow is waiting | Check for a pending approval or a running worker. Refresh before reviewing. |
| Digest mismatch | Resume with the same graph, model file and versioned registry. Start a new run for changed tool contracts. |
| Worker interrupted | Check the external result and stop verification before using `reconcile`. Automatic replay of a possibly completed effect is intentionally unavailable. |
| MCP response not accepted | Install the pinned optional extra, confirm the configured server, and inspect schema and version. |
| Console returns 401 or 403 | Use the correct workspace token and operation capability. |
| Screening step failed | Read the error in the trace. `StaleApproval` and `BudgetWithdrawn` need a new run after checking the project. For other errors, check the evaluator. |
| No knowledge answer | Inspect retrieval output before changing the model. Try a query using terminology in the example corpus. |

## Glossary

A **node** is a graph step. A **tool** is a registered function that validates input and output. An **attestation** is human-backed evidence for a fine-tuning decision. A **claim** reserves a node for one worker. An **idempotency key** identifies an effect across known retries. A **trace** records decisions and state transitions. A **sealed set** is reserved for the selected candidate's release evaluation.
