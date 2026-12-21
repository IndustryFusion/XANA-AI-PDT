# Kubernetes deployment — rag-tool

Deploys `ingestion-service` + `retrieval-service` + `mcp` together in a
single Helm release from the chart at `helm/charts/rag-tool` (per-component
ConfigMap/Secret/Deployment/Service, shared `_helpers.tpl`), installed with plain `helm upgrade --install`:

* **Postgres:** the chart does **not** bundle a Postgres pod.
  `ingestion-service`/`retrieval-service` need an external Postgres with the
  `vector` extension — typically a dedicated **`rag`** database on a
  Postgres cluster you already run (see "Create the `rag` database" below).
  For a self-contained Postgres during local testing, use the
  `docker-compose.yaml` in `rag-tool-microservice/` instead.
* **Internal only:** the chart ships no Ingress — all three services are
  ClusterIP and reachable only from inside the cluster (further narrowed by
  the network policies below). Use `kubectl port-forward` for manual access.

This guide is bring-your-own-model: point `ingestion-service`/
`retrieval-service` at whatever OpenAI-API-compatible embedding, reranker and
VLM endpoints you have — a self-hosted **OpenVINO Model Server**, or a cloud
provider such as **IONOS Cloud AI Model Hub**, **Claude**, **OpenAI**, or any
other OpenAI-API-compatible service. `values-cloud.yaml` ships with IONOS
Cloud as a concrete, verified example — swap its `CLOUD_*`/`*_PROVIDER`
values for your provider of choice, the chart itself doesn't care which one
you use. Verified end-to-end on a single-node **RKE2** cluster behind a
corporate proxy.

> **Which pipeline to use:** ingestion/retrieval expose two parallel, index-
> isolated pipelines — the default page-text one (`/ingest/*`,
> `/retrieve`/`/answer`) and the **structured, section-aware one**
> (`/structured/ingest/*`, `/structured/retrieve`/`/structured/answer`).
> **Prefer the structured pipeline as the default for image/table-heavy
> documents** (e.g. operational manuals) — it uses Docling's layout +
> TableFormer models for materially better table/figure accuracy and richer
> section-breadcrumb citations. See "Smoke test: base vs structured
> pipeline" below for measured numbers, and the main
> [`../README.md`](../README.md#which-ingestionretrieval-pipeline-should-i-use)
> for the full comparison table.

## Files

| File | Purpose | Tracked? |
|---|---|---|
| `helm/charts/rag-tool/values.yaml` | Chart defaults / full reference of every key (see inline comments) | yes |
| `helm/charts/rag-tool/values-cloud.yaml` | Example values for a single-release install against IONOS Cloud, images from a local registry | yes |
| `helm/charts/rag-tool/values-cloud.secrets.yaml.example` | Template for the secret values (API tokens, `PG_CONNECTION_STRING`) | yes |
| `helm/charts/rag-tool/values-cloud.secrets.yaml` | Your real provider token(s) and DB DSN — **copy from the example, then fill in** | **no (gitignored)** |

---

## Deploy with `helm upgrade --install`

All paths below are relative to the repository root.

**The images.** A version tag of this repository publishes
`ghcr.io/industryfusion/rag-tool-ingestion-service`, `-retrieval-service` and
`-mcp` with that tag. The chart uses them by default, with the tag
`v<appVersion>` of the chart. For images of your own, push them to your registry
with the same tag, or set `image.tag`, and set `ingestion.image.repository`,
`retrieval.image.repository` and `mcp.image.repository`. `values-cloud.yaml`
already sets them to the local registry below.

### 1. Build images into a local registry (default, for testing)

For a single-node cluster (or any node where you build on the node itself),
the simplest path is a local `registry:2` container — **no external push, no
registry auth, and it sidesteps flaky/proxied pushes to Docker Hub**. RKE2's
containerd pulls from a `localhost` registry over plain HTTP with no extra
config. This is what `values-cloud.yaml` points at by default
(`localhost:5000/...`).

```bash
# start a local registry on the node (once)
docker run -d --name local-registry -p 5000:5000 --restart=always registry:2

# build (from rag-tool-microservice/) and push to it
cd rag-tool-microservice
docker build -f ingestion-service/Dockerfile -t localhost:5000/rag-tool-ingestion-service:v0.1.0 .
docker build -f retrieval-service/Dockerfile -t localhost:5000/rag-tool-retrieval-service:v0.1.0 .
docker build -t localhost:5000/rag-tool-mcp:v0.1.0 ./mcp

docker push localhost:5000/rag-tool-ingestion-service:v0.1.0
docker push localhost:5000/rag-tool-retrieval-service:v0.1.0
docker push localhost:5000/rag-tool-mcp:v0.1.0

curl -s http://localhost:5000/v2/_catalog   # verify all three are there
```

> **Behind a proxy?** The image builds themselves need the proxy for
> `apt-get`/`pip`. Pass it as build args (the Dockerfiles accept them):
> ```bash
> docker build -f ingestion-service/Dockerfile \
>   --build-arg http_proxy="$http_proxy" \
>   --build-arg https_proxy="$https_proxy" \
>   --build-arg no_proxy="$no_proxy" \
>   -t localhost:5000/rag-tool-ingestion-service:v0.1.0 .
> ```

> **Multi-node cluster / real registry:** replace `localhost:5000` in
> `values-cloud.yaml`'s three `image.repository` fields with your registry
> (e.g. `ghcr.io/yourorg/...`) and push there instead. If it's private, create a
> pull secret in the release namespace and set
> `imagePullSecrets: [{name: <secret>}]`.

### 2. Create the `rag` database

`ingestion-service`/`retrieval-service` connect to their own dedicated
**`rag`** database — on an existing Postgres cluster or a standalone
instance, but not shared tables in some other application's database. This
chart doesn't manage cluster-level database creation, so create it once, out
of band, with whatever access you have — e.g. for a Zalando
postgres-operator cluster, add `rag` to its CR's `spec.databases` and let the
operator provision it, or connect as a superuser and run:

```sql
CREATE DATABASE rag OWNER <role>;   -- an existing application role, or a dedicated one
\c rag
CREATE EXTENSION IF NOT EXISTS vector;
```

(`ingestion-service`/`retrieval-service` also attempt
`CREATE EXTENSION IF NOT EXISTS vector` themselves on first connect — see
`common_lib/store/pgvector_store.py` — so the last line above is optional if
the connecting role already has that privilege.)

### 3. Fill in your values files

```bash
cd helm/charts/rag-tool
cp values-cloud.secrets.yaml.example values-cloud.secrets.yaml
```

Edit `values-cloud.secrets.yaml` — paste your model provider's API key/token
(e.g. `CLOUD_*_API_KEY` from `rag-tool-microservice/.env` if using IONOS
Cloud, same token for all three; adjust the key names to match whichever
provider you use instead — OpenVINO Model Server typically needs no key at
all, just an endpoint).

Then tell the chart how to reach Postgres — one of:

* **Explicit DSN (simplest):** set `PG_CONNECTION_STRING` under both
  `ingestion.secret` and `retrieval.secret` in `values-cloud.secrets.yaml`,
  e.g. `postgresql+psycopg://user:pass@host:5432/rag`.
* **Credential lookup (Zalando postgres-operator style):** leave
  `PG_CONNECTION_STRING` empty and set the top-level `postgresCredential`
  block instead. At install time the chart looks up that Kubernetes Secret
  (expects `username`/`password` keys) and builds
  `postgresql+psycopg://<user>:<pass>@<host>/<ragDb>` for both services.
  Always set `namespace` and `host` explicitly — the template's fallbacks
  are not meaningful defaults for your cluster:
  ```yaml
  postgresCredential:
    namespace: postgres                       # namespace of the credentials Secret
    secret: "<role>.<cluster>.credentials"    # operator-generated Secret name
    host: "<cluster>.postgres:5432"           # in-cluster Service host:port
    ragDb: "rag"
  ```
  `lookup` only works against a live cluster — under `helm template` or a
  client-side `--dry-run` it returns nothing and no DSN is rendered.

Precedence per service is: explicit `PG_CONNECTION_STRING` > `postgresCredential`
lookup > the value already stored in the in-cluster Secret from a previous
install.

Edit `values-cloud.yaml` if needed — the image repos default to
`localhost:5000/...` (step 1), and `*_ENDPOINT`/`*_PROVIDER` default to
IONOS Cloud as a worked example. Point them at your own OpenVINO Model
Server, or another cloud provider, instead if you're not using IONOS.
**In a proxied environment, set the `proxy:` block** (see next section);
otherwise leave it blank.

Optionally, persist Docling's HuggingFace model cache (~500 MB) across
ingestion pod restarts: set `ingestion.hfCacheStorage` (e.g. `"2Gi"`) to
create a PVC named `<release-fullname>-hf-cache` (`rag-tool-hf-cache` for a
release called `rag-tool`), and `ingestion.hfCachePvc` to the name of the PVC
to mount — that one, or any pre-existing PVC. The volume is only mounted when
`hfCachePvc` is set.

### 4. Proxy configuration (proxied environments only)

`ingestion-service` needs outbound internet for `tiktoken`'s **one-time**
encoding download (`cl100k_base.tiktoken` from
`openaipublic.blob.core.windows.net`) during the first ingest, plus whatever
your embedding/reranker/VLM endpoints require. Without a proxy on a locked-down
network, the first `/ingest` fails with a `ConnectTimeoutError` on that host.

The chart injects proxy env vars into the ingestion/retrieval pods when the
top-level `proxy:` block is set. `values-cloud.yaml` ships with it blank —
**fill in your network's proxy** (the host below is a placeholder):

```yaml
# values-cloud.yaml
proxy:
  httpProxy: "http://proxy.example.com:3128"
  httpsProxy: "http://proxy.example.com:3128"
  # Keep in-cluster traffic OFF the proxy: cluster DNS + this chart's services.
  noProxy: "localhost,127.0.0.1,.svc.cluster.local,rag-tool-ingestion,rag-tool-retrieval,rag-tool-mcp"
```

Leave `httpProxy`/`httpsProxy` empty (`""`) if the cluster has direct internet access.

Verify it took effect after install:

```bash
kubectl exec -n rag-tool deploy/rag-tool-ingestion -- env | grep -i proxy
# and that the tiktoken host is reachable through it:
kubectl exec -n rag-tool deploy/rag-tool-ingestion -- python3 -c \
  "import urllib.request as u; print(u.urlopen('https://openaipublic.blob.core.windows.net/encodings/cl100k_base.tiktoken', timeout=20).status)"
# -> 200
```

### 5. Install

```bash
cd helm/charts/rag-tool
helm lint . -f values-cloud.yaml -f values-cloud.secrets.yaml
helm upgrade --install rag-tool . \
  -f values-cloud.yaml -f values-cloud.secrets.yaml \
  --namespace rag-tool --create-namespace
```

```bash
kubectl get pods -n rag-tool -w
# expect 3 Running pods: rag-tool-ingestion-*, rag-tool-retrieval-*, rag-tool-mcp-*
# (no Postgres pod — the chart uses your external database)
```

To update a running deployment, rebuild/push the images (step 1) and re-run
the same `helm upgrade --install` command — only changed resources are
updated. With a mutable tag like `latest`, also
`kubectl rollout restart -n rag-tool deploy/rag-tool-ingestion` (etc.) so
the pods pull the new image.

### Network policies and authentication

**Network policies** (`networkPolicy.enabled`, on by default). All three
services accept traffic only from `networkPolicy.clients` — by default pods in
the release namespace; ingestion/retrieval also always accept the mcp gateway.
If the PDT agent (or any other client) runs in another namespace, list it:

```yaml
networkPolicy:
  clients:
    - namespaceSelector:
        matchLabels:
          kubernetes.io/metadata.name: pdt-agent
      podSelector:
        matchLabels:
          app.kubernetes.io/name: pdt-agent-backend
```

Outbound traffic is limited too (`networkPolicy.egress`): DNS everywhere;
ingestion/retrieval reach ports 443 and 5432, but not the cloud metadata range;
mcp reaches only ingestion/retrieval. Anything else needs an entry in
`networkPolicy.egress.extraRules`, e.g. a self-hosted model server on port
8000, a proxy, or SeaweedFS.

Your CNI must enforce NetworkPolicy (Calico/Canal — RKE2's default — Cilium,
k3s' built-in controller); flannel alone does not. Kubelet health probes are
unaffected. When installing mcp as a separate release, point
`networkPolicy.mcpPeers` at its pods.

**API keys** (`auth.enabled`, on by default). All three services require a key
on every route except `/health` and `/ready` (`X-API-Key` header or `Authorization: Bearer`).
Without a valid key `/health` only reports liveness; with one it also lists the
configured backends, and `?probe=true` makes a test call to the reranker.

* `API_KEY`: full access; mcp also sends it upstream.
* `API_READ_KEY`: queries and listing only. Use it for the PDT agent unless it
  has to change documents, because an LLM agent can be prompt-injected.

Both are generated into the `rag-tool-auth` Secret at first install and
preserved across upgrades (set `auth.apiKey`/`auth.readApiKey` to choose them,
or `auth.existingSecret` for your own Secret). Clients read them from there:

```bash
export RAG_API_KEY=$(kubectl get secret -n rag-tool rag-tool-auth -o jsonpath='{.data.API_KEY}' | base64 -d)
export RAG_MCP_TOKEN=$RAG_API_KEY
```

To rotate a key, change it in the Secret, then restart the deployments
(`kubectl rollout restart deployment -n rag-tool`) and update the clients.
Data-changing requests are logged with their key level by the `rag.audit` logger.

**Postgres.** Connections require TLS; add `sslmode=verify-full&sslrootcert=...`
to the DSN to also verify the server, or `postgresCredential.sslmode`. A server
without TLS needs an explicit `?sslmode=disable`. Retrieval doesn't create tables
(`PG_MANAGE_SCHEMA: "false"`), so it can use its own read-only role:

```sql
CREATE ROLE rag_reader LOGIN PASSWORD '...';
GRANT CONNECT ON DATABASE rag TO rag_reader;
GRANT USAGE ON SCHEMA public TO rag_reader;
GRANT SELECT ON rag_embeddings, document_ingestions TO rag_reader;
```

Run the `GRANT` once ingestion has created the tables (or use `ALTER DEFAULT
PRIVILEGES` beforehand), then set that role's DSN in
`retrieval.secret.PG_CONNECTION_STRING`. Ingestion's role
needs to create tables, and the `vector` extension must exist or the role must be
allowed to create it.

Pods run as UID/GID 10001 with a read-only root filesystem, all
capabilities dropped, the `RuntimeDefault` seccomp profile and no service
account token (`podSecurityContext` / `containerSecurityContext` in
`values.yaml`); `/tmp` and the app user's home are writable `emptyDir`s. Image
tags default to the chart `appVersion`; pin a version or digest, never `latest`.

### 6. Try it yourself

```bash
kubectl port-forward -n rag-tool svc/rag-tool-ingestion 9801:8000 &
kubectl port-forward -n rag-tool svc/rag-tool-retrieval 9802:8000 &
kubectl port-forward -n rag-tool svc/rag-tool-mcp 9800:8000 &
```

```bash
# health checks (no key needed)
curl http://localhost:9801/health
curl http://localhost:9802/health
AUTH="X-API-Key: $RAG_API_KEY"

# ingest a manual. NOTE: base64 of a multi-MB PDF is too long for a shell
# arg — write the JSON body to a file and POST it with --data-binary:
python3 -c "import base64,json; \
  print(json.dumps({'filename':'manual.pdf','pdf_base64':base64.b64encode(open('manual.pdf','rb').read()).decode()}))" \
  > /tmp/ingest.json
curl -X POST http://localhost:9801/ingest/base64 -H "$AUTH" \
  -H 'Content-Type: application/json' --data-binary @/tmp/ingest.json -m 3000

curl -H "$AUTH" http://localhost:9801/documents   # -> [{"filename":"manual.pdf","chunks":N}]

# structured (section-aware) ingest by server-visible path. Disabled unless
# ingestion.config.INGEST_ALLOWED_DIR names a directory mounted into the
# ingestion-service container (e.g. a volume at /data/manuals); only files
# inside it are accepted. Otherwise use /structured/ingest/base64, same
# pattern as the base64 example above:
curl -X POST http://localhost:9801/structured/ingest/path -H "$AUTH" \
  -H 'Content-Type: application/json' \
  -d '{"file_path": "/data/manuals/manual.pdf"}' -m 3000

curl -H "$AUTH" http://localhost:9801/structured/documents   # -> [{"filename":"manual.pdf","chunks":N}]

# ask a question — hits retrieval-service, which calls your configured
# reranker + VLM endpoints (IONOS Cloud in this example, or your own
# OpenVINO Model Server / other provider)
curl -X POST http://localhost:9802/answer -H "$AUTH" \
  -H 'Content-Type: application/json' \
  -d '{"query": "Wie wechsle ich die Plasmadüse?"}'

# remove the document (and re-check the list)
curl -X DELETE -H "$AUTH" http://localhost:9801/documents/manual.pdf
curl -H "$AUTH" http://localhost:9801/documents   # -> []
```

### `ingestion-service` API reference

| Method & path | Purpose |
|---|---|
| `GET /health` | Liveness: `200` as long as the service runs; names the state of the database |
| `GET /ready` | Readiness: `503` while the database is unreachable |
| `POST /ingest/path` | Ingest a PDF by server-visible path inside `INGEST_ALLOWED_DIR` (`{"pdf_path": "..."}`; 403 if path ingestion is disabled) |
| `POST /ingest/base64` | Ingest a base64-encoded PDF (`{"filename": "...", "pdf_base64": "..."}`) — no shared filesystem needed |
| `GET /jobs/{job_id}` | State of a base64 upload: `processing`, `completed` or `failed` |
| `POST /ingest/paths` | Ingest multiple PDFs by path (inside `INGEST_ALLOWED_DIR`) in one call (`{"pdf_paths": [...]}`) |
| `POST /ingest/folder` | Ingest every PDF in a folder inside `INGEST_ALLOWED_DIR`, recursively (`{"folder_path": "...", "pattern": "*.pdf"}`) |
| `GET /documents` | **List all ingested documents** — `[{"filename": "manual.pdf", "chunks": N}, ...]` |
| `DELETE /documents/{filename}` | **Delete a document** (all its chunks/records) by filename — `{"filename": "...", "deleted_records": N}` |

Plus the structured (section-aware) pipeline's equivalents, mounted under
`/structured/*` with its own separate index (`STRUCTURED_INDEX_NAME`):

| Method & path | Purpose |
|---|---|
| `POST /structured/ingest/path` | Ingest a PDF/DOCX/Markdown by path via the structured pipeline |
| `POST /structured/ingest/base64` | Ingest a base64 PDF/DOCX/Markdown via the structured pipeline |
| `GET /structured/jobs/{job_id}` | State of a base64 upload: `processing`, `completed` or `failed` |
| `GET /structured/documents` | List documents ingested via the structured pipeline |
| `DELETE /structured/documents/{filename}` | Delete a structured-pipeline document |

Full OpenAPI docs (all request/response schemas) are served live at
`http://localhost:9801/docs` once port-forwarded, with
`ingestion.config.ENABLE_API_DOCS: "true"` (off by default).

Or test the full MCP tool surface (what an MCP client / agent actually
calls), from the repo root:

```bash
pip install fastmcp
python rag-tool-microservice/examples/client.py --url http://localhost:9800/mcp \
  --token "$RAG_MCP_TOKEN" \
  --pdf manual.pdf --base64 --query "Wie wechsle ich die Plasmadüse?"
```



> **Ingestion is slow with captioning on** — a 65-page/~130-image manual
> takes ~35 min against a hosted API like IONOS Cloud (each image = 3 calls:
> embed + caption + caption-embed; a local OpenVINO Model Server on a GPU
> node will typically be much faster). Text chunks land in pgvector within
> ~1 min; images stream in afterwards. For fast iteration set
> `ingestion.config.ENABLE_VLM_CAPTIONING: "false"` (text-only, finishes in
> ~1 min). Watch progress with:
> ```bash
> kubectl logs -n rag-tool deploy/rag-tool-ingestion -f | grep -v health
> kubectl exec -n rag-tool deploy/rag-tool-ingestion -- \
>   python3 -c "import os, pg8000.dbapi as p; from common_lib.store.pgvector_store import _parse_dsn; c=p.connect(**_parse_dsn(os.environ['PG_CONNECTION_STRING'])); cur=c.cursor(); cur.execute('SELECT count(*) FROM rag_embeddings'); print(cur.fetchone()[0])"
> ```

## Smoke test: base vs structured pipeline (10-page slice)

Verified end-to-end against a Helm deployment of this chart (external
Postgres `rag` database, IONOS Cloud embedding/reranker/VLM) using the first
10 pages of a born-digital, diagram-heavy ~3 MB industrial equipment manual
(not included in this repo), ingested via both `/ingest/path` (base) and
`/structured/ingest/path` (docling) into the same `rag` database. The base
numbers below were measured while the default pipeline still used PyMuPDF
for text/image extraction (since replaced by pdfminer.six + pypdfium2, see
[`architecture.md`](architecture.md#licensing)); the extraction rules are
the same, but exact counts may shift slightly on a re-run.

**Flags used** (defaults as of this change — see "Notes" below):
`ENABLE_PAGE_IMAGES=false`, `ENABLE_EMBEDDED_IMAGES=true`,
`ENABLE_VLM_CAPTIONING=true`, `STRUCTURED_ENABLE_OCR=false`,
`STRUCTURED_ENABLE_IMAGES=true`.

| Metric | Base (`/ingest/path`) | Structured (`/structured/ingest/path`) |
|---|---|---|
| Text/table chunks | 195 | 24 |
| Image records (captioned) | 15* | 12 |
| Convert/parse time | ~5 s (naive extract) | ~138 s (docling layout+table, CPU) |
| Total wall time (10 pages) | ~7–9 min (dominated by sequential image captioning) | ~3 min 12 s |
| `/answer` (embed+rerank+VLM, IONOS) | HTTP 200, grounded answer citing manufacturer/model/components | — (shared retrieval, same DB) |

\* Measured **before** `ENABLE_PAGE_IMAGES` was flipped to `false` (this
change) — at the time, base still rendered one full-page screenshot per
page in addition to real embedded figures, inflating both the image count
and captioning time. With `ENABLE_PAGE_IMAGES=false` (current default),
base only extracts real embedded figures (same population `structured`
counts), so a re-run should land close to structured's 12, not 15.

**Why the image counts differed (15 vs 12) isn't apples-to-apples** even
after accounting for the above: base's `ENABLE_EMBEDDED_IMAGES` extracts any
raster image ≥64×64px found by pypdfium2 (`pdf_parser.py`), deduped by
content hash; structured's docling pipeline only keeps regions its **layout
detection model** classifies as `picture`/`figure` (`structured_parser.py`)
— a stricter, layout-aware definition of "figure." The two pipelines don't
extract images the same way, so counts will rarely match exactly even on
the same document.

**Tables:** structured/docling uses the TableFormer learned
table-structure-recognition model (`Registered table structure engines:
docling_tableformer(_v2)` in the logs) and exports clean markdown
preserving merged cells/multi-line headers. Base uses `pdfplumber`'s
ruling-line/grid-based table detector per page independently — this is the
single biggest accuracy differentiator between the two pipelines for
spec-heavy manuals (dimensions, tolerances, part tables); prefer the
structured pipeline when tables matter.

**Why `STRUCTURED_ENABLE_OCR` defaults to `false`:** with OCR on, docling
instantiates RapidOCR, which tries to write its detection model
(`PP-OCRv6_det_small.pth`) into the container's read-only, non-root
`site-packages` dir on first use and fails with
`PermissionError: [Errno 13] Permission denied`. It's also unnecessary for
born-digital PDFs with a real text layer (this manual parsed cleanly
without it — 194 text/table blocks via base, 68 elements via docling).
Only enable it (after fixing the writable-path issue — see the inline
comment in `common_lib/settings.py`) for scanned/rasterized documents where
text is baked into images.

## Splitting into separate releases

`ingestion.enabled` / `retrieval.enabled` / `mcp.enabled` let each component
be installed in its own release (and namespace) instead of all three
together — e.g. to redeploy `ingestion-service` only when a batch ingest run
needs a new image, independent of `retrieval`/`mcp`'s always-on lifecycle.
Each release still needs the Postgres settings for the services it
contains; `mcp` then needs the other releases' Service URLs, since by
default it targets `<release-fullname>-ingestion` /
`<release-fullname>-retrieval` in its own release:

```bash
cd helm/charts/rag-tool

# ingestion-service only, in its own namespace
helm upgrade --install rag-ingest . \
  -f values-cloud.yaml -f values-cloud.secrets.yaml \
  --set retrieval.enabled=false --set mcp.enabled=false \
  --namespace rag-ingest --create-namespace

# retrieval-service + mcp, pointing mcp at the ingestion release above
helm upgrade --install rag-tool . \
  -f values-cloud.yaml -f values-cloud.secrets.yaml \
  --set ingestion.enabled=false \
  --set mcp.ingestionServiceUrlOverride=http://rag-ingest-rag-tool-ingestion.rag-ingest.svc.cluster.local:8000 \
  --namespace rag-tool --create-namespace
```

Both releases must point at the same `rag` database and use the same
`INDEX_NAME`/`STRUCTURED_INDEX_NAME`, otherwise retrieval won't see what
ingestion wrote. They must also share the API keys: pass the same
`--set auth.apiKey=... --set auth.readApiKey=...` to every release, or point
them all at one pre-created Secret via `auth.existingSecret`. The chart refuses
to install a partial release otherwise, since each would generate its own key
and mcp would get `401` from ingestion. With network
policies on, set `networkPolicy.mcpPeers` in the ingestion release to the
mcp pods of the other release.

## Notes

* **Postgres:** the chart requires an **external** Postgres with the
  `vector` extension — there is no bundled Postgres in this chart. Use a
  dedicated `rag` database on an existing cluster (see "Create the `rag`
  database" above) via an explicit `PG_CONNECTION_STRING` or the
  `postgresCredential` lookup. For local dev without a cluster, spin up
  `docker run -e POSTGRES_PASSWORD=postgres pgvector/pgvector:0.8.1-pg16` and point
  `PG_CONNECTION_STRING` at it with `?sslmode=disable` (or use `rag-tool-microservice/docker-compose.yaml`).
* **No external exposure:** the chart deliberately has no Ingress. If mcp
  ever has to be reached from outside the cluster, put it behind your own
  TLS-terminating gateway and add that gateway to
  `networkPolicy.clients`.
* **Never commit secrets** — `*.secrets.yaml` is gitignored. Re-running
  `helm upgrade` without the secrets file still preserves existing secret
  values already in the cluster (via `lookup` in the `*-secret.yaml`
  templates).
* Full component reference (all `values.yaml` keys, per-component toggles)
  is documented inline in `helm/charts/rag-tool/values.yaml`.
