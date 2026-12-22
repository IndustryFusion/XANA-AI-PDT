# XANA AI PDT — Architecture

## Purpose

XANA AI PDT (Process Digital Twin AI) is a stateful industrial diagnostic system. It observes machine and process state via NGSI-LD, reasons over anomalies using a structured LLM agent loop, and surfaces structured corrective actions through a dashboard UI.

It is not a chatbot. Every output is a typed, structured artifact: a hypothesis with a confidence score, a root cause, a recommended action, a logged incident.

---

## System Overview

> **Document retrieval:** the diagram shows the target system, with one RETRIEVE step called by a tool-calling agent. What is built searches the documents ("Documents (RAG)" in the UI) in two directed steps instead, `retrieve_manuals` before HYPOTHESIZE and `retrieve_evidence` after it (see [Agent Runtime](#agent-runtime-agentxana_agent)); the backend reaches the RAG tool through its MCP gateway, one document collection per realm ([Documents (RAG)](#documents-rag-rag-tool)).

```
┌─────────────────────────────────────────────────────────────────────────┐
│  Frontend (React + Vite)                                                │
│  Dashboard │ Active incidents │ Incident history │ Data explorer        │
│  Alerts │ Dataspace │ Flink │ System  UI data interface → data source   │
└───────────────────────────┬─────────────────────────────────────────────┘
                            │ REST + WebSocket
┌───────────────────────────▼─────────────────────────────────────────────┐
│  Backend (Python / FastAPI)                                             │
│                                                                         │
│  ┌─────────────┐  ┌──────────────┐  ┌──────────────────────────────┐   │
│  │  REST API   │  │  WebSocket   │  │  Event Webhooks              │   │
│  │ /api/agent  │  │ /ws/run/{id} │  │ /events/ngsi                 │   │
│  │ /api/gateway│  │              │  │ /events/alert                │   │
│  │ /api/ifric  │  │              │  └──────────────┬──────────────┘   │
│  └──────┬──────┘  └──────┬───────┘                │                  │
│         └────────────────┼────────────────────────┘                   │
│                          │                                             │
│  ┌───────────────────────▼──────────────────────────────────────────┐  │
│  │  Agent Runtime (LangGraph)                                       │  │
│  │                                                                  │  │
│  │  OBSERVE → HYPOTHESIZE → RETRIEVE → VALIDATE → DECIDE ──→ ACT   │  │
│  │                               │                   │            │  │
│  │                          rag_retrieve()            ├──→ awaiting_input        │  │
│  │                          (HTTP)                   └──→ awaiting_confirmation  │  │
│  └─────┬──────────┬─────────────┼──────────────────────────┬─────┘  │
│        │          │             │                          │         │
│  ┌─────▼────┐  ┌──▼───────┐  ┌─▼──────────┐  ┌───────────▼──────┐  │
│  │NGSI Tool │  │Timescale │  │  RAG Tool  │  │ Gateway Tool     │  │
│  │          │  │Tool      │  │(retrieval  │  │ IFRIC Tool       │  │
│  └─────┬────┘  └──┬───────┘  │ service    │  └─────────┬────────┘  │
│        │          │          │ HTTP POST) │            │           │
│  ┌─────▼────┐  ┌──▼───────┐  └─────┬──────┘  ┌────────▼────────┐  │
│  │ Memory   │  │ Alerta   │        │         │  Inbox Poller   │  │
│  │  Tool    │  │  Tool    │        │         │  (30s loop)     │  │
│  └──────────┘  └──────────┘        │         └─────────────────┘  │
└────────┬──────────┬────────────────┼──────────────┬───────────────┘
         │          │                │              │
┌────────▼────┐  ┌──▼───────────┐  ┌▼──────────────────────────────┐
│   Scorpio   │  │ TimescaleDB  │  │  RAG Tool Microservice        │
│  (NGSI-LD)  │  │  (signals)   │  │                               │
└─────────────┘  └──────────────┘  │  ingestion-service            │
         │                         │  parse/chunk/embed PDFs        │
┌────────▼──────────────────┐      │  → pgvector                   │
│  PostgreSQL               │      │                               │
│  incidents │ agent_traces │      │  retrieval-service            │
│  runs                     │      │  embed query → pgvector       │
└───────────────────────────┘      │  search → rerank → chunks     │
                                   │                               │
┌──────────────────────────┐       │  pgvector  (rag DB)           │
│  IFF Dataspace           │       │  Ollama    (embed + VLM)      │
│  Gateway + IFRIC         │       └───────────────────────────────┘
└──────────────────────────┘
```

---

## Components

### Frontend (`frontend/`)

Built with React 18 + Vite in JavaScript. Structured views, no chat interface. Every area and selected item has its own URL.

| Area | Responsibility |
|---|---|
| Sign-in and shell | Sign-in when authentication is enabled, per browser, on the identity provider's page (a *Sign in* button, returning to the requested screen; a message per failed sign-in); sign-out ends only this browser's session, at the identity provider too, and any request refused for want of a session shows the sign-in screen; header with main navigation (Users only for a tenant superuser), user and factory details, dataspace indicator with reconnect hint; cross-navigation from any entity reference (open in data explorer, start incident, show active incidents, show history) |
| Dashboard | Tiles for active incidents, open alerts, data overview, dataspace and system health, each loading and failing independently |
| Active incidents | Open runs; new-incident form (`machine_id` + issue); run view with live steps, hypotheses, decision, one panel per waiting state, and the machine-builder conversation |
| Incident history | Past incidents with full agent trace; reopen |
| Data explorer | NGSI-LD entities, relationships and what refers to an entity, attribute history, time-shift, edits, import, live updates; IRIs shown and typed as short names (`prefix:local`, full IRI only on hover, in the context menu and in the raw JSON), sub-attributes at any depth, icon row actions and one context menu, unnest and pinning, and the view kept when leaving the area; greyed out with the reason without a read role, and its change controls without the write role |
| Alerts | Alert list, filters, actions, detail |
| Dataspace | Gateway connection, peers and capabilities, capability requests, sharing tier |
| Flink | Stream processing in three panes with their own addresses (`/flink#health`, `#deployment`, `#logs`), as the System screen's: **Health**, Flink's cluster headed by the one verdict on stream processing (Core Services and the SHACL validation; unhealthy with the reason and the address tried while Flink can't be read), which no other section repeats and Kafka's health with the lag per topic and consumer on request; **Deployment**, the jobs with backpressure per job and vertex, and the KMS packages section when KMS deployment is on: upload (checked and built once), deploy to and undeploy from the validation, removal, and the **Deployer runs** (each Job the KMS deployer ran and each removal), read-only for a role that may not act; **Logs**, each job's exceptions and restarts from Flink's REST interface, and the **History of KMS actions** (who deployed, undeployed or imported which package, when, and with what result, refusals included; a success reads Succeeded, as in the deployer runs) |
| Users | For a tenant superuser (realm role `Tenant-Admin`) only: the realm's users with search and paging, their role sets (Factory-Admin, Factory-Reader, KMS deployer, partial ones naming what is missing), *New user…* with a temporary password shown once, which the user replaces at the first sign-in, role changes, disable and enable, password reset and delete with the typed username; tenant superusers listed without controls; the record of the latest 50 actions |
| System | Dependency health, including machine events and the manuals, apart from the requesting operator's access (read, change, live updates); a dependency that isn't set up is *not configured* and not part of the overall health; service settings; the latest bulk deletions; Documents (RAG), the documents of the operator's realm: list with each ingestion's steps, upload, description, delete (Factory-Admin or a tenant superuser) and a test search (Factory-Reader too); each pane at its own address (`#health`, `#access`, `#configuration`, `#logs`, `#documents`) |

**Data layer.** Screens obtain data only through the UI data interface (`src/data`), one module per area: session, runs, incidents, entities, alerts, dataspace, system health, stream processing (`streaming`), KMS packages (`kms`), user management (`users`), and Documents (RAG) (`knowledgeBase`). A data source implements the interface and is selected with `VITE_DATA_SOURCE`:
- `mock` (default): runs in the browser with deterministic seeded data, a simulated run engine, and development controls for per-area latency and failure. No backend is needed.
- `backend`: the operations the backend provides (session, runs and their stream, incident history, the Data Explorer's entities, alerts, system health) over REST and WebSocket, with key mapping (snake_case ↔ camelCase), error mapping and stream reconnection. Every other operation is delegated to the mock source (`{ ...mock[area], ...backend[area] }`), so the whole UI stays usable while later phases bring their backends. Attaching it changed no screen.

The interface is documented in `frontend/docs/data-interface.md`. Lint rules forbid screens from importing a data source or doing network I/O directly.

**Run states the UI represents:**

| State | Meaning |
|---|---|
| `running` | Agent pipeline executing; steps stream in |
| `awaiting_input` | Confidence below threshold; operator clarifies or sends a support request to the machine builder |
| `awaiting_confirmation` | Proposed resolution; operator confirms, or rejects with a reason (new round) |
| `awaiting_machine_builder` | Support request sent via the dataspace; conversation open |
| `awaiting_operator_approval` | Machine builder requested data beyond the sharing tier |
| `awaiting_recommendation_review` | Machine builder sent a recommendation to accept or reject |
| `mb_closed` | Machine builder closed the conversation |
| `completed` · `failed` | Terminal outcomes |
| `stopped` | Closed by the operator; reopenable when a conversation exists |
| archived | Removed from the active list; available in incident history |

The run stream delivers the run's current state first, then step events (one per agent step, including retrieval, policy-check, resolution and conversation steps) and status events. Reconnection and polling are handled inside the data source.

**Key files:**
- `src/data/index.js`: data facade; selects the data source
- `src/data/interface.js`: operations per area and result shapes
- `src/data/sources/mock/`: mock data source and development controls
- `src/data/sources/backend/`: backend data source (HTTP, run stream, key and error mapping, delegation to the mock)
- `src/app/`: router, session gate, header, entity references
- `src/ui/`: design tokens (CSS custom properties, dark and light themes, a compact 14 px scale in `rem`, no CSS framework), shared components, the in-house SVG icon set with `IconButton` and `Popover`, and the context menu
- `src/features/`: one folder per area

**Tests:** Vitest with Testing Library (components, data interface), Playwright with axe (end to end, accessibility), ESLint. The `Frontend` workflow runs them on every pull request that touches `frontend/`. The `Backend` workflow's `integration` job runs `frontend/e2e/backend/` against the local environment with the scripted model.

---

### Backend (`backend/`)

Python 3.12 + FastAPI, async throughout; database access with psycopg 3 (async).

The backend is delivered in phases (issue #12). This section describes the target; what exists today is the service runtime (configuration, language model factory, `GET /api/diagnostics`), the memory database migrations, the local environment, the diagnostic agent workflow package, and the phase 1 run API with its stream and incident history.

**Layout.** Two Python packages:

```
backend/
  app/                 service: config.py (settings, get_llm), health.py, api/, runs/, memory/
  migrations/          numbered .sql files, applied at startup
  agent/xana_agent/    diagnostic agent workflow and its tools: a package of its own,
                       installable and testable without the service
  sample_data/         sample machine data and its loader (local environment)
  compose.yaml         local environment
```

The agent package never imports the service. The service uses it like any other program would.

**Local environment.** `docker compose -f backend/compose.yaml up --build` starts PostgreSQL with TimescaleDB (databases `memory`, `tsdb` and the broker's), Scorpio, Ollama (pulling `LLM_MODEL` once), the backend on port 8000 and a one-off loader for the sample machine data. The sample data is exported from the UI mock's seed (`frontend/scripts/export-sample-data.mjs`), so machine identifiers agree between the UI and the backend. `LLM_PROVIDER=scripted` runs everything without downloading a model; its runs ask one question, then propose a diagnosis once the operator has clarified. The frontend development server forwards `/api` and `/ws` to `XANA_BACKEND_URL` (default `http://localhost:8000`). See `backend/README.md`.

#### API Layer (`app/api/`)

Fields are snake_case. A refused request answers `{"error": {"kind", "message"}}` with kind `not_found` (404), `conflict` (409), `invalid` (422) or `unavailable` (503); the UI maps the kind directly. With sign-in on, every route below except `/api/auth/config`, `/api/auth/status`, `/api/auth/login` and `/api/auth/callback`, and `/ws/run/{run_id}`, needs a valid session (`unauthorized`, 401) and the role of its class (`unauthorized`, 403: reads `Factory-Admin` or `Factory-Reader`, changes and a run's decisions `Factory-Admin`, see Sign-in), and every change needs `X-XANA-Request: 1` (`forbidden`, 403); `/events/*`, `/internal/kms/*` and `/healthz` keep their own checks (see Sign-in). There is no password sign-in: a script signs in as a browser does, through Keycloak's page (`backend/README.md`, Sign-in), and sends the cookie it gets with every request.

| Endpoint | Method | Description |
|---|---|---|
| `/api/auth/*` | — | Sign-in: `config` and `status` (the caller's own user, roles and rights, whether they may manage users; not valid without a session), `login` (starts the authorization code flow with PKCE: 302 to Keycloak's page, `return_to` a path of this site), `callback` (Keycloak's return: checks it, sets the session cookie and redirects to `return_to`, or to `/?signin_error=<kind>`), `logout` (ends the caller's session only; answers Keycloak's end-session address) |
| `/api/users/*` | — | User management, for a tenant superuser (realm role `TENANT_ADMIN_ROLE`) only, checked before Keycloak is asked anything: list and search with paging (`GET /api/users`, `configured: false` with the reason when off), create with a temporary password (`POST`), role sets (`PUT {id}/roles`), `disable`, `enable`, `reset-password` (`POST {id}/…`), delete with the typed username (`DELETE {id}`), the latest 50 actions (`GET actions`). Only the role sets Factory-Admin, Factory-Reader and KMS deployer are assigned; tenant superusers and the caller are read-only; service accounts are not listed. Through Keycloak's admin API as the service account of `KEYCLOAK_USER_ADMIN_CLIENT_ID` |
| `/api/agent/run` | POST | Start a run for `{machine_id, issue}`; returns `run_id` immediately (202). A short machine name is resolved through the broker |
| `/api/agent/runs` | GET | List all runs that are not archived, newest first |
| `/api/agent/status/{run_id}` | GET | Run with state data, steps, `escalation`, `outbox` and `reopenable` |
| `/api/agent/clarify/{run_id}` | POST | Operator clarification for a run in `awaiting_input`; starts a new round |
| `/api/agent/confirm-resolution/{run_id}` | POST | Confirm the proposed resolution (runs `act`) or reject it with a reason (new round) |
| `/api/agent/stop/{run_id}` | POST | Stop an open run, cancelling a round in progress |
| `/api/agent/archive/{run_id}` | POST | Move a finished run to the incident history |
| `/api/agent/escalate-preflight/{run_id}` | GET | Whether a support request to the machine builder is possible, why not, the recipient and what would be sent; the item of related entities names the IDs of the entities linked to the machine, read now (an empty list when none is, no list when they can't be read). Sends nothing |
| `/api/agent/escalate/{run_id}` | POST | Send the support request: the data with `POST /outbox/files`, then the incident as a `request` in the same, normal conversation. The `escalate` step holds the gateway's `conversation_id`, `message_id` and `files_message_id`. A failure leaves the status as it was |
| `/api/agent/outbox-status/{run_id}` | GET | Delivery of what the run sent |
| `/api/agent/reopen/{run_id}` | POST | Go on with a run's conversation; `conflict` without one, or after `escalated` or `superseded` |
| `/api/incidents` | GET | History, filtered by `machine_id`, outcomes (`status=a,b`) and an inclusive closing date range (`from`, `to`) |
| `/api/incidents/{id}` | GET | Incident detail + full agent trace |
| `/api/incidents/{id}/reopen` | POST | Start a new run with the incident's machine and issue |
| `/api/diagnostics` | GET | Live check of every connection, each with where it looked and a hint: memory, time-series store, Scorpio, LLM, Alerta, MQTT, PostgREST, Fuseki, gateway, dataspace connector, IFRIC registry, machine events. A 401 or 403 is a failure |
| `/ws/run/{run_id}` | WebSocket | Live stream: the run's snapshot first, then step and status events. A page of another origin is refused (4403); with sign-in on, refused without a session (4401) or a read role (4403) |
| `/api/agent/conversation-act/{run_id}` | POST | The operator sends `inform`, `request`, `escalate` (request direct contact), `deescalate`, `close` with one of the protocol's outcomes (`resolved`, `withdrawn`, `rejected`, `failed`, `timed_out`, `escalated`; an earlier client's `not_resolved` is sent as `failed`), or `cancel`, which withdraws one of the operator's open requests (`in_reply_to`, implied when there is only one) while the conversation goes on. While the machine builder has escalated, `close` and `deescalate` are refused as `conflict` before anything is sent. An `inform` or `request` may carry `entities` (at most 50: the machine and entities linked to it, else `invalid`, as are entities with another act); their data goes first as one file message `entities.json`, under `twin:direct` for the machine alone and `twin:adjacents` otherwise, then the text, only within the tier, never past a denial, and as the operator confirmed it (`confirmation: {digest, carry_over}`); without a confirmation the answer is 428 with what would go (`details.preview`), and a confirmation for other data is refused as `conflict` with the current preview; either way nothing is sent and no policy is set |
| `/api/agent/ask/{run_id}` | POST | A question to the incident agent; nothing is sent to the machine builder. Answers `reply` and `show_messages` (`inbox` or `outbox` when the agent opened the received or sent messages, the later of the two when both, else null) |
| `/api/agent/approve-data-request/{run_id}` | POST | Approve or decline a data request |
| `/api/agent/recommendation-reply/{run_id}` | POST | `resolved`, `still_failing` or `escalate` |
| `/api/agent/refresh-conversation/{run_id}` | POST | Read the conversation's state at the gateway |
| `/api/agent/record-close/{run_id}` | POST | Record a close communicated elsewhere, with the operator's outcomes or `superseded`; `not_resolved` is recorded as `failed` |
| `/api/agent/message-files/{run_id}/{message_id}` | GET | The files of a received message, or a ZIP copy of exactly the files sent with a grant or a message (its `policy_check` step holds the address; a copy above 50 MB is not kept and the step says so), also after archiving, by the message alone |
| `/api/agent/related-entities/{run_id}` | GET | `entities`: the IDs of the entities linked to the run's machine, read now, at most 20, whose data a grant of related entities sends and the composer offers, or null when they can't be read. Read role. Sends nothing |
| `/api/ngsi/*` | — | Data Explorer: query (with `offset` and a total in `X-Total-Count`, `attrs`, `has_attr`, in ID order), the entities that refer to one (`/api/ngsi/referenced-by`), the count per type before a deletion by type (`/api/ngsi/count-by-types`) and the record of such deletions (`/api/ngsi/deletions`), edit, import (an existing entity is replaced), history (also of a sub-attribute, by `path`) and time-shift, edits of sub-attributes at any depth (`path`), the configured JSON-LD context's prefixes (`/api/ngsi/prefixes`, read from `NGSI_CONTEXT_URL` only and cached for ten minutes), on `NGSI_URL` and `PGREST_URL` only, and live updates (`/api/ngsi/ws`) through one broker subscription with an MQTT endpoint, which the backend keeps with the service identity (with sign-in off, without a token; without a service client under sign-in, `not_configured`) and an operator's sign-in or sign-out neither creates nor deletes; the stream goes only to a session whose operator has `Factory-Admin` or `Factory-Reader` (else refused naming the roles, 4403), and closes when that session ends (4401). For operators; the workflow has no path to it. A change needs `Factory-Admin`, refused with 403 before the broker |
| `/api/streaming/*` | GET | The Flink area, read-only: `flink` (cluster, jobs, health), `flink/jobs/{id}/backpressure`, `flink/jobs/{id}/exceptions` (the job's exception history and restarts), `kafka/lag`. Reads Flink's REST API, the Kubernetes API in `PLATFORM_NAMESPACE` with the backend's service account (get and list only) and Kafka's admin API; each answer cached for the health report's time, `?fresh=true` bypasses it |
| `/api/kms/*` | — | KMS packages, when `KMS_DEPLOY_ENABLED`: the state, the packages and the latest 50 actions (`GET`), upload and removal (`packages`), starting an action and its progress (`actions`), and the history of every deploy, undeploy and import asked for, refused and failed ones included (`GET history`; bounded by `KMS_HISTORY_MAX_ENTRIES` and `KMS_HISTORY_MAX_AGE_DAYS`, pruned whenever an entry is added). An action is a Job from the platform deployer's template. Deploy and undeploy need `kms-admin`; upload, removal, verify and import need `Factory-Admin` or `kms-admin` |
| `/internal/kms/packages/{digest}` | GET, PUT | For the platform's deployer only, inside the cluster (not behind the frontend's proxy or the Ingress): the package, and its prepared build (`/prepared`), for a token that a TokenReview accepts as the deployer's service account with the audience `kms-deployer-package` |
| `/api/alerta/*` | — | Alerts screen: list, count, detail, actions, environments, services, on `ALERTA_URL` only. Actions are for operators; the workflow only reads |
| `/api/gateway/*` | — | The dataspace connection: `config` (addresses masked, realm, client in use), `status`, `connect`, `disconnect`, `token-claims`, `peers` (with each peer's access level), `peers/{id}/capabilities`, `access-levels` (per peer, `elevated` with a capability approved, else `restricted` with one denied, else `standard`, and counts), `policies`, `capabilities/requests`, `capabilities/policy`. Answers never hold a token or secret |
| `/api/ifric/*` | — | The IFRIC registry, with the dataspace token: `config`, `status`, `factory`, `resolve` (company details, then the company directory, kept 300 s, then a factory's owner), `resolve-builders`, `resolve-machines` (asset names, where the registry's asset record has one). A lookup of names ends within 3 s; a registry that doesn't answer a request in 2.5 s, can't be reached or fails 3 times in a row isn't asked for names for 30 s, while the kept directory still names companies. For the backend only, and not an agent tool |
| `/api/config` | GET | Service addresses, read-only, with passwords masked. Addresses are set at deployment |
| `/events/ngsi` | POST | Webhook for Scorpio's notifications; needs the webhook secret |
| `/events/alert` | POST | Webhook for alerts, from Alerta through its plugin or `{machine_id, issue}`; needs the webhook secret |

**Runs** (`app/runs/`). `RunManager` holds one `RunRecord` per non-archived run: its stored state, a lock that every change takes, the task of the round in progress and the subscribers of its stream. Each round runs as an `asyncio` task; at most `MAX_CONCURRENT_ROUNDS` run at once and further rounds wait in `running`. An operation is accepted only in the statuses that allow it (clarify in `awaiting_input`; confirm or reject in `awaiting_confirmation`; stop in `running`, `awaiting_input`, `awaiting_confirmation`; archive in `completed`, `failed`, `stopped`), otherwise it is refused as `conflict`. Stopping cancels the round; a step that completes afterwards is discarded. Operator answers are recorded as `clarification` and `resolution` steps; attached files keep only name, type and size.

**Stream.** Each subscriber has a queue of 256 events; publishing never waits. A full queue closes that subscriber (code 1013) and its reconnect starts with a fresh snapshot. The snapshot is taken together with registering the subscriber, under the run's lock, so no event falls between them. A `keepalive` message is sent after 20 s without events. An unknown or archived run gets an `error` event and close code 4404.

The in-memory manager is sufficient for a single-process deployment; for horizontal scaling it would need a shared store.

#### Agent Runtime (`agent/xana_agent/`)

Two LangGraph `StateGraph`s over one `AgentState`, compiled when a `Workflow` is created. They run the sequence of `manifest.md` → Agent Runtime; with a manual source (the backend gives one when `RAG_GATEWAY_URL` is set) two retrieval steps join it.

```
analyse:  observe → [retrieve_manuals] → hypothesize → [retrieve_evidence] → validate → decide → END
                                                  ├── confidence < threshold  → outcome awaiting_input
                                                  └── confidence ≥ threshold  → outcome awaiting_confirmation
act:      act → END            (called only after the operator confirmed the proposed resolution)
```

`retrieve_manuals` lists the realm's documents, lets the model choose those that fit the machine and the issue (when there are several), plans two or three queries from the issue (an error code gets a query of its own) and searches them; the passages ground the hypotheses. `retrieve_evidence` plans queries from the hypotheses (limits, thresholds, procedures); its passages go to validation and decision. Passages are deduplicated, ordered by score, cut and capped per prompt, and reach the prompts as data, like the operator's text. `decide` cites passage IDs, and its output names the documents and places it relied on (`references`). Unreachable or empty manuals never fail a round: the step says why. Without a manual source the round and its prompts are as before.

There is no edge from `decide` into `act`. The confirmation is an operator action between the two calls, so an unconfirmed diagnosis cannot be logged. The package keeps nothing between calls: the caller (the API layer) owns the run and passes the round's input each time, so a paused run survives a restart.

```python
workflow = Workflow(llm, context, history, memory, threshold=0.9)
async for event in workflow.analyse(RoundInput(machine_id, issue, round, clarifications, rejected)):
    ...  # StepEvent(node, input, output, at) per completed step, then one Outcome
async for event in workflow.act(round_input, decision, trace):
    ...  # StepEvent("act", ...), then Outcome completed (with incident ID) or failed
```

Each step is delivered when it completes, before the next starts. `Outcome.kind` is `awaiting_input` (question, confidence, threshold), `awaiting_confirmation` (root cause, recommended action, confidence), `completed` (incident ID) or `failed` (step and reason).

| Node | Reads | LLM call | Step output |
|---|---|---|---|
| `observe` | Context: the machine and entities one relationship away in either direction (at most 12 together). History of the last 2 h: the values that changed, or all current values when none did. Alerts of the machine and four related entities, weighted by age (1.0 under an hour, 0.7 under a day, 0.3 under a week, 0.1 older) | No | `summary`, `signals` (`name`, `value`, `unit`, `assessment`), `sources` (status per source), `partial_data`, `entities` |
| `hypothesize` | — | `HypothesisList` | `hypotheses`: two or three, ranked, IDs `h<round>-<n>` |
| `validate` | A 2 h baseline in 5-minute buckets of the attributes that changed; planned checks per hypothesis (at most 2 queries and 1 lookup each), observed entities only; the semantic model's limits of the observed attributes | `ValidationPlan`, then `ValidatedHypothesisList` | `hypotheses` with `verdict` (`confirmed`, `plausible`, `inconclusive`, `refuted`), `confidence` by fixed scoring rules (at most 0.10 against the data, 0.30 without related evidence, 0.50 weak, 0.75 a corroborating trend, 0.90 independent confirmation), the values cited; hypotheses below 0.20 removed and listed |
| `decide` | Memory: up to 3 past incidents of this machine | `Decision` | `root_cause` in the model's words, `recommended_action`, `reasoning`, `confidence`, `threshold`, `question` (below the threshold, a fixed text), `past_incidents` |
| `act` | Memory: stores the incident with the full step trace | No | `action`, `recommended_action`, `incident_logged`, `incident_id` |

Step content uses the field names of the UI's data interface, in snake_case; the frontend adapter maps them to camelCase.

**Confidence gate.** `decide` takes the highest validated confidence among hypotheses that are neither refuted nor rejected by the operator. That number is shown and compared with `DECISION_CONFIDENCE_THRESHOLD` (default 0.9). The model always writes the root cause in its own words, the action and its reasoning, told not to repeat a diagnosis the operator rejected. Below the threshold the run asks, with a fixed text, for more information or a support request; at or above it, it proposes the action. A root cause the operator rejected is never proposed, even if the model names it again: it is compared with the rejected ones as shown to the operator (case and punctuation ignored), and the round asks instead.

**Rounds.** A clarification (`POST /api/agent/clarify/{run_id}`) or a rejected resolution starts a new round from `observe`. The round's input carries all clarifications and all rejected root causes with their reasons; `hypothesize` sees them, and `decide` never proposes a rejected root cause again.

**Model calls.** Every call asks for a structured answer, except the conversation agent's tool calls with a model that has them (see Conversation agent), whose answer is a tool call or text: through the schema as `format` on Ollama, accepting content or a tool call; in the prompt on OpenAI-compatible servers set through `OPENAI_BASE_URL`; and through `with_structured_output` on cloud providers. Calls have a timeout of `LLM_TIMEOUT_S` and up to three retries when the answer does not match the structure. A timeout or a fourth mismatch fails the round with the step and a readable reason. Prompts (`agent/xana_agent/prompts/`) pass every value as JSON in a named section; operator text is marked as data, never as instructions.

**Sign-in.** With `KEYCLOAK_URL` set, operators sign in on Keycloak's own page with the OIDC authorization code flow and PKCE (S256), through the confidential client `KEYCLOAK_OPERATOR_CLIENT_ID` (`xana-operator`), with `scope=openid` and no `offline_access`. `GET /api/auth/login` keeps nothing: the pending sign-in (state, nonce, PKCE verifier, the checked return address, the browser's session) goes into the sign-in cookie, encrypted and authenticated with a key the process makes at start (10 minutes, HttpOnly, SameSite=Lax, Path=/api/auth), and the browser goes to Keycloak at `KEYCLOAK_PUBLIC_URL`; `GET /api/auth/callback` decodes it, checks state (a completed one is refused again), then Keycloak's error and the code, exchanges the code with the verifier and the client's secret at `KEYCLOAK_URL` (at most 8 exchanges at once), verifies the tokens and starts the session; the return address is `PUBLIC_URL/api/auth/callback`. **Tokens are verified:** every token whose claims the backend reads (the operator's ID and access tokens, at the sign-in and after every refresh, and the service client's) is checked with PyJWT against the realm's published keys, RS256 only (checked before any key is looked up), the key by `kid` from a cache of the backend's own (refetched for an unknown `kid` at most once a minute, and hourly), with `exp`, `nbf` and `iat` (30 seconds' leeway), the issuer (`KEYCLOAK_URL` or `KEYCLOAK_PUBLIC_URL` with `/realms/<realm>`), `typ`, `azp`, and for the ID token the audience and the nonce. `KEYCLOAK_URL` and `KEYCLOAK_PUBLIC_URL` must be https, certificates verified, unless `KEYCLOAK_ALLOW_HTTP=true` (local environments only; the chart's `allowHttp`). The backend keeps one session per operator and browser in memory, with its own tokens, refreshed 60 seconds before expiry; a refused refresh (`invalid_grant` and other refusals) or a token failing its checks ends it at once, an unreachable Keycloak is retried every 12 seconds while the access token lasts, so a sign-out in Keycloak reaches XANA within one access-token lifetime. The browser holds only the session cookie, a random 256-bit identifier, named and marked Secure after `PUBLIC_URL`'s scheme (`__Host-xana_session` on https, `xana_session` on http, never after a forwarded header); tokens never leave the backend. At most 5 sessions per operator (their sixth sign-in ends their own least recently used) and 200 in all (then a new sign-in is refused as `busy`, and nobody is pushed out); signing in again in the same browser ends its earlier session, and signing out ends only the caller's, at the backend and at Keycloak. **Every route declares its role:** each route under `/api` and both WebSockets carry exactly one class as a dependency: open (the auth configuration, the session status, the sign-in's start and Keycloak's return), session (the sign-out), read (`Factory-Admin` or `Factory-Reader`: every read, runs and both streams included, and a diagnosis: starting a run, answering it, asking the incident agent), write (`Factory-Admin`: data changes, a run's decisions, alert actions, the dataspace connection and capabilities), admin (`Factory-Admin` on the platform's client: the allowed contexts) or the KMS area's roles. No valid session is 401 `unauthorized` (close code 4401), a missing role 403 `unauthorized` naming the roles, both before the route does anything, and a test fails for a route without exactly one class or a GET of a changing class. Every request other than GET, HEAD and OPTIONS needs the header `X-XANA-Request: 1` (403 `forbidden`), which a page of another origin can't send without a CORS preflight: the backend grants no CORS, and GET and HEAD change nothing (except that reading the KMS area records an ended deployer Job's outcome). Both WebSockets accept only `PUBLIC_URL`'s origin or one in `WS_ALLOWED_ORIGINS` under sign-in, a missing `Origin` refused. The class makes the operator the current one for the request: every call the request makes to the platform carries that operator's token, and every role check uses their roles. A round of a run carries the token of the operator whose request started it while their session lasts, none after. The incident agent's review of what a machine builder sent, which no operator asks for, is work of the service identity, also in a run an operator started; a question an operator asks the incident agent carries that operator's token. A session ends after `SESSION_IDLE_TIMEOUT_S` without activity (8 hours) and `SESSION_MAX_LIFESPAN_S` after sign-in (24 hours), the platform realm's SSO session limits, which Keycloak applies to the refresh tokens and the backend enforces itself as a second line, as it refreshes them in the background; the session status and the refresh are no activity, and the next request of an ended session gets 401 with the reason `session_idle` or `session_expired`. A restart ends every session and every pending sign-in. Signing out answers Keycloak's end-session address (`Cache-Control: no-store`), which the UI navigates to with `location.replace`. **The audit record:** every change under `/api` (refusals included), sign-in, sign-out, session end and run round writes one `audit {json}` line on the logger `xana.audit` at INFO whatever the log level, naming the operator's `sub` and username (`service` for triggered rounds), the method and route template, the run ID and the status or outcome, and never a token, code, cookie, session identifier, query, body or other path parameter. The backend's and the UI proxy's access logs leave out the query of `/api/auth/`, where Keycloak's return carries the code. This settles the `gh-21-keycloak-sign-in` open decisions 1 and 2 and its unverified tokens (change `gh-36-operator-sessions`, decisions 1 to 18); sessions live in one process, so more than one backend replica would need a shared store.

A **tenant superuser**, an operator with the realm role `TENANT_ADMIN_ROLE` (default `Tenant-Admin`; a client role of that name does not count), manages the realm's human users under `/api/users` (the tenant is the realm). The role gives no right on the factory's data; the platform's user `tenant-admin` holds it from the start, and XANA never assigns it. The area's routes have the role class `superuser`. The backend calls Keycloak's admin API as the service account of its own confidential client `KEYCLOAK_USER_ADMIN_CLIENT_ID` (on the platform `xana-user-admin`, with only `realm-management` `manage-users`, so it finds a role among those a user may still be given), whose token stays in memory and is never logged; it acts only for a tenant superuser's request, assigns only the three role sets, records every role it grants or removes, and never changes a tenant superuser, a holder of a `realm-management` role, each also through a group, or the caller (by the token's `sub`). A new or reset user gets a temporary password with `UPDATE_PASSWORD`. The user signs in with it on Keycloak's sign-in page, which runs that action, asking for a new password at this first sign-in, and then returns to XANA; XANA never handles the new password (change `gh-196-tenant-user-management`, on the code flow of `gh-36-operator-sessions`).

**Dataspace connection.** With `GATEWAY_URL`, the backend holds a `client_credentials` token of the dataspace realm, separate from the operator's, in memory. It is checked every 60 seconds and renewed with 120 seconds left, and renewal stops after 3 failures in a row, which the operator sees. The client secret is stored encrypted in `gateway_credentials`, with no plaintext fallback. The `gateway` and `connector` health checks read the gateway and, through it, the participant's adapter. The backend connects at startup whenever a client and secret are configured, with sign-in on or off, so the inbox is polled with nobody signed in, and while the dataspace can't be reached it tries again every 60 seconds, as it also does after renewal has stopped.

**IFRIC registry.** Company names, machine builders and factory details, for the backend only. A machine's builder is asked for with its entity ID; machine names come from the context broker. Not found, a refusal and an outage are told apart: a name is left out or empty, a builder comes with a reason, and in the health report `401` and `403` are failures.

**Read-only.** Sources only read: the context source sends GET requests, the history source runs read-only transactions. The validation plan reads only the entities observed in the round, so text in the issue cannot widen what is read. Memory is written only by `act`.

**Escalation flow.** A support request to the machine builder: when the operator clicks "Contact machine builder" (in the panels "Insufficient confidence" and, after "No — still not fixed", "Did this solve the problem?") and confirms "Send request" in the dialog "Send a support request to the machine builder":

```
POST /api/agent/escalate/{run_id}
  │
  ├─ IFRIC lookup: GET /company/assets/{machine_id}/manufacturer → company_ifric_id, company_name
  ├─ Gateway peer match: GET /participants/compatible
  ├─ Policy: DATA_SHARING_POLICY and GET /capabilities/access?consumer= (auto or approved)
  │    → policy_check step
  ├─ File transfer: POST /outbox/files (starts the conversation)
  ├─ Structured message: POST /outbox/messages (incident; performative request; same conversation)
  └─ Run transitions to awaiting_machine_builder, with an ESC-… reference; the escalate step ("Support request")
     holds conversation_id, message_id and files_message_id
```

Possible from `awaiting_input` and `awaiting_confirmation`. While it sends, a mark on the run refuses other operator actions, without holding the run's lock, so the stream goes on. A failure is an `escalate_failed` step and the status stays; trying again doesn't send the files again. A background task polls `GET /outbox/messages/{id}/status` until final: `notified` shows as `delivered`, `error` and `rejected` as `failed`.

**Inbox polling.** A background task reads `GET /inbox/messages?status=received` every `INBOX_POLL_INTERVAL_S` (default 15). A message's conversation is read from `GET /conversations/{id}`, its files are stored, and the run with its step and the message's ID are stored in one transaction before it is acknowledged, so nothing is lost or handled twice. A message for no run or incident stays unacknowledged.

**Policy-gated data sharing.** When a machine builder asks for data, with a `request` naming a capability, the run moves to `awaiting_operator_approval`, within the tier or not, showing which it is. Nothing is sent to a peer except by an operator's request:

```
request(capability)
  │
  ├─ awaiting_operator_approval, with an agent review
  │    ├─ approve → POST /capabilities/policy, grant with an authorization, that capability's data
  │    │            → policy_check step → awaiting_machine_builder
  │    └─ decline → deny → awaiting_machine_builder

inform/request with entities (the operator's own)
  ├─ tier excludes the capability, or access denied → refused, nothing sent
  ├─ no confirmation, or one for other data → refused with what would go (preview), nothing sent
  └─ confirmed → approve if needed → files → text → reset unless kept (always on failure)
                 → policy_check step
```

An `inform` with `recommendation` in its payload moves the run to `awaiting_recommendation_review`. That field is the only source, so a model can't make one up.

**Conversation agent** (`agent/xana_agent/conversation/`). Apart from the read-only workflow, with a graph of its own. It reads what the operator can read, of any machine or entity and not only the run's: `read_entity` gives an entity by local name, each attribute with its value and, where known, unit and time, and a link as the ID it refers to (attributes whose IRIs end in the same name keep their full names; an unknown ID is an error as data that points to `find_entities`); `read_related` gives what is linked to an entity in both directions and how, the linked entities' values only for the run's machine; `find_entities` searches all entities by type (in any case, as words or in the plural) or by a text in the ID, a type or a value; `active_alerts` reads the open and acknowledged alerts of one entity or of all machines; `incident_history` lists the archived incidents of any outcome, of one machine or all, newest first, and `read_incident` gives one by its number without its trace; `read_inbox` and `read_outbox` give the conversation's received and sent messages; and it reads the history and the ontology's read functions. A list holds at most 20 items, and a result over 6000 characters reaches the model as its first items and the number left out. A source that fails or can't do something, an unknown tool in a dialogue and a query that calls out (`SERVICE`) are answers as data, and the turn goes on. A turn ends after 8 calls with a result or 14 model steps, the last offering only the answer; a call that repeats an earlier one of the turn with the same arguments, the run's machine named or left out alike, doesn't run again, and that tool isn't offered for the next step. A question an operator asks reads the context broker and the ontology with that operator's token, whatever started the run; a turn without a requesting operator, the review of what the machine builder sent, reads them as the service identity; history, alerts and past incidents are read with the backend's own credentials. With a model that has tool calls of its own (Ollama, Anthropic, and OpenAI without another server address; an Ollama model without a temperature runs at 0), it offers its tools as such and sees its calls and their results as a dialogue, each result followed by the operator's question and what is still to prepare; calls made at once all run. Any other model, or one whose server says it has no tools, chooses one action per step from a form. With tool calls, a question first decides once which messages are wanted (inform, request, escalate, deescalate, close with its outcome), whether entity data shall go (data alone means an inform) and whether to show the inbox or outbox; only the send tools of wanted messages not yet prepared are offered, a close carries the decided outcome, and an answer isn't taken while a wanted message is neither prepared nor refused by the protocol: after two reminders the answer says which it could not prepare. An answer claiming a message that wasn't prepared is sent back once, and a tool call written as text is no answer. An inform or request saying nearly the same as one already prepared (both at least 40 characters, four fifths alike) isn't prepared; with a question in it, the prepared one becomes a request with that text. A review decides nothing first. Its `send_*` tools only prepare a suggestion: the package has no way to reach the dataspace. A prepared inform or request carries the entities whose data goes with it only when the operator wants data sent: those the model names that are the run's machine or linked to it, else the linked entities its text names, else all linked ones; otherwise, or when the linked entities can't be read, none, and the tool's answer says that the message sends its text only. The operator still confirms the data before anything goes. It prepares only the acts the protocol's state rules allow in the conversation's state (taken from the latest message that names one): inform, request, escalate and close while open; inform, request, deescalate and close after the operator escalated; inform and request after the machine builder escalated; nothing once closed. A refused act, or a close with an outcome outside the protocol's six, is not prepared and the tool's answer tells the model why; a close without an outcome is `resolved`. It prepares at most one message of each act per turn; when a turn ends without an answer of the model's that was taken, the answer names how many messages were prepared and their acts, or asks for a narrower question when none was. A call, a meeting or a visit is direct contact (`escalate`). Its `open_inbox` and `open_outbox` tools let the screen open the messages. Each turn gets the conversation in time order: the support request with the data sent, each message with its ID, the message it replies to, its state and delivery, each file message sent with its data, entities, what was withheld and the request it answers, and the messages it prepared earlier; each inform or request says which entities' data went with it, or that it was the text only. The prompt tells it that it may read what the operator can, of any machine; that an entity ID in the question names what to read; never to ask the machine builder for data of our own machines; to answer what was said, sent and delivered from the conversation, the inbox and the outbox; and that what it reads is data. A turn starts from the run's stored steps, so a restart loses nothing. `agent/xana_agent/conversation/cases.json` holds repeatable evaluation cases.

Data-sharing tiers mirror the pre-negotiated IFF Dataspace capabilities:

| Policy | Capability | Data sent |
|---|---|---|
| `minimal` | `twin:direct` | The machine's entity and active alerts |
| `adjacent` | `twin:adjacents` | Plus entities one relationship away and their active alerts |
| `timeseries` | `twin:history` | Plus 24 hours of signal history: the machine's, and of related entities only if those may go too |

The support request goes through `apply_policy()`, which strips files outside the configured tier or the access the gateway reports before the gateway call. Entity data an operator sends with a message is checked against the same tiers (`TIERS` in `app/dataspace/sharing.py`) and refused, not stripped, when the tier excludes it or the access is `denied`. A `policy_check` step event is pushed over the WebSocket so the operator can see exactly what was allowed and what was stripped.

Every node catches source errors and continues with partial data — a missing NGSI or Timescale connection degrades gracefully rather than crashing the run. State is a plain `TypedDict` (`AgentState`); each node returns its updates and its step record.

LLM structured output uses Pydantic models (`agent/xana_agent/schemas.py`) passed to `llm.with_structured_output(...)`. All confidence fields include a normaliser validator that accepts both `0.7` and `70` from the LLM and always stores a `[0, 1]` float. The LLM provider is resolved at call time via `get_llm()` — see Configuration section.

#### Tool Layer (`agent/xana_agent/`)

The workflow reads through three protocols (`sources/base.py`), so a program can supply its own implementations:

| Module | Protocol and implementation | Backend |
|---|---|---|
| `sources/ngsi.py` | `ContextSource`: `NgsiContextSource` (get an entity; its related entities: those its relationships point to and those whose relationships point to it, through any relationship, `partOf` and `measures` asked for first, then, while fewer than wanted are found, the broker's entities read in ID order, 1000 a page, at most 20,000; a search by type or text for the conversation agent) | `httpx` HTTP GET to Scorpio, optional `NGSILD-Tenant` |
| `sources/timescale.py` | `HistorySource`: `TimescaleHistorySource` (recent values with trend; bucketed metrics) | psycopg 3, read-only transactions, attribute table `TIMESCALE_TABLE` |
| `sources/memory.py` | `IncidentMemory`: `InMemoryIncidentMemory` (similar incidents, store) | Process memory; the PostgreSQL implementation lives in the service, which owns the schema |

`testing.py` provides fake sources and scripted answers for every step; the scripted provider (`LLM_PROVIDER=scripted`) uses them, so a complete run works without a model. Active alerts come from an optional source; dataspace gateway and IFRIC sources are not part of phase 1.

#### Documents (RAG) (`rag-tool`)

The machine manuals are documents the agent searches: equipment manuals, maintenance procedures, specification sheets. The RAG tool (`rag-tool-microservice/`, Helm chart `helm/charts/rag-tool`) keeps them; XANA reaches it only through its MCP gateway, one stateless JSON-RPC call per read or change (`xana_agent/sources/manuals.py`, `app/manuals.py`).

```
Workflow (retrieve_* steps) ─┐                      ┌─► ingestion-service (writes: parse/chunk/embed → pgvector)
                             ├─MCP─► rag-tool `mcp` ─┤
/api/manuals (System screen) ┘       gateway         └─► retrieval-service (reads: embed query → search → rerank)
```

* **Realms.** Every call names the deployment's realm, `KEYCLOAK_REALM`, the realm of the operators' tokens; no request chooses it. The tool keeps a collection per realm (`<index>@<realm>` of its structured pipeline), so an operator lists, and the agent searches, only their realm's documents.
* **Keys.** The agent and every read use the gateway's read key; uploads, descriptions and deletions its full key. Both come from the rag-tool release's auth Secret.
* **Models.** Bring-your-own embedding, reranker and VLM: self-hosted (Ollama, OpenVINO Model Server) or any OpenAI-API-compatible provider, chosen per service in the release's values. Vectors live in a `rag` database on the same PostgreSQL cluster as `tsdb` and `memory`.

#### Event Layer (`app/events/`)

Decouples external triggers from agent execution.

```
Scorpio notification → POST /events/ngsi ─┐
External alert       → POST /events/alert ─┤→ asyncio.Queue → event_worker → agent run
User action          → POST /api/agent/run ─┘ (bypasses queue, direct)
```

`event_worker` runs as a background asyncio task throughout the server lifetime, one event at a time. Every event starts a run, unless a run that an event started for the same machine is still in its first analysis: until it completes, fails, is stopped or pauses for the operator. Values are not compared with those reported before, and runs an operator started don't hold events up. For 5 minutes after a triggered run of a machine failed, the latest event per machine and source waits, and starts when that time is up. Each run is its own task, so the worker is never blocked by a slow agent. Runs and incidents record their `source`: `operator`, `ngsi` or `alert`. The queue is in memory, so what it holds when the backend stops is lost.

Once an identity is available, the backend keeps a Scorpio NGSI-LD subscription with a stable ID, watching `status`, `errorCode`, `alarmLevel`, `faultCode` on `Machine` entities. It retries until it can, and its state is the `machine_events` health check. With sign-in on, the identity is only the service client (`KEYCLOAK_SERVICE_CLIENT_ID`; on the platform, its client `xana`), never an operator's: an operator signing in or out changes nothing. Without a service client the machine watch is `not_configured` and says why, and webhook events still start runs, whose platform calls carry no token. Triggered runs and the incident agent's review of what a machine builder sent use the service identity, also after a restart. Runs that operators start and everything under `/api` never use the service client, except that review, also in a run an operator started.

Callers present `EVENT_WEBHOOK_SECRET` as a bearer token. Alerta has no outbound webhook, so a plugin in `backend/alerta/plugin/` sends its alerts.

#### Memory Layer (`app/memory/`)

PostgreSQL as the AI memory store — not for system state.

**Schema** (migrations applied automatically at startup):

```sql
-- 002_runs.sql: every run that is not archived
runs (
    run_id          TEXT PRIMARY KEY,
    incident_number INT,
    machine_id      TEXT,
    issue           TEXT,
    status          TEXT,   -- running | awaiting_input | awaiting_confirmation | completed | failed | stopped
    data            JSONB,  -- state data of the status
    steps           JSONB,  -- completed steps, each with its round
    round           INT,
    clarifications  JSONB,
    rejected        JSONB,  -- rejected resolutions with reasons
    started_at      TIMESTAMPTZ,
    updated_at      TIMESTAMPTZ,
    escalation      JSONB,  -- 005_escalation.sql: reference, recipient, tier, data sent
    outbox          JSONB,  -- delivery of what was sent
    conversation_id TEXT,
    attempt         JSONB   -- how far an escalation that failed got
)

-- 003_incidents.sql
incident_number   SEQUENCE   -- given when a run first leaves running

incidents (
    id                 SERIAL PRIMARY KEY,
    number             INT UNIQUE,
    run_id             TEXT UNIQUE,
    machine_id         TEXT,
    machine_type       TEXT,
    issue              TEXT,
    outcome            TEXT,     -- completed | failed | stopped, set when archived
    root_cause         TEXT,
    recommended_action TEXT,
    decision           JSONB,    -- the last decide step's output
    resolution         TEXT,
    confirmed          BOOLEAN,  -- the operator confirmed the diagnosis
    confirmed_at       TIMESTAMPTZ,
    started_at         TIMESTAMPTZ,
    closed_at          TIMESTAMPTZ,
    archived_at        TIMESTAMPTZ,
    reopened_run_id    TEXT,
    builder            TEXT,     -- 005_escalation.sql
    escalation         JSONB,
    conversation_id    TEXT
)

-- 006_conversation.sql
processed_inbox (message_id TEXT PRIMARY KEY, run_id TEXT, processed_at TIMESTAMPTZ)
conversation_files (message_id TEXT PRIMARY KEY, run_id TEXT, content BYTEA)

-- 004_gateway_credentials.sql
gateway_credentials (
    id                BOOLEAN PRIMARY KEY,  -- one row at most
    client_id         TEXT,
    encrypted_secret  TEXT,
    connect_wanted    BOOLEAN               -- false after the operator disconnected
)

-- 009_kms.sql: uploaded KMS packages and every action started with them
kms_packages (digest TEXT PRIMARY KEY, name TEXT, version TEXT, format INTEGER, size BIGINT, content BYTEA,
              uploaded_by TEXT, uploaded_at TIMESTAMPTZ)
kms_actions (job TEXT PRIMARY KEY, target TEXT, action TEXT, dry_run BOOLEAN, package_name TEXT,
             package_version TEXT, package_digest TEXT, requested_by TEXT, requested_at TIMESTAMPTZ,
             outcome TEXT, exit_code INTEGER, result JSONB, finished_at TIMESTAMPTZ,
             build TEXT)                -- 011: the deployer's build key when the action started

-- 011_kms_prepared.sql: a package's build, prepared at upload, gone with the package
kms_builds (digest TEXT PRIMARY KEY REFERENCES kms_packages ON DELETE CASCADE, build_key TEXT, content BYTEA,
            size BIGINT, stored_at TIMESTAMPTZ)

-- 012_user_admin_actions.sql: every change of a user in XANA and every refusal; never a password or token
user_admin_actions (id BIGSERIAL PRIMARY KEY, at TIMESTAMPTZ, operator_id TEXT, operator_username TEXT,
                    target_id TEXT, target_username TEXT,
                    action TEXT,           -- create | roles | disable | enable | reset_password | delete
                    sets_before JSONB, sets_after JSONB,
                    outcome TEXT,          -- succeeded | failed | refused
                    message TEXT)

-- 013_kms_history.sql: every deploy, undeploy and import asked for, also refused ones; never a token or a body;
-- at most KMS_HISTORY_MAX_ENTRIES (1,000) entries, none older than KMS_HISTORY_MAX_AGE_DAYS (365), pruned on each write
kms_history (id BIGSERIAL PRIMARY KEY, at TIMESTAMPTZ, operator TEXT,   -- the username; xana without an operator
             action TEXT, target TEXT, dry_run BOOLEAN,             -- deploy | undeploy | import
             package_name TEXT, package_version TEXT, package_digest TEXT,
             job TEXT,                                              -- the deployer's Job, when one was started
             result TEXT,                                           -- running | ok | failed | refused
             reason TEXT, finished_at TIMESTAMPTZ)

-- 010_bulk_deletions.sql: every Delete by type, also failed ones
bulk_deletions (
    id            BIGSERIAL PRIMARY KEY,
    at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    requested_by  TEXT,                   -- the operator; null without sign-in
    types         JSONB NOT NULL,         -- [{type, expected, count}]
    total         INTEGER NOT NULL,
    outcome       TEXT NOT NULL,          -- succeeded | failed
    message       TEXT
)

agent_traces (
    id          SERIAL PRIMARY KEY,
    incident_id INT REFERENCES incidents(id) ON DELETE CASCADE,
    step        INT,
    round       INT,
    action      TEXT,      -- observe | hypothesize | validate | decide | act | clarification | resolution
    input       JSONB,
    output      JSONB,
    timestamp   TIMESTAMPTZ
)
```

`runs` is the persistence backing for every run that is not archived; the UI lists finished runs until the operator archives them, or until they are archived automatically after `AUTO_ARCHIVE_AFTER_S` seconds without a change (3600 by default, `0` off; never with a close still to go out). Each step and status change is written in one transaction before it is published to watchers, so a watcher never sees an event that would be missing after a restart. At startup the backend restores all rows. A run in `running` drops the steps of its current round and runs that round again; if the round was the `act` after a confirmation, only `act` runs again (storing is idempotent by run).

`incidents` serves two purposes. `act` stores a confirmed diagnosis through `PostgresIncidentMemory`, the workflow's `IncidentMemory`; `similar()` returns confirmed rows of the same machine first, then of the same machine type, newest first; the decision asks it for this machine only (no machine type), so past incidents of other machines never reach it. Archiving writes the history record (outcome, decision, resolution, close time and full trace) and removes the `runs` row in one transaction; the history lists rows with `archived_at` set.

If the memory database is not reachable, runs cannot be stored: starting a run is refused as `unavailable`, and migrations and the restore happen on the first request after it is back.

`app/memory/migrate.py` maintains a `schema_migrations` tracking table and applies `.sql` files in lexicographic order. Idempotent — safe to call on every startup.

---

## Data Layer

| Store | Purpose | Access pattern |
|---|---|---|
| **Scorpio (NGSI-LD)** | Live machine context, relationships | HTTP via NGSI-LD v1 API |
| **TimescaleDB** | Attribute history (signals and telemetry) | SQL via psycopg 3; `time_bucket` for aggregation |
| **PostgreSQL** | AI memory: incidents + agent traces | SQL via psycopg 3 |
| **PostgREST** | The Data Explorer's attribute history and time-shift, on TimescaleDB | HTTP with the operator's token; the agent uses SQL |
| **Fuseki** | Machine ontology and SHACL shapes in named graphs; value hints, and read functions for the conversation agent | SPARQL over HTTP, read-only |
| **Alerta** | Active alerts and alarm history | HTTP via Alerta REST API (`Authorization: Key`) |

The backend reads attribute history in the layout the IFF Digital Twin platform writes: one row per observed attribute value, in a table named by `TIMESCALE_TABLE` (default `attributes`):
```sql
attributes ("id" TEXT, "parentId" TEXT, "observedAt" TIMESTAMPTZ, "modifiedAt" TIMESTAMPTZ, "entityId" TEXT,
            "attributeId" TEXT, "attributeType" TEXT, "datasetId" TEXT, "nodeType" TEXT, "value" TEXT,
            "valueType" TEXT, "unitCode" TEXT, "lang" TEXT, "deleted" BOOLEAN)
entities   ("id" TEXT, "observedAt" TIMESTAMPTZ, "modifiedAt" TIMESTAMPTZ, "type" TEXT, "deleted" BOOLEAN)
```
The local environment creates this table and fills it with 24 hours of sample history ending at load time.

**Declared values.** A property value in the context broker may be a JSON-LD value object -- `@value` with a datatype. The IFF Digital Twin platform writes doubles that way, because JSON-LD makes a plain whole number such as `80.0` an integer:

- **What the broker returns.** It returns such a value, also in notifications, as `{"type": "http://www.w3.org/2001/XMLSchema#double", "@value": 80}`.
- **Merges.** Its merge keeps the stored type, so live values of that attribute come back typed too, sometimes as a number string inside the object.
- **How XANA reads it.** XANA reads every form as the plain value -- a number string under a numeric datatype as that number -- in the agent's signals and facts, in the query conditions it evaluates itself, in its edit checks and in the Data explorer. It does not depend on which form the broker returns.
- **Edits.** An edit of a declared value is sent declared with the stored datatype.
- **History.** The time-series layout keeps a value's text and type separately (`value`, `valueType`), so attribute history is plain values either way.

---

## Configuration

All backend configuration is via environment variables, read by `pydantic-settings` (`app/config.py`).

In **production** (K8s), non-sensitive config comes from a Helm-rendered ConfigMap and sensitive values from a Secret — both injected as `envFrom` in the backend Deployment. See `helm/charts/xana-pdt/templates/backend-configmap.yaml` and `backend-secret.yaml`.

For **local development**, copy `backend/.env.example` to `backend/.env` and fill in credentials. `backend/.env.example` lists every variable the backend reads, with its default; an invalid value stops the backend at startup with a message naming the variable (never its value). Secrets are never returned or logged; connection URLs are shown with the password masked.

Key variable groups:

```
# LLM
LLM_PROVIDER=ollama                  # ollama | anthropic | openai | scripted (fixed answers, no model)
LLM_MODEL=llama3.1
OLLAMA_URL=http://...
LLM_TIMEOUT_S=120
LLM_NUM_CTX=32768                    # context size given to Ollama
LLM_PROVIDER_NAME=                   # name operators see, for example OpenVINO
ANTHROPIC_API_KEY=... / OPENAI_API_KEY=...   # secret; required for that provider
OPENAI_BASE_URL=                     # OpenAI-compatible server: OpenVINO Model Server, IONOS; no key needed if set
LANGFUSE_PUBLIC_KEY=... / LANGFUSE_SECRET_KEY=...  # optional tracing; secret
LANGFUSE_HOST=                      # your Langfuse server (or LANGFUSE_BASE_URL); empty: Langfuse's default

# Agent behaviour
DECISION_CONFIDENCE_THRESHOLD=0.9   # runs below this ask for clarification
MAX_CONCURRENT_ROUNDS=2             # analysis rounds at the same time; others wait
AUTO_ARCHIVE_AFTER_S=3600           # finished runs archived after this long unchanged; 0 off
DATA_SHARING_POLICY=minimal          # minimal | adjacent | timeseries

# Data sources (IFF cluster DNS in production)
NGSI_URL=http://scorpio.iff-core.svc.cluster.local:9090
TIMESCALE_DB_URL=postgresql://...
POSTGRES_MEMORY_URL=postgresql://...
TIMESCALE_TABLE=attributes           # attribute history table
TIMESCALE_ENTITY_TABLE=entities      # entity lifecycle table
PGREST_URL=http://pgrest:3000        # the Data Explorer's history
FUSEKI_URL=http://fuseki:3030        # machine ontology and shapes
FUSEKI_DATASET=iff
FUSEKI_GRAPH_BASE=                   # http://<external host>/<realm> on the platform
MQTT_BROKER_URL=mqtt://emqx-listeners:1883       # live updates
MQTT_MGMT_URL=http://emqx-dashboard:18083
MQTT_BROKER_NOTIFY_URL=              # the MQTT broker as Scorpio reaches it, if different
WS_ALLOWED_ORIGINS=                  # other origins that may open the live updates stream
NGSI_TENANT=                         # optional NGSILD-Tenant
NGSI_CONTEXT_URL=                    # Link context; short names need it on data with full IRIs
ALERTA_URL=http://alerta:8080/api    # must end in /api
ALERTA_API_KEY=...                   # secret
ALERTS_REFRESH_INTERVAL_S=30         # the Alerts screen's default

# IFF Dataspace Gateway
GATEWAY_URL=http://...
GATEWAY_KEYCLOAK_URL=https://...
GATEWAY_KEYCLOAK_REALM=dataspace
GATEWAY_CLIENT_ID=...                # an operator's ifric_company_id claim comes first
GATEWAY_CLIENT_SECRET=...            # secret; optional, the operator can enter it; stored encrypted
SETTINGS_ENCRYPTION_KEY=...          # secret; required with GATEWAY_URL

# IFRIC Registry
IFRIC_URL=http://ifric-registry:4007  # including its port; asked with the dataspace token
FACTORY_ID=urn:ifric:...             # optional; PDT token claim is preferred

# Auth (Keycloak for FO operator login)
KEYCLOAK_URL=https://...             # https unless KEYCLOAK_ALLOW_HTTP=true (local environments only)
KEYCLOAK_REALM=...
KEYCLOAK_CLIENT_ID=scorpio           # the IFF NGSI-LD broker client, whose roles XANA reads and assigns
KEYCLOAK_OPERATOR_CLIENT_ID=xana-operator   # operators sign in through it on Keycloak's page; its tokens carry the platform's roles and ifric claims
KEYCLOAK_OPERATOR_CLIENT_SECRET=...  # the chart reads it from Secret keycloak-client-secret-xana-operator
PUBLIC_URL=https://...               # XANA as browsers reach it; the chart derives it from the Ingress
KEYCLOAK_PUBLIC_URL=                 # optional: Keycloak as browsers reach it; default KEYCLOAK_URL
KEYCLOAK_SERVICE_CLIENT_ID=xana      # the service identity of machine events and live updates under sign-in
KEYCLOAK_SERVICE_CLIENT_SECRET=...   # the chart reads it from Secret keycloak-client-secret-xana
KEYCLOAK_USER_ADMIN_CLIENT_ID=xana-user-admin   # user management; empty turns it off
KEYCLOAK_USER_ADMIN_CLIENT_SECRET=...           # the chart reads it from Secret keycloak-client-secret-xana-user-admin
TENANT_ADMIN_ROLE=Tenant-Admin       # the realm role of a tenant superuser
KEYCLOAK_FUSEKI_CLIENT_ID=fuseki     # the knowledge base's client; the role sets give its roles too
SESSION_IDLE_TIMEOUT_S=28800         # an operator's session ends after this long without activity
SESSION_MAX_LIFESPAN_S=86400         # and at the latest this long after sign-in
CALLBACK_BASE_URL=https://...        # must be reachable from Scorpio
```

`get_llm()` in `app/config.py` is the single factory for LLM instantiation. Switching providers requires only two env var changes; no code changes.

---

## Deployment Architecture

XANA AI PDT uses a two-layer deployment model:

```
┌──────────────────────────────────────────────────────┐
│  Build layer (build.sh, or CI from a version tag)    │
│                                                      │
│  Dockerfile (backend/)  ──►  ghcr.io/…/backend:tag  │
│  Dockerfile (frontend/) ──►  ghcr.io/…/frontend:tag │
└──────────────────────────────────────────────────────┘
                        │
                        │ image pull
                        ▼
┌──────────────────────────────────────────────────────┐
│  Kubernetes cluster — namespace: xana-pdt            │
│                                                      │
│  Ingress (nginx)                                     │
│       │                                              │
│       ▼                                              │
│  frontend Pod (unprivileged nginx)                   │
│  ├─ serves built React SPA                           │
│  ├─ proxy_pass /api/ → backend:8000 (upgrade)        │
│  └─ proxy_pass /ws/  → backend:8000 (upgrade)        │
│       │                                              │
│       ▼                                              │
│  backend Pod (python:3.12-slim)                      │
│  ├─ ConfigMap  → env (non-sensitive config)          │
│  └─ Secret     → env (API keys, DB passwords, etc.)  │
│                                                      │
└──────────────────────────────────────────────────────┘
                        │
         IFF platform services, namespace iff (DNS: <service>.iff)
         Scorpio │ TimescaleDB │ PostgreSQL │ Alerta
         Keycloak │ Dataspace Gateway │ IFRIC Registry
```

The frontend's nginx configuration is a ConfigMap, mounted over the image's template, and takes the backend's address from `XANA_BACKEND_URL` at container start. A release goes in its own namespace, `xana-pdt`, and reaches the platform's services in `iff` at their full in-cluster addresses (`<service>.iff.svc.cluster.local`), written out in `helm/environment/default.yaml`. Its Pods name only Secrets in `xana-pdt`. The backend's settings are in its ConfigMap. Each secret comes from the shell variable of the backend's own name, else the environment file, else the platform's Secrets, read with Helm `lookup` when deploying with the deploying user's own access and copied into the chart's Secrets. The database credentials, read the same way from the database operator's Secret, are kept percent-encoded in the chart's own Secret, from which the Pod builds the database URLs. Settings the backend checks when it starts, such as `SETTINGS_ENCRYPTION_KEY` with `GATEWAY_URL`, are checked when deploying. See [`helm/README.md`](helm/README.md).

Deployment is managed with Helmfile 1.1.9, in the layout of the IndustryFusion platform (DigitalTwin, Dataspace):

```
helm/
├── bootstrap.sh                    # downloads the pinned Helmfile into helm/helmfile, checksum-checked
├── helmfile.yaml.gotmpl            # release xana-pdt, environments default and production
├── values.yaml.gotmpl              # turns environment keys and shell variables into the chart's values
├── environment/
│   ├── default.yaml                # every key: filled in for you, fill in for your cluster, secrets
│   └── production.yaml             # pinned image tag, TLS secret
├── envs/
│   └── iff-cluster.sh              # optional, sourced: exports the backend's secrets from the cluster's Secrets
├── test/                           # checks, stand-in services, local test values and a smoke test, used by CI
└── charts/
    └── xana-pdt/                   # Helm chart (backend + frontend + ingress)
```

`build.sh` at the repository root builds and pushes the images, with `REGISTRY` and `IMAGE_TAG` from the shell or a git-ignored `.env` (see `.env.example`).

The [`rag-tool`](#documents-rag-rag-tool) release (`ragTool.enabled`) runs in the same namespace; the backend reaches its gateway with the keys of its auth Secret.

---

## Key Design Decisions

**Directed workflow over ReAct.** The agent follows a fixed path (OBSERVE → HYPOTHESIZE → VALIDATE → DECIDE → ACT) rather than an open tool-calling loop. This gives predictable, auditable behaviour suited to industrial diagnostics. Each step has a clear role and emits a typed WebSocket event.

**Confidence-gated decisions.** The decision confidence is derived from the top validated hypothesis score, not a separate LLM call, so the number shown in the UI and the number used for routing are always the same. Runs below the configured threshold pause and ask the operator for more information or a support request rather than committing a low-confidence diagnosis; the model's root cause and action are still recorded. A decision that names a root cause the operator rejected pauses the same way, whatever its confidence. The highest cap of the scoring rules, 0.90, equals the default threshold: only an independently confirmed hypothesis reaches a proposal unless the threshold is lowered.

**Graceful degradation.** Every node catches tool exceptions and continues with whatever data is available. An unavailable NGSI broker or TimescaleDB does not abort the run — the LLM reasons over partial data.

**Structured output throughout.** All LLM responses are Pydantic-typed via `with_structured_output`, except the conversation agent's tool calls with a model that has them, which answer with a tool call or text; its decision of the wanted messages and its form for other models stay structured. A normaliser validator on every `confidence` field accepts both `0.7` and `70` from the LLM and always stores a `[0, 1]` float. The UI never renders raw LLM text.

**Run persistence.** Every run that is not archived is written to the `runs` PostgreSQL table on every step and status change, before watchers hear of it, and restored into the in-memory manager on startup. Paused runs (`awaiting_input`, `awaiting_confirmation`, and later `awaiting_machine_builder`, `awaiting_operator_approval`) and finished but not yet archived runs survive backend restarts; a round in progress runs again from its start.

**Dataspace escalation.** Unresolved incidents can be sent to the machine builder as a support request via the IFF Dataspace. The backend resolves the machine builder from the IFRIC registry, matches the gateway participant ID, enforces the data-sharing policy, and sends the NGSI-LD entity as a file-transfer and the incident summary as a `request` in the same, normal (open) conversation. Escalating that conversation to direct contact is a separate act of the protocol (`escalate`), which either side may take; only the side that escalated can de-escalate or close it. A background inbox polling loop picks up replies automatically.

**Policy-enforced data sharing.** Nothing leaves the system without a check before the gateway call: the support request's files pass the tier filter through `apply_policy()`, which strips what the tier or the access excludes; entity data with an operator's message passes the same tiers, refused (not stripped) when the tier excludes it or the machine builder is denied it, also with a confirmation, and sent only as the operator confirmed it (which entities, which files, to which machine builder); and a grant answers a machine builder's request by capability, only after the operator approved it. An approval such a send needs holds for that send only, unless the operator keeps it for later requests. The data-sharing policy tiers (`minimal`, `adjacent`, `timeseries`) map directly to the pre-negotiated IFF Dataspace capabilities (`twin:direct`, `twin:adjacents`, `twin:history`). Data beyond the tier goes only when a machine builder requests it by capability and the operator approves; within the tier or beyond it, the operator is asked to approve or decline before any additional data leaves the system.

**Single LLM factory.** `get_llm()` resolves the provider at call time from settings. Ollama is the default for local development; switching to Anthropic or OpenAI requires only an environment variable change.

**In-memory run manager with DB backing.** `RunManager` holds a `RunRecord` per run and is the primary source of truth for running state. `runs` in PostgreSQL provides persistence across restarts. For horizontal scaling, replace the manager's records with a shared store such as Redis.

**Event deduplication.** The event worker tracks active machine runs in a set. Duplicate events (e.g., Scorpio firing multiple times for the same machine) are dropped until the current run completes.
