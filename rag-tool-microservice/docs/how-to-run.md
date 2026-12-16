# How to Run — rag-tool-microservice

This tool hosts **no models** — embedding, reranker and VLM are all
bring-your-own HTTP endpoints (self-hosted or a cloud API). Only the
ingestion/retrieval split and the mcp gateway are containers you run here.

> **Which endpoints to call:** prefer the **structured pipeline**
> (`/structured/ingest/*`, `/structured/retrieve`/`/structured/answer`, or
> the `*_doc_structured` MCP tools) as the recommended default, especially
> for image/table-heavy documents like operational manuals — see
> [`../README.md`](../README.md#which-ingestionretrieval-pipeline-should-i-use)
> for the full comparison. The plain `/ingest/*` + `/retrieve`/`/answer`
> endpoints shown below still work unchanged for documents ingested that way.

## Docker Compose (local dev / smoke-testing)

```bash
cp .env.example .env     # set RAG_API_KEY, MCP_API_KEY, PG_CONNECTION_STRING + EMBEDDING/RERANKER/VLM endpoints
docker compose up --build
# mcp: http://127.0.0.1:9800/mcp, with Authorization: Bearer $MCP_API_KEY (loopback only)
# ingestion-service, retrieval-service: internal, no published port. Reach them with
#   docker compose exec retrieval-service curl -H "X-API-Key: $RAG_API_KEY" localhost:8000/health
```

No pgvector instance yet:

```bash
# .env: PG_CONNECTION_STRING=postgresql+psycopg://postgres:postgres@pgvector:5432/rag?sslmode=disable
docker compose --profile bundled-db up --build
```

Build/run a single service independently, e.g.:

```bash
docker build -f ingestion-service/Dockerfile -t ingestion-service .
docker build -f retrieval-service/Dockerfile -t retrieval-service .
docker build -t rag-mcp ./mcp
```

## Kubernetes (Helm) — primary deployment path

Plain `helm upgrade --install` of the chart at
[`helm/charts/rag-tool`](../../helm/charts/rag-tool). The chart deploys
`ingestion-service`, `retrieval-service` and `mcp` as cluster-internal
services; it does **not** bundle a Postgres — point it at one with the
`vector` extension, e.g. a dedicated `rag` database on an existing cluster:

```bash
# from the repo root
cd helm/charts/rag-tool
cp values-cloud.secrets.yaml.example values-cloud.secrets.yaml   # fill in your token(s) + PG_CONNECTION_STRING
helm upgrade --install rag-tool . \
  -f values-cloud.yaml -f values-cloud.secrets.yaml \
  --namespace rag-tool --create-namespace
```

Full walkthrough (building images, creating the `rag` database, proxy
settings, smoke tests): [`kubernetes.md`](kubernetes.md).

## Local (Poetry), no Docker

```bash
export API_KEY="$(openssl rand -hex 32)"   # required; shared by both services + mcp
export ENABLE_API_DOCS=true                # OpenAPI at /docs, local dev only

# ingestion-service
cd ingestion-service && poetry install
export PYTHONPATH="..:."   # so `common_lib` resolves
export PG_CONNECTION_STRING="postgresql+psycopg://postgres:postgres@localhost:5432/rag?sslmode=disable"
export EMBEDDING_ENDPOINT="https://your-embedding-host/embeddings"
poetry run ingestion-service    # :8000

# retrieval-service (new shell)
cd retrieval-service && poetry install
export PYTHONPATH="..:."
export PG_CONNECTION_STRING="postgresql+psycopg://postgres:postgres@localhost:5432/rag?sslmode=disable"
export EMBEDDING_ENDPOINT="https://your-embedding-host/embeddings"
poetry run retrieval-service    # :8000

# mcp (new shell)
cd mcp && poetry install
export INGESTION_SERVICE_URL="http://localhost:9801"
export RETRIEVAL_SERVICE_URL="http://localhost:9802"
export SERVICE_API_KEY="$API_KEY"
export MCP_API_KEY="$API_KEY"   # clients send Authorization: Bearer <this>
poetry run rag-mcp              # :8000/mcp
```

## Troubleshooting

| Symptom | Likely cause / fix |
|---|---|
| `ingestion-service`/`retrieval-service` fail to import `common_lib` locally | Run with `PYTHONPATH` including the repo root (see above), or build via Docker where the Dockerfile copies `common_lib` in automatically |
| `401 Missing or invalid API key` | Send `X-API-Key: <API_KEY>` (services) / `Authorization: Bearer <MCP_API_KEY>` (mcp). All requests get this if the service has no `API_KEY`. mcp→services 401: `SERVICE_API_KEY` must equal the services' `API_KEY` |
| `403 This API key is read-only` / an ingest or delete tool is not listed | That takes the full key, not `API_READ_KEY` / `MCP_READ_API_KEY` |
| mcp exits with `MCP_API_KEY is not set` | Set it, or `MCP_AUTH_DISABLED=true` to run without authentication |
| `413 Request body too large`, or a file rejected for its size or page count | Raise `MAX_UPLOAD_BYTES` / `MAX_UNPACKED_BYTES` / `MAX_DOCUMENT_PAGES` (`MCP_MAX_REQUEST_BYTES` on mcp) |
| `429 Rate limit exceeded` | Raise `RATE_LIMIT_PER_MINUTE` (per process; `0` turns it off) |
| `Server refuses SSL` | Postgres has no TLS. Enable it, or append `?sslmode=disable` to the DSN for a local server |
| Connection timeouts to a model endpoint or proxy (Kubernetes) | Egress NetworkPolicy: add it to `networkPolicy.egress.extraRules` |
| Connection timeouts to a service from another pod (Kubernetes) | NetworkPolicy: add that pod/namespace to `networkPolicy.clients` |
| `403 Path ingestion is disabled` / `outside the allowed ingestion directory` | Set `INGEST_ALLOWED_DIR` to a mounted directory containing the files, or use the base64 endpoints |
| `Embedding service call failed` | `EMBEDDING_ENDPOINT` wrong/unreachable, or missing API key for a hosted endpoint |
| Embedding/VLM/reranker auth `401`/`403` | Set the matching `*_API_KEY` (sent as `Authorization: Bearer`) |
| Reranker errors, results still returned | Reranker unreachable → automatic fallback to vector order (`/health` with a key shows `reranker.last_call_ok: false`; `?probe=true` tests it now); check its endpoint/key, or set `ENABLE_RERANKER=false` |
| VLM errors during ingestion/answering | Wrong endpoint/provider, or model doesn't accept images; set `ENABLE_VLM_CAPTIONING=false` to skip captioning |
| `could not connect` to pgvector | Check `PG_CONNECTION_STRING`; ensure it's reachable from both service containers and the `pgvector` extension is enabled |
