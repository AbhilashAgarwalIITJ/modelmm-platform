# Learn agentic architecture with ModelMM

Run the exercises in order. Each uses the same decision platform and exposes its trace.

## Lab 1 · Follow the agent loop

```sh
python -m modelmm_platform demo --interactive --output learn-agent
python -m modelmm_platform --db learn-agent/platform.sqlite serve
```

Open the URL printed by the server. Inspect the tool request and the data, training, evaluation, budget and critic findings. Approve generation, run the approved tool and compare the next proposal with the previous one. Each action has a trace, a human decision and an outcome. Audit links in an agent finding identify the supporting attestation when present.

## Lab 2 · Grade the workflow itself

```sh
python -m modelmm_platform benchmark --output learn-evals
```

Open `learn-evals/results.json` and the linked-by-path HTML reports. Predict what should happen if the oracle is missing, a human declines, the provider becomes unavailable, or the budget is cut after approval. Check both the reported decision and whether the tool actually ran. Successful cases show one approved action leading to a fresh plan, plus an end-to-end sealed release review.

## Lab 3 · Train the reference model

```sh
python -m modelmm_platform reference --approve-example --output learn-cpu
```

The reference example trains and scores a small, supervised next-token model on generated ticket-routing tasks. It has no network downloads or GPU requirements. Inspect the dataset, baseline, validation report and trained weights in `learn-cpu/artifacts`. Open `learn-cpu/dashboard.html` and compare development and sealed results. Think about which changes would require new approval or fresh holdout families. The reference uses a tiny linear model and generated data, so its scores demonstrate the pipeline.

## Lab 4 · Screen before training

Start the [workbench](PLATFORM.md#quick-start) and run `screen-sufficient`, then `screen-gap`. Predict each decision from the `compare` evidence before you run `decide`. Next, start a new run, approve `compare`, set the budget to 0 and run the next node. Confirm that the step fails, that spending is unchanged and that no decision appears. The [screening guide](PLATFORM.md#screen-checkpoints-before-training) has the CLI equivalent.

## Lab 5 · Let a model choose the next step

Run the `agent` template in the [workbench](PLATFORM.md#quick-start). Open `investigate` and match each tool call to the evidence it returned. Run it again with `simulate_outage` set to `true`, and then with a `token_budget` of `500`. Explain which component made each decision: the model or the code. Finally, compare this run with `knowledge`, which answers a policy question with a fixed graph. The [agent guide](PLATFORM.md#run-a-bounded-agent) covers real models.

## Lab 6 · Follow a model change from gap to release

Run `dataset` first and explain why its result is not ready. Then run `finetune` and approve each step after reading its request. Find the measured gap, the chosen recipe, the development diagnosis and the sealed interval. Start a second run on the same project and explain where it stops.

## Lab 7 · Memory and redaction

Run `agent` and open the evidence for a tool call that returns an email. Compare the stored evidence, which keeps the original, with what the model was sent, which is redacted. Notice the `recall_memory` call that brings back an earlier onboarding note. Then read `memory.py` and explain how recall balances term overlap against recency.

## Lab 8 · A team that can disagree

Run `team` with a budget-only question, then with one that spans budget and policy. Watch which specialists the router consults and read the verdict. Find a question where one specialist answers and another abstains, and explain why the platform keeps the dissent instead of voting.

## Architecture map

| Concept | What to inspect |
| --- | --- |
| Chaining and routing | Generation produces an artifact for validation and training. An existing checkpoint routes directly to development screening. |
| Parallel specialist work | Each specialist reviews the same bounded facts within its own remit. |
| Supervisor and critic | The supervisor routes a fixed workflow. The critic reads the specialist votes, and any unresolved objection stops the proposal. |
| Context and memory | SQLite stores versioned decisions, evidence attestations, tool results and approval traces. Provider calls receive a minimized aggregate context. |
| Evaluation feedback | Development results determine whether sealed evaluation can be proposed. A failed development gate leaves the baseline in place. |
| Human review and tool boundaries | Reviewers see a tool preview. Execution checks the approval and request fingerprint, reserves cost, and records the outcome. |
| Workflow evaluation | The benchmark grades decisions, observed tool execution and charged budget. This complements the held-out evaluation of the trained candidate. |

Optional `--llm` adds role-specific advice within the allowed stage. The core design uses configured stage routing and specialist parallelism. It does not require dynamic task decomposition or a vector database. The separate `agent` template shows model-chosen tool calls.

## Public references

- Anthropic describes chaining, routing, parallelization, orchestrator-workers and evaluator-optimizer patterns. ModelMM adopts the patterns that fit a fine-tuning workflow with known stages. [Building effective AI agents](https://www.anthropic.com/research/building-effective-agents)
- OpenAI describes risk-based safeguards and human review at the tool boundary. ModelMM binds approval to the adapter request and keeps execution authority with the worker. [A Practical Guide to Building AI Agents](https://openai.com/business/guides-and-resources/a-practical-guide-to-building-ai-agents/) · [Guardrails and human review](https://developers.openai.com/api/docs/guides/agents/guardrails-approvals)
- Anthropic distinguishes a trace from an outcome. The benchmark checks both the decisions recorded by the harness and the side effects implied by the action and budget ledgers. [Demystifying evals for AI agents](https://www.anthropic.com/research/demystifying-evals-for-ai-agents)
