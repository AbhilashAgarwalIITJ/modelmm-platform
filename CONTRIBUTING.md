# Contributing

Keep new changes independently runnable with generated fixtures. Run `python -m unittest -v` and `python -m modelmm_platform benchmark` before submitting. For MCP changes, install the optional extra and run the protocol test. Do not commit datasets, output folders, API credentials or organization-specific examples.

When changing a tool schema, authority level or behavior, increment its version and document migration. When changing an evaluation threshold, preserve the original run's policy and add a regression case. Link new behavior to the learning guide and update the capability matrix. Add new terms to [GLOSSARY.md](GLOSSARY.md) and document new interfaces in [API.md](API.md).

Contributions are published under [Apache 2.0](LICENSE). Third-party works and dependencies retain their own terms. Cite the original sources and describe any imported component or fixture.
