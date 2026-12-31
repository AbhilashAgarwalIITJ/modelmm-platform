# Progress and prioritized backlog

| Phase | Deliverable and acceptance | State |
| --- | --- | --- |
| 1 · Audit | Re-run the 20 baseline tests, synthetic demo, CPU training and six workflow cases. Prioritize unsafe side effects and reuse over additional agent roles. | Baseline verified |
| 2 · Target | Document researched trade-offs and decisions in [RESEARCH.md](RESEARCH.md). Freeze an independently testable local scope. | Implemented |
| 3 · Core | Typed tools, declarative dependency graph, persistent runs, approval, retry, cancellation, audit and recovery. | Implemented and tested locally |
| 4 · Examples | Preserve real CPU and synthetic fine-tuning. Exercise new core with knowledge and review flows. | Two new domains verified. Checkpoint screening, the first flagship stage, now runs on the engine. |
| 5 · Learning | Side-by-side concept and run views, graph, inspectable outputs, interview prompts and exercises. | Five live workbench labs plus existing fine-tuning labs |
| 6 · Hardening | Token-scoped REST, local trace export, namespace isolation, concurrent claims, run metrics and redacted logs. Docker template and production boundary docs. | Tested locally. The container entrypoint is smoke-tested; the image build and hosted deployment are not run here. |
| 7 · Review | Assess architecture, learning, adoption and security against the release scope. | See review below |
| 8 · Checkpoint screening | Compare existing checkpoints on shared development families before proposing training. Record evidence, resource estimate and reason. | Implemented and tested locally on generated data. See below. |
| 9 · Agent loop | Model-chosen read tools with routing, fallback, token and cost budgets, grounded termination and an evaluation set. | Implemented and tested offline with scripted models and a local HTTP endpoint. No live model qualified. |
| 10 · Dataset quality | Target validation, near-copy search, development leakage, behavior coverage and a reviewed cleaning step. | Implemented and tested locally on generated data with planted defects. Paraphrases are not detected. |
| 11 · Lifecycle on the engine | Screening, data checks, recipe choice, training, development, one sealed evaluation and release review in one run. | Implemented and tested. Results match the original runtime on the CPU reference. No GPU trainer tested. |
| 12 · Memory and privacy | Namespaced working, episodic and semantic memory, overlap-and-recency recall, consolidation, compression, and identifier redaction wired into the agent. | Implemented and tested locally. Redaction is pattern-based. |
| 13 · Multi-agent team | Trigger-based specialist selection, parallel scoped investigation and disagreement-preserving verdicts over the agent loop. | Implemented and tested locally with scripted models. |
| 14 · Judging and grounding | Answer grounding in cited evidence, judge calibration against labels, threshold selection and disagreement reporting. | Implemented and tested locally. Grounding is word overlap; the judge is rule-based. |
| 15 · Metrics and logging | Payload-free run metrics, latency percentiles, agent cost totals and redacted JSON-lines logs. Container entrypoint smoke-tested. | Implemented and tested locally. The image build is not run in this environment. |

## Agent loop increment

**Verified locally with automated tests**

- The next tool call depends on earlier results. Unknown tools, invalid arguments and missing citations are returned as errors that the model can correct.
- Routing respects context size, cost and quality. Outages and repeated mistakes move the run to another model.
- Token and cost budgets stop a run before a request that could exceed them. Repeated calls, step count and time are also bounded.
- A model that obeys an injected document cannot reach a write tool. Saving an answer needs approval.
- The chat completions adapter works against a local test server, including malformed responses.

**Remaining**

- No live model has been tested. The offline stand-ins are rules, and their evaluation scores check only the harness.
- Citations are checked for existence, not for support. There is no calibrated judge.
- There is no context compression, long-term memory, delegation between agents, streaming or response cache.
- The fine-tuning specialists still use their fixed roles and do not run on this loop.
- One investigation is one workflow step, so it cannot resume midway.

## Checkpoint screening increment

**Verified locally with automated tests**

- A sufficient checkpoint is shortlisted and no training is proposed. A measured gap leads to a training proposal that starts nothing.
- All checkpoints are scored on the same baseline tasks and families, using the existing paired statistics. Retention, critical-failure and latency gates exclude a checkpoint whatever its quality gain.
- A stale approval or withdrawn budget stops the step before inference and reserves nothing. Both are checked again before a training proposal is recorded.
- A failed evaluator keeps its cost reserved and produces no decision or proposal.
- Scenarios have no sealed or training field. The generated sealed families never appear in requests, run state or records.
- The original CLI, governed platform, CPU reference and six-case benchmark still pass.

**Remaining**

- The best of several checkpoints on one development set is an optimistic estimate. The policy does not correct for multiple comparisons, so sealed evaluation remains the confirmation.
- Costs are configured units. They are not measured inference or accelerator usage.
- Real checkpoints, live GPU inference and representative data are untested.

## Next milestones

1. Move remaining users of the original runtime to the `finetune` template, then deprecate the old entry points.
2. Integrate an externally isolated trainer with explicit scoped credentials and cancel/reconcile operations. Add public or generated coverage and leakage fixtures and validate a real LoRA run.
3. Qualify enterprise authentication, protected artifact storage and tenant policies, distributed orchestration and OpenTelemetry collection. Fail load and recovery tests before enabling real workloads.
4. Extend the tested local MCP example to remote transport only after selecting an interoperability target and identity model. Keep discovery and authorization separate.
5. Qualify the agent loop on live models. Add embeddings and hybrid retrieval, calibrated judge comparisons and online telemetry when representative data and provider measurements are available.
6. Maintain third-party attribution and dependency inventories for the owner-approved Apache 2.0 release.

## Release review

| Perspective | Evidence and remaining gaps |
| --- | --- |
| Architecture | A pluggable graph is exercised by two domains and by checkpoint screening. The fine-tuning lifecycle also runs on it, and an equivalence test compares it with the original runtime, which stays available. |
| Learner | Live examples surface a cited answer, intentional abstention, an approval-gated export, and two screening decisions with failure exercises. A bounded agent lesson covers routing, fallback and budgets. Later lessons should add memory and larger failure scenarios as they become runnable. |
| Startup | A packaged CLI, API, adapter contracts and deployment files are available. Run the local CPU example before budgeting accelerator work. Distributed execution and live provider isolation need an adoption pilot. |
| Enterprise security | Auth roles, stale review rejection, namespace retrieval, double-claim prevention and trace minimization have tests. Workspace tokens are shared role identities. SSO, authorization per project and network isolation require enterprise infrastructure. |
