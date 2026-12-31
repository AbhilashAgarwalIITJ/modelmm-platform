# Security and deployment boundaries

## Threat model

| Risk | Enforced in the reference | Deployment responsibility |
| --- | --- | --- |
| Fabricated or ungrounded answers | A deterministic check measures how much of an answer is supported by its cited evidence. A judge is calibrated against labels before it is trusted. | Word overlap misses paraphrase and subtle fabrication. Keep a human reviewer for consequential answers. |
| Untrusted source text or tool responses | Knowledge is extracted with citations. Reference code is parsed and never run. Registry and typed results bound the tool interface. Optional fine-tuning advice cannot authorize an effect. | Permit only approved connectors. Scope input context and limit egress. Prove adversarial cases against the actual tools and models. |
| Prompt injection through agent tool results | Agents can hold only registered read tools. Unknown tools and invalid arguments are refused. Saving an answer needs a separate approval. A test runs a model that obeys an injected document. | An injected document can still distort an answer. Review evidence, limit which data tools return and test your own model. |
| Data sent to model providers | Offline by default. Keys are read from the environment and are left out of results. Tool results are redacted for common identifiers before the model sees them, and memory is redacted on write. | The question and tool results go to each configured endpoint, including fallbacks. Approve every provider for that data. Redaction is pattern-based and misses names and paraphrases. Review which data each tool returns. |
| Unauthorized tool effects | Write tools require a human decision and exact request fingerprint. The claim and state transition are transactional. | Verify reviewer identity through an external identity provider and store immutable audit records. |
| Tenant memory isolation | Each memory store is namespaced, and recall is scoped to one namespace. A test confirms that one namespace cannot read another. | This is in-process isolation, not authenticated multi-tenancy. Combine it with per-tenant credentials and storage. |
| Data exposure | Local bearer scopes separate readers and operators. Trace export omits inputs, secrets and reviewer text. Each workspace uses its own named database. | Supply encryption at rest, scoped credentials, per-tenant authorization, separation of duties, retention and deletion policies. Review previews and results are visible to the authorized workspace. |
| Sealed data reaching planning or training | A screening scenario has no field for sealed or training families. The bundled evaluator generates development tasks only. The lifecycle allows one sealed attempt per project and stores aggregate results only. Results outside the listed families are rejected. | Keep sealed data in a separate service. The platform cannot detect a sealed family that an operator lists as development. |
| Duplicate work and ambiguous writes | Concurrent workers claim once. The review export uses a stable key and atomic file publication. In-flight claims require reconciliation. | For other effects, verify native idempotency with the external service and preserve results across worker outages. |
| Resource exhaustion | Request-size, per-role request-rate and concurrent-operation bounds are enforced in the local API. | Apply proxy and network limits for abusive or unauthenticated clients. Providers and external tools need their own latency and cost limits. |
| Supply chain | The reference needs no runtime packages by default. MCP is a pinned optional extra with an integration test. | Use controlled images, dependency scan and lock tooling, verified updates and restricted plugin deployment. |

There is no OS sandbox for a registered Python handler. Only integrate trusted code. Run external/untrusted workloads in isolated workers with minimal mounts, scoped credentials and explicit network policy. Local cancellation stops new work and does not terminate an already-running handler. Never publish raw sealed datasets or expose the development HTTP server directly to the internet.

## Docker

Build the image and bind the host port to loopback. Use a private data directory writable by service UID 65532. The token variables should come from an approved local secrets mechanism.

```sh
docker build -t modelmm-workbench .
docker volume create modelmm-data
docker run --rm -p 127.0.0.1:8100:8100 -e MODELMM_OPERATOR_TOKEN \
  -v modelmm-data:/data modelmm-workbench
```

For a private pilot put the workbench behind an authenticated reverse proxy with TLS, request limits and restricted network ingress. Keep tokens in a secret store, mount workspaces separately, back up SQLite using its backup API, and rehearse restoration. The Docker example covers the workbench and standard-library tools. Its entrypoint is smoke-tested locally; the image build is not run in this project. Metrics and logs exclude payloads and are redacted. Real model services, trainer environments and separate deployment credentials remain operator integrations.

Report suspected vulnerabilities privately to the repository owner. Do not include secrets or sensitive project data in a public issue.
