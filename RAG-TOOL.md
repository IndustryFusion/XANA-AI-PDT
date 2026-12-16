# RAG Tool

Retrieval-augmented generation (RAG) microservices for technical documents
such as equipment manuals, maintenance procedures and spec sheets: ingestion
(PDF/DOCX/Markdown → pgvector), retrieval with reranking and grounded answers,
and an MCP tool gateway for agents. Models (embedding, reranker, VLM) are
bring-your-own HTTP endpoints.

| Path | Contents |
|---|---|
| [`rag-tool-microservice/`](rag-tool-microservice/README.md) | `ingestion-service`, `retrieval-service`, `mcp` gateway, shared `common_lib`, Docker Compose setup and docs |
| [`helm/charts/rag-tool/`](helm/charts/rag-tool) | Helm chart for Kubernetes deployment |
| [`SBOM.md`](SBOM.md) | Software bill of materials with license review |
| [`sbom/`](sbom) | Machine-readable CycloneDX SBOMs, one per service image |

Getting started: [`rag-tool-microservice/docs/how-to-run.md`](rag-tool-microservice/docs/how-to-run.md).

## License

Licensed under the [Apache License 2.0](LICENSE). See [`NOTICE`](NOTICE) and
[`SBOM.md`](SBOM.md) for third-party components.
