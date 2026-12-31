# ModelMM multi-agent platform

ModelMM is a human-governed decision and execution platform for LLM fine-tuning and model improvement. Run the offline example to see how specialist agents, an independent critic, persistent memory, budget controls, tool execution and release gates work together.

## Run it

Python 3.10 or later. The synthetic example needs no GPU, package install or API key.

```sh
python -m modelmm_platform demo
python -m unittest -v
```

Open `platform-demo/dashboard.html` to see the evidence, agent votes, cost ledger and final review. To approve each step yourself, start the interactive project and open the URL printed by the server.

```sh
python -m modelmm_platform demo --interactive --output review-demo
python -m modelmm_platform --db review-demo/platform.sqlite serve
```

The browser dashboard supports human reviews, approved tool execution and release decisions. The CLI adds configuration, evidence attestation, restoring an earlier configuration and crash recovery. Use separate database files for separate projects.

## Reference project and separate worker

```sh
python -m modelmm_platform reference --interactive --output reference-run
python -m modelmm_platform --db reference-run/platform.sqlite serve --review-only
```

In a second terminal in the repository root:

```sh
python -m modelmm_platform --db reference-run/platform.sqlite worker
```

Approve each action in the dashboard. The worker claims approved actions against the ledger, invokes registered adapters, and records their duration and outcome. Use `worker --once` for a single polling cycle or invoke it from your own scheduler. Use the same provider configuration on the UI and worker if you enable `--llm`. A worker crash can leave a reservation marked running. Inspect the external job before recording a resolution. A separate process enables a separate deployment boundary. The example itself runs both processes under the local operator's identity.

The reference fits a tiny supervised next-token model on a CPU, creates content-addressed dataset and checkpoint artifacts, and evaluates baseline and candidate on distinct development and sealed task families with generated inputs. Use `reference --approve-example` to opt into scripted approvals for the bundled reference only. Review the release decision separately. The generous demonstration latency threshold accommodates noisy local timings. For a real workload, provide your own data, immutable artifacts, independently controlled holdout and latency protocol.

Run `python -m modelmm_platform benchmark` to grade decision traces and side effects across six cases. The [learning labs](LEARN.md) show the concepts and sources behind the implementation.

## How the agents work

```mermaid
flowchart TD
    A["Scenario and decision memory"] --> B["Specialist agents"]
    B --> C["Critic and supervisor"]
    C -->|Evidence gap| A
    C -->|Proposal| D["Human review"]
    D -->|Approve| E["Tool runner"]
    E --> A
```

| Role | Responsibility | Evidence |
| --- | --- | --- |
| Data | Enforce train scope and surface dataset risks | Validation artifact, rights and leakage attestations |
| Training | Check training readiness | Recipe reference and available training slots |
| Evaluation | Check the test oracle, development results and sealed readiness | Oracle, holdout and release criteria |
| Resources | Check affordability on each proposal | Cumulative reservation ledger |
| Critic | Challenge specialist recommendations | Specialist decisions and bounded aggregate facts |
| Supervisor | Persist a proposal only when all required checks support it | Versioned snapshot and agent trace |

Specialists run in parallel. The critic consumes their decisions. The supervisor rejects stale deliberations before committing any proposal, and the runner checks recorded human approval before invoking an allowlisted adapter. Every tool result becomes evidence for the next decision.

Persistent state uses SQLite. It records scenario versions, attestations, agent messages, reviews, resource reservations and tool outcomes. Restoring a scenario creates a new revision and requires new evidence attestations. Previously reserved resources carry forward. A configured candidate can skip generation, validation and training. A failed development comparison returns to the baseline and allows another scenario. Once sealed evaluation starts, its scope and statistical gates are fixed and the project gets one sealed attempt.

## Connect a project

Start with the generated `scenario.json` and use your own baseline, family splits and adapter commands. Set `training_slots` and `budget` to your resource limits. Configure immutable model and dataset identifiers.

```sh
python -m modelmm_platform --db team.sqlite configure scenario.json --reason "Initial experiment"
python -m modelmm_platform --db team.sqlite attest oracle --revision 1 --reference "eval-protocol-v1"
python -m modelmm_platform --db team.sqlite plan
python -m modelmm_platform --db team.sqlite status
```

Record rights, leakage and recipe attestations after reviewing the source material for training. Record holdout independence and frozen criteria before proposing sealed evaluation. The references can point to local provenance reports, manifests, review tickets or experiment IDs. Attestations are operator decisions and the platform preserves their references. Domain-specific validation must happen in your tools and review process.

Each adapter reads a JSON request from standard input and returns a JSON result on standard output. The [adapter contract](README.md#connect-your-tools) explains every request and response. Integrate your teacher, validator, trainer and evaluation harness behind that contract. The training adapter can wrap an existing LoRA, full fine-tuning or managed training job. Configure adapters only from trusted sources. After a crash, verify that external work ended before resolving a running action. Use immutable artifacts and the action ID for idempotency in your own tools.

Change a budget, swap an adapter or screen another checkpoint by configuring a revised scenario. Pending approvals are invalidated. The next plan acts on the new configuration. Final release review is explicit and records a decision without deploying the model.

## Optional LLM agents

The built-in policies run offline. To add LLM advice from data, training, evaluation, budget and critic perspectives, use `--llm` with `plan`, `advance` or `serve`. Configure `MODELMM_LLM_URL`, `MODELMM_LLM_MODEL` and, if required, `MODELMM_LLM_KEY` for an OpenAI-compatible chat endpoint. The endpoint must be HTTPS or a local loopback endpoint.

Only structured facts such as stage, budget, attestation booleans and prior gate outcomes leave the process. No raw task outputs, evidence reference text, artifact addresses, or commands are passed to the model. Each advice response has a bounded schema. An LLM can recommend support or ask to hold for evidence. It cannot approve an action, execute a tool, override a policy block or relax a release threshold. A malformed response holds the proposal for review.

## Deployment scope

The dashboard is a trusted local operator interface bound to loopback. Run it only on a machine where local users can be trusted with the project. Use a separate environment for sealed data and pass only aggregate or paired outcomes back from evaluation. Production environments should supply their own authenticated reviewer identity, service isolation, backend scheduling and secret management. The demo uses synthetic adapters. Live LLM calls, managed training and deployment require operator integrations.
