# RAG Tool — Microservices (`rag-tool-microservice`)

A multimodal retrieval-augmented generation (RAG) tool for PDF/DOCX/Markdown
documents, split into independently deployable services so ingestion and
retrieval scale on their own, and exposed to agents as an MCP tool server.
It hosts **no models** — embedding, reranker and VLM are bring-your-own HTTP
endpoints (self-hosted, or a cloud provider such as IONOS Cloud).

## Services

| Service | Role |
|---|---|
| `mcp` | FastMCP tool gateway — the only surface an MCP client / agent talks to |
| `ingestion-service` | Parses PDF/DOCX/Markdown, chunks, writes vectors to pgvector, owns document lifecycle |
| `retrieval-service` | Embeds queries, searches pgvector, reranks, generates grounded answers |
| `common_lib` | Code shared by `ingestion-service`/`retrieval-service` (settings, logging, pgvector store, HTTP clients) — not a standalone service |

See [`docs/architecture.md`](docs/architecture.md) for the full design
rationale and diagrams.

## Which ingestion/retrieval pipeline should I use?

There are two parallel, isolated pipelines (separate pgvector collections —
ingesting/querying through one never sees data from the other):

| | Default (page-text) | **Structured (recommended default)** |
|---|---|---|
| Endpoints | `/ingest/*`, `/retrieve`, `/answer` | `/structured/ingest/*`, `/structured/retrieve`, `/structured/answer` |
| MCP tools | `ingest_manual_*`, `answer_from_manuals`, `search_doc`, `list_manuals`, `delete_manual` | `ingest_doc_structured_*`, `answer_from_doc_structured`, `search_doc_structured`, `list_docs_structured`, `delete_doc_structured` |
| Input formats | PDF only | PDF, DOCX, Markdown |
| Chunking | Raw page text blocks | Section/subsection-aware (heading-path), preserves table/heading structure |
| Tables | `pdfplumber` grid detection | Docling **TableFormer** — clean markdown, merged cells/multi-line headers preserved |
| Figures | Any embedded raster image ≥64×64px (pypdfium2) | Layout-model-classified `picture`/`figure` regions (more precise) |
| Citations | filename + page | filename + page + section **breadcrumb** (e.g. "4.3 Nozzle Replacement") |

**Use the structured pipeline (`*_structured` tools / `/structured/*`
endpoints) by default, especially for image/table-heavy operational
manuals** — it's materially more accurate on tables and figures. Only use
the default page-text pipeline for documents already ingested that way, or
where the extra Docling conversion cost isn't worth it. See "Smoke test:
base vs structured pipeline" in
[`docs/kubernetes.md`](docs/kubernetes.md) for measured numbers, and
`common_lib/settings.py`'s `STRUCTURED_*` keys for tuning.

## Run it

* **Docker Compose** (local dev / smoke-testing): [`docs/how-to-run.md`](docs/how-to-run.md)
* **Kubernetes / Helm** (primary deployment path): plain
  `helm upgrade --install` of the chart at
  [`../helm/charts/rag-tool`](../helm/charts/rag-tool), pointed at a
  Postgres with the `vector` extension (a dedicated `rag` database on an
  existing cluster works fine) — see [`docs/kubernetes.md`](docs/kubernetes.md)
  or the short version in
  [`docs/how-to-run.md`](docs/how-to-run.md#kubernetes-helm--primary-deployment-path).

  Bring-your-own model throughout (self-hosted OpenVINO Model Server, or a
  cloud provider such as IONOS Cloud, Claude, OpenAI, or any
  OpenAI-API-compatible service). Verified end-to-end on RKE2.

```bash
cp .env.example .env     # set RAG_API_KEY, MCP_API_KEY, PG_CONNECTION_STRING + EMBEDDING/RERANKER/VLM endpoints
docker compose up --build
# mcp: http://127.0.0.1:9800/mcp  (loopback only; the other services are not published)
```

## Access control

Every service requires an **API key** on every route except `/health` and `/ready`, and
refuses requests (the mcp gateway: refuses to start) when none is configured.
There are two levels:

| Key | Access | Env vars |
|---|---|---|
| Full | All routes and tools | `API_KEY` (compose: `RAG_API_KEY`), `MCP_API_KEY` |
| Read-only | Queries and listing; no ingest, update or delete | `API_READ_KEY` (compose: `RAG_API_READ_KEY`), `MCP_READ_API_KEY` |

The services take `X-API-Key: <key>` or `Authorization: Bearer <key>`, the mcp
gateway `Authorization: Bearer <key>`, and the gateway forwards with
`SERVICE_API_KEY`. Give an LLM agent the read-only key unless it really has to
change documents: a prompt-injected agent can then neither delete nor poison the
knowledge base. The Helm chart generates both keys into the Secret
`<release>-auth`. Running without keys takes an explicit `AUTH_DISABLED=true` /
`MCP_AUTH_DISABLED=true` (Helm: `auth.enabled: false`).

In Kubernetes, **NetworkPolicies** add network isolation (on by default):
ingestion-service, retrieval-service and mcp only accept traffic from
`networkPolicy.clients`, and outbound traffic is limited as well. The chart has
no Ingress or NodePort; everything is internal to the cluster.

Requests are limited too: `MAX_UPLOAD_BYTES`, `MAX_UNPACKED_BYTES`,
`MAX_DOCUMENT_PAGES`, `RATE_LIMIT_PER_MINUTE` (see `common_lib/settings.py`).
Postgres connections require TLS unless the DSN says `sslmode=disable`.
OpenAPI docs (`/docs`) are off unless `ENABLE_API_DOCS=true`.

Server-side path ingestion (`/ingest/path`, `/ingest/paths`,
`/ingest/folder`, `/structured/ingest/path` and the matching MCP tools) is
**disabled** unless `INGEST_ALLOWED_DIR` names a directory; only files that
resolve (symlinks followed) inside it are accepted. Use the base64 upload
endpoints/tools otherwise.

## Realms

One deployment can keep the documents of several realms apart, for example the realms of an identity
provider whose users must not see each other's documents. Every route of the structured pipeline and every
`*_structured` tool of the gateway (and `get_ingestion_job` with `structured`) takes an optional `realm`:
letters, digits, `.`, `_` and `-`, at most 64. A realm has its own collection, `<STRUCTURED_INDEX_NAME>@<realm>`,
so storing, listing, searching, describing and deleting with a realm touch only its documents; without one the
shared index is used as before. A file in two realms is two documents, and deleting it in one keeps the other's
copy, original file included. The gateway's `describe_doc_structured` sets a document's description, and
`search_doc_structured` takes `filenames` to search several documents.

The caller sets the realm, as it sets the rest of the request: whoever holds a key decides. A client serving
users of several realms has to take it from the user's verified identity, never from the user's request; XANA
takes its own deployment's realm.

## Add it to opencode as an MCP tool

Once `mcp` is up (Docker Compose above, or port-forwarded from
Kubernetes), register it as a **remote** MCP server in opencode's
config (`opencode.json` — see [opencode config
docs](https://opencode.ai/docs) for full schema and project/global scope):

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "rag-tool": {
      "type": "remote",
      "url": "http://localhost:9800/mcp",
      "headers": { "Authorization": "Bearer {env:RAG_MCP_TOKEN}" },
      "enabled": true
    }
  }
}
```

* Point `url` at wherever `mcp` is actually reachable — `http://localhost:9800/mcp`
  for local Docker Compose or a `kubectl port-forward`, or the in-cluster
  Service URL (`.../mcp` path) for clients running in Kubernetes. If the gateway requires a key, export `RAG_MCP_TOKEN` (its
  `MCP_API_KEY`, or `MCP_READ_API_KEY` for query tools only) before starting
  opencode.
* opencode only loads config at startup — **restart opencode** after adding
  or changing this block for it to take effect.
* Once loaded, the tools listed in [`docs/kubernetes.md`](docs/kubernetes.md#ingestion-service-api-reference)
  (`answer_from_doc_structured`, `search_doc_structured`, `ingest_manual_path`,
  `list_manuals`, etc.) become available to opencode's agents.

### Test the MCP endpoint directly (without a client)

`mcp` speaks MCP's `streamable-http` transport at `/mcp`, so a plain `curl`
JSON-RPC call is enough to sanity-check it's alive before wiring up a client:

```bash
# 1. initialize handshake — expect a 200 with server info + capabilities
curl -s -i -X POST http://localhost:9800/mcp \
  -H "Authorization: Bearer $RAG_MCP_TOKEN" \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"test-client","version":"1.0"}}}'

# 2. list the registered tools
curl -s -X POST http://localhost:9800/mcp \
  -H "Authorization: Bearer $RAG_MCP_TOKEN" \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}'
```

(Drop the `Authorization` header if no key is configured.) A plain
`GET /mcp` returns `405 Method Not Allowed` without a key configured, or
`401 Unauthorized` with one — either confirms the server is up.

### Ingestion has its own API, separate from retrieval

`ingestion-service` exposes its own REST API (`/ingest/path`,
`/ingest/base64`, `/ingest/paths`, `/ingest/folder`, `GET /documents` to list
what's ingested, `DELETE /documents/{filename}` to remove one) — completely
separate from `retrieval-service`'s (`/retrieve`, `/answer`), each with its
own Deployment/Service/ConfigMap/Secret in the Helm chart. The structured
pipeline mirrors this under `/structured/*` with its own separate index (see
"Which ingestion/retrieval pipeline should I use?" above — **prefer it for
image/table-heavy documents**). `mcp` presents both as one unified tool
surface to MCP clients (`ingest_manual_path`/`list_manuals`/
`delete_manual` → ingestion-service; `answer_from_manuals`/`search_doc` →
retrieval-service; `ingest_doc_structured_*`/`answer_from_doc_structured`/
`search_doc_structured`/`list_docs_structured`/`delete_doc_structured` → the
structured pipeline; `get_ingestion_job` tells whether a base64 upload to either
pipeline worked). Full endpoint
reference: [`docs/kubernetes.md`](docs/kubernetes.md#ingestion-service-api-reference).

## Tests

```bash
# from this directory, in an environment with the service's `poetry install --no-root`
python -m pytest ingestion-service/tests   # or retrieval-service/tests, mcp/tests; common_lib/tests runs with either service's
```

One run per service, as each has its own `src` package. The tests of a retry
after a failed ingestion need a Postgres with pgvector, named by
`TEST_PG_CONNECTION_STRING`, and those of the chart need `helm` (3.13 or later);
without them they are skipped. CI runs all of them on every pull request
(`.github/workflows/rag-tool.yml`) except one that downloads docling's models.

## Layout

```
rag-tool-microservice/
├── common_lib/                # shared settings/logger/clients/store
├── ingestion-service/          # writes: parsing, chunking, pgvector
├── retrieval-service/          # reads: embed query, search, rerank, answer
├── mcp/                        # FastMCP tool gateway
├── examples/client.py          # end-to-end MCP client (ingest + ask)
├── docker-compose.yaml         # local dev / smoke-testing
├── .env.example
└── docs/{architecture,how-to-run,kubernetes}.md

Helm chart (primary deployment): ../helm/charts/rag-tool/
```

## License

Apache-2.0 — see [`../LICENSE`](../LICENSE). The full runtime dependency
tree is permissively licensed; see [`../SBOM.md`](../SBOM.md) and
[`../NOTICE`](../NOTICE) for third-party components, and
[`docs/architecture.md`](docs/architecture.md#licensing) for the
dependency choices behind that.
