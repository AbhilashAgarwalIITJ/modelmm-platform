# ModelMM

**A reference platform for building and learning human-governed agentic workflows.** The flagship application is LLM fine-tuning and release evaluation. Its first stage, screening existing checkpoints before proposing training, runs on the generic engine. Two additional reference workflows show how to reuse that engine for knowledge retrieval and supervised code review.

| Start here | Run or read |
| --- | --- |
| Explore concepts beside a live execution trace | [Architecture Workbench](PLATFORM.md) |
| Connect your own tools or define a graph | [Developer and adoption guide](PLATFORM.md#use-it-in-a-product) |
| Screen existing checkpoints before training | [Checkpoint screening](PLATFORM.md#screen-checkpoints-before-training) |
| Run a tool-calling agent with budgets and fallback | [Agent loop](PLATFORM.md#run-a-bounded-agent) |
| Try the fine-tuning lifecycle | [Fine-tuning and evaluation guide](MULTI_AGENT.md) |
| Prepare for a senior architecture interview | [Interview handbook](INTERVIEW.md) |
| Verify which capabilities are tested | [Coverage matrix](COVERAGE.md) and [Research and decisions](RESEARCH.md) |
| Review deployment and security limits | [Security and deployment](SECURITY.md) |
| Use the API or extend the platform | [API and extension reference](API.md) |
| Adopt it in a product | [Startup adoption guide](ADOPTION.md) |
| Look up a term | [Glossary](GLOSSARY.md) |
| Build or contribute | [Backlog and progress](ROADMAP.md) and [Contributing](CONTRIBUTING.md) |

ModelMM is published under [Apache 2.0](LICENSE). [NOTICE](NOTICE) records attribution.

ModelMM runs a human-governed agentic workflow for LLM fine-tuning and model improvement. It tracks what changed, which evidence supports the next action, how much budget has been reserved, and whether a candidate has cleared the configured evaluation gates.

The local workflow can start with an existing candidate or run through dataset generation, validation and training. It compares a candidate with the baseline on development families before proposing one evaluation on sealed families. Every tool invocation requires a human approval. After each invocation the next proposal reflects the latest results and the remaining budget.

## Multi-agent platform

Start with [the multi-agent platform guide](MULTI_AGENT.md). Specialist agents consult shared evidence, a critic reviews their recommendations, humans approve tool execution, and a live dashboard traces the decision from proposal through release review.

```sh
python -m modelmm_platform demo
```

To run a real CPU training and evaluation example or grade the workflow itself:

```sh
python -m modelmm_platform reference --approve-example
python -m modelmm_platform benchmark
```

Follow the [architecture learning labs](LEARN.md), or connect a team workflow using the [platform guide](MULTI_AGENT.md). The original single-operator CLI and tool contract are documented below. Use a separate database for each multi-agent project.

## Original CLI quickstart

Use Python 3.10 or newer. The synthetic demo needs no GPU, third-party package or API key.

```sh
python demo.py
python -m unittest -v
```

Open `demo-output/dashboard.html`. The demo simulates adapter outputs and takes the workflow through release review. It does not train or deploy an LLM.

## Run your own project

Copy `demo-output/scenario.json` as a starting point. Replace the synthetic family lists, baseline, budget, evaluation gates and adapter commands with your project settings. Leave `candidate` unset to take the dataset and training path. Set it to a checkpoint identifier to screen an existing model first. Use a dedicated database for each project.

```sh
python modelmm.py --db project.sqlite configure scenario.json --reason "Initial scenario"
python modelmm.py --db project.sqlite plan
python modelmm.py --db project.sqlite approve 1 --reason "Reviewed inputs and resource request"
python modelmm.py --db project.sqlite advance
python modelmm.py --db project.sqlite dashboard dashboard.html
```

Use the action ID printed in each proposal for approval or rejection. Run `advance` after each approval. It executes one approved action and proposes the next. `status` shows decisions and revision history. Use `configure` again to add evidence to your inputs, adjust budget or switch tools. A new revision invalidates pending approvals and requires fresh results. `restore REVISION --reason TEXT` makes the earlier configuration current as a new revision. Resource reservations carry across revisions. If an interrupted action is still marked running, check your adapter or job system before resolving it with `resolve-failed ACTION --reason TEXT`.

## Connect your tools

Register trusted commands as argument arrays under `tools`, with an integer `cost` and optional `timeout` in seconds. Choose a budget unit that fits your project. A reservation is charged when execution starts, including failed or interrupted actions. Adapters own their credentials, job execution, artifact storage and actual resource enforcement. Use immutable artifact identifiers and the supplied action ID for external idempotency. The subprocess is local and inherits the process environment. For external jobs, the adapter should report completion and manage cancellation in its job system.

Each command reads a JSON object from stdin and writes one JSON object to stdout. Log to stderr or your own log sink. Requests carry the project revision, action ID, baseline, candidate, and only the family IDs for the current phase.

| Adapter | Output |
| --- | --- |
| `generate` | `dataset`, an immutable dataset identifier. You can use a teacher model or any curation workflow. |
| `validate` | The same `dataset`, `accepted` set to true on success, and a `validation` artifact. Check correctness, provenance, data rights and cross-split leakage in this tool. |
| `train` | The same `dataset` and the resulting `candidate` identifier. Choose SFT, LoRA, QLoRA or another method inside the adapter. |
| `development` and `sealed` | Matching `baseline` and `candidate` IDs, `quality` paired rows, a `retention` object mapping suite names to paired rows, `new_critical_failures` and `p95_latency_ratio`. |

A paired row contains `id`, `family`, `category`, `baseline` and `candidate`. Each outcome is the string `"0"` or `"1"`. Each family belongs to one category within a suite. Use optional `weights` for deployment category proportions. Otherwise categories receive equal weight. The evaluation resamples families within each category. On sealed evaluation the observed quality gain must meet `min_gain`, its paired 95% interval must exclude zero on the positive side, and each retention suite's one-sided lower bound must clear the loss tolerance. The critical-failure count must be zero and the latency ratio must pass. The minimum family count is a floor per category, so choose it with your workload and power analysis in mind. The final status indicates eligibility for human release review.

Keep sealed data in your evaluation backend and expose it only to the sealed adapter. ModelMM verifies family membership and records summaries. Dataset rights, semantic leakage, test oracle correctness, and the strength of holdout isolation also depend on the configured adapters and environment.

## Optional LLM planner

Set `MODELMM_LLM_URL` to the base URL of an OpenAI-compatible chat endpoint, `MODELMM_LLM_MODEL` to the deployed model, and `MODELMM_LLM_KEY` if the endpoint requires a key. Add `--llm` to `plan` or `advance`. The planner receives the allowed action, remaining budget and gate outcomes. It can explain a proposal or request more evidence. Approval, tool registration and gate enforcement are deterministic. Without `--llm`, the local policy generates proposals.

## Scope

Version 1 is a local, single-operator platform with a CLI, SQLite decision memory and a static dashboard. The repository includes synthetic example adapters. Production training, customer-data access, authenticated multi-user review and deployment require integrations in the operator's environment.
