# Startup and developer adoption guide

ModelMM is a reference platform, not a hosted product. Clone it, run the local examples, then replace the generated parts with your own behind the same contracts.

## Run it locally

```sh
git clone https://github.com/AbhilashAgarwalIITJ/modelmm-platform
cd modelmm-platform
python -m unittest -v
export MODELMM_OPERATOR_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
python -m modelmm_platform.workbench
```

No GPU, paid API or third-party package is required for the examples. The optional MCP and model-provider features are the only parts that reach outside the process.

## Build your own workflow

1. Start from [workflow.example.json](workflow.example.json) or a `TEMPLATES` entry.
2. Register typed tools and classify side effects as `write` so they require approval. See [API.md](API.md).
3. Embed `engine.create`, `step`, `review` and `snapshot`, or run the CLI and REST API.
4. Add a workbench lesson in `academy.py` if you want the concept shown beside the run.

## Connect your models and data

- Set `MODELMM_MODELS` to a model file (see [models.example.json](models.example.json)). Keys stay in environment variables. Routing picks by context, cost and quality, with fallback.
- Replace the knowledge corpus by implementing `knowledge.Knowledge`.
- Give memory a namespace per tenant and review what each tool returns; identifiers are redacted before a model sees them.
- For fine-tuning, provide a `lifecycle.Lab` with your trainer and sealed evaluator, each with its own credentials. `lifecycle.command` wraps a trusted subprocess.

## What to decide before production

ModelMM enforces approvals, budgets, scoped tools, one sealed evaluation and redaction. You still own: an authenticated reviewer identity and per-tenant authorization, secret management, encryption and backups, a real trainer and holdout isolation, a qualified model endpoint, and a collector for the metrics and logs. [SECURITY.md](SECURITY.md) lists these boundaries. Do not treat the examples as production-ready.

## Contribute

Keep changes independently runnable with generated fixtures, add tests, and update [COVERAGE.md](COVERAGE.md). See [CONTRIBUTING.md](CONTRIBUTING.md). The project is Apache 2.0.
