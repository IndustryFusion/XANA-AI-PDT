# Architecture — Microservice Split

`rag-tool-microservice` is built as **three independently deployable
services** (instead of a single combined RAG service behind an MCP gateway),
so ingestion and retrieval scale, fail and release on their own schedule. It
hosts **no models** — embedding, reranker and VLM are bring-your-own HTTP
endpoints (self-hosted by you, or IONOS Cloud).

| Service | Owns | Talks to |
|---|---|---|
| `mcp` | Tool surface for MCP clients / agents (FastMCP, streamable-HTTP) | `ingestion-service`, `retrieval-service` |
| `ingestion-service` | PDF/DOCX/Markdown parsing, chunking, pgvector **writes**, document lifecycle (`/documents`) | your embedding endpoint, your VLM endpoint, pgvector |
| `retrieval-service` | Query embedding, pgvector **search**, reranking, grounded answers | your embedding endpoint, your reranker endpoint, your VLM endpoint, pgvector |

`common_lib/` holds the code shared by `ingestion-service` and
`retrieval-service` (settings, logging, pgvector store, the embedding/VLM/
reranker HTTP clients) — each service's Docker build copies it in alongside
its own `src/`, so at runtime the two remain fully independent processes with
no shared state or RPC between them (only pgvector as shared storage).

> Both services also expose a second, parallel **structured (section-aware)
> pipeline** under `/structured/*`, backed by its own isolated pgvector
> collection — see [`../README.md`](../README.md#which-ingestionretrieval-pipeline-should-i-use)
> for when to use it. **It's the recommended default for image/table-heavy
> documents** (e.g. operational manuals); the default page-text pipeline
> described below still applies unchanged for everything else.

```mermaid
flowchart LR
    Orch[MCP client / agent] -->|MCP call| MCP
    subgraph rag-tool-microservice
        MCP[mcp] -->|HTTP| ING[ingestion-service]
        MCP -->|HTTP| RET[retrieval-service]
        ING --> PG[(pgvector)]
        RET --> PG
    end
    ING -->|/embeddings| EMB[Embedding endpoint]
    RET -->|/embeddings| EMB
    RET -->|/rerank| RR[Reranker endpoint]
    ING -->|/v1/chat/completions| VLM[VLM endpoint]
    RET -->|/v1/chat/completions| VLM
    classDef ext fill:#eef,stroke:#88a;
    class EMB,RR,VLM,PG ext;
```

> Embedding, reranker and VLM boxes are **your own** endpoints — self-hosted
> or IONOS Cloud AI Model Hub — configured purely via env vars
> (`*_PROVIDER`/`*_ENDPOINT`/`*_API_KEY`, see `.env.example`). This tool does
> not bundle or manage those model servers.

## Why split ingestion from retrieval

* Ingesting a large manual is CPU/IO-heavy and bursty; answering queries
  needs to stay low-latency and available the whole time. Splitting them
  means a large ingest job never degrades retrieval latency, and each can be
  scaled/autoscaled independently.
* **Independent lifecycles** — a change to the parsing/chunking pipeline is a
  new image tag for `ingestion-service` only; it never touches
  `retrieval-service` or requires redeploying it (and vice versa).

## Deployment

Two equivalent ways to run this, kept in sync:

* **`docker-compose.yaml`** — local development / quick smoke-testing.
* **[`helm/charts/rag-tool/`](../../helm/charts/rag-tool)** (Helm, installed
  with plain `helm upgrade --install`) — the primary deployment path
  (per-component ConfigMap + Secret + Deployment + Service, `_helpers.tpl`,
  no Ingress). All three services are ClusterIP-only — internal to the
  cluster; clients such as the PDT agent reach `mcp` via its Service. Postgres
  (with pgvector) is external to the chart.

`ingestion.enabled` / `retrieval.enabled` / `mcp.enabled` in the Helm chart's
`values.yaml` let each component be installed together in one release, or as
**entirely separate releases** (e.g. `ingestion-service` in its own
release/namespace, redeployed only when a batch ingest run needs a new image
— independent of `retrieval`/`mcp`'s always-on lifecycle). See
[`kubernetes.md`](kubernetes.md) ("Splitting into separate releases") for a
worked example.

See [`kubernetes.md`](kubernetes.md) for Helm install instructions and
[`how-to-run.md`](how-to-run.md) for docker-compose / local (Poetry) setup.

## Swapping a dependency

Every dependency is an adapter behind an env var:

| Want to change | Do this |
|---|---|
| Embedding provider (self-hosted ↔ IONOS Cloud) | `EMBEDDING_PROVIDER=local\|cloud` on both `ingestion-service` and `retrieval-service` |
| Reranker provider (self-hosted ↔ IONOS Cloud) | `RERANKER_PROVIDER=local\|cloud` on `retrieval-service`, or `ENABLE_RERANKER=false` to skip it entirely |
| VLM provider (self-hosted ↔ IONOS Cloud) | `VLM_PROVIDER=local\|cloud` on `ingestion-service` (captioning) and `retrieval-service` (answers) |
| Vector DB backend | Replace `common_lib/store/pgvector_store.py` with a new adapter exposing the same methods |

## Licensing

Every dependency is chosen to be Apache-2.0 compatible (MIT/BSD/Apache-2.0 —
all OSI-approved permissive licenses):

* **`common_lib/store/pgvector_store.py`** talks to pgvector directly via
  plain SQL over **`pg8000`** (BSD-3-Clause, pure Python) instead of
  `langchain_postgres.PGVector` + `psycopg` (LGPL-3.0-only) — avoids a
  copyleft dependency without changing the store's external API.
* **No LangChain.** The chunk record (`common_lib/documents.py`) and the
  token splitter (`common_lib/text_splitter.py`, same algorithm as
  LangChain's `TokenTextSplitter`, on **`tiktoken`**, MIT) are in-house,
  which keeps `langsmith` and its MPL-2.0 `orjson` dependency out.
* **Structured pipeline** relies solely on **Docling** (MIT) as a required,
  non-optional dependency — the previous `pymupdf4llm` alternative converter
  has been removed. (`docling` is no longer installed via
  `poetry install --with structured`; it's a normal core dependency now.)
* The *default* pipeline's `ingestion/pdf_parser.py` originally used
  PyMuPDF (AGPL-3.0/Artifex-commercial). It was replaced by **pdfminer.six**
  (MIT) for text-block layout analysis and **pypdfium2** (Apache-2.0 /
  BSD-3-Clause, bundling PDFium) for page renders and embedded raster
  figures; tables still come from **pdfplumber** (MIT). With that, the full
  runtime dependency tree is permissively licensed — see
  [`SBOM.md`](../../SBOM.md) and [`NOTICE`](../../NOTICE) at the repo root.
