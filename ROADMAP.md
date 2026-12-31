# Progress and prioritized backlog

| Phase | Deliverable and acceptance | State |
| --- | --- | --- |
| 1 · Audit | Re-run the 20 baseline tests, synthetic demo, CPU training and six workflow cases. Prioritize unsafe side effects and reuse over additional agent roles. | Baseline verified |
| 2 · Target | Document researched trade-offs and decisions in [RESEARCH.md](RESEARCH.md). Freeze an independently testable local scope. | Implemented |
| 3 · Core | Typed tools, declarative dependency graph, persistent runs, approval, retry, cancellation, audit and recovery. | Implemented and tested locally |
| 4 · Examples | Preserve real CPU and synthetic fine-tuning. Exercise new core with knowledge and review flows. | Two new domains verified. Flagship migration planned. |
| 5 · Learning | Side-by-side concept and run views, graph, inspectable outputs, interview prompts and exercises. | Two live labs plus existing fine-tuning labs |
| 6 · Hardening | Token-scoped REST, local trace export, namespace isolation and concurrent claims. Docker template and production boundary docs. | Tested locally. Docker and hosted deployment unqualified. |
| 7 · Review | Assess architecture, learning, adoption and security against the release scope. | See review below |

## Next milestones

1. Carry the flagship lifecycle, with inference-first checkpoint comparison and sealed isolation, through the new generic engine. Verify equivalence before deprecating any old entry point.
2. Integrate an externally isolated trainer with explicit scoped credentials and cancel/reconcile operations. Add public or generated coverage and leakage fixtures and validate a real LoRA run.
3. Qualify enterprise authentication, protected artifact storage and tenant policies, distributed orchestration and OpenTelemetry collection. Fail load and recovery tests before enabling real workloads.
4. Extend the tested local MCP example to remote transport only after selecting an interoperability target and identity model. Keep discovery and authorization separate.
5. Add hybrid retrieval, provider routing and token budgets, calibrated judge comparisons and online telemetry when representative data and provider measurements are available.
6. Maintain third-party attribution and dependency inventories for the owner-approved Apache 2.0 release.

## Release review

| Perspective | Evidence and remaining gaps |
| --- | --- |
| Architecture | A new pluggable graph is exercised by two domains. It deliberately leaves specialized fine-tuning invariants in their existing runtime until an equivalence suite exists. |
| Learner | Live examples surface a cited answer, intentional abstention, and an approval-gated export. Later lessons should add model routing and larger failure scenarios as they become runnable. |
| Startup | A packaged CLI, API, adapter contracts and deployment files are available. Run the local CPU example before budgeting accelerator work. Distributed execution and live provider isolation need an adoption pilot. |
| Enterprise security | Auth roles, stale review rejection, namespace retrieval, double-claim prevention and trace minimization have tests. Workspace tokens are shared role identities. SSO, authorization per project and network isolation require enterprise infrastructure. |
