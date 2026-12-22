# XANA AI PDT — Backend

Python 3.12 / FastAPI backend of XANA AI PDT. It is built in phases (issue #12). Today it provides:
- the service runtime: configuration, language model selection, and a health report of every dependency;
- sign-in through Keycloak, one session per operator, and each request's operator's token for the platform ([Sign-in](#sign-in));
- the incident memory database and its migrations;
- the Data Explorer's routes on the context broker and the attribute history ([Data Explorer](#data-explorer));
- runs that operators start, clarify, confirm or reject, stop and archive, with a live stream and the incident history ([API](#api));
- runs that start from machine events and alerts ([Machine events](#machine-events));
- a local environment with sample machine data;
- the diagnostic agent workflow as a package of its own ([`agent/README.md`](agent/README.md)).

See [`architecture.md`](../architecture.md) → Backend.

```
app/                 service: settings and get_llm(), health checks, API routes, memory migrations
  api/               HTTP and WebSocket routes, error shape
  runs/              run manager: lifecycle, rounds in the background, stream subscribers
  memory/            migrations, run and incident storage, the workflow's incident memory
migrations/          numbered .sql files, applied once each at startup
agent/               the xana-agent package: diagnostic agent workflow, installable and usable on its own
sample_data/         sample machine data (exported from the UI mock) and its loader
compose.yaml         local environment
```

## Machine events

A problem on a machine starts a run by itself. `POST /events/ngsi` and `POST /events/alert` add to a queue of 1000, with one worker. Such a run appears and behaves like any other, with `source` `ngsi` or `alert`.

- **Who may call:** whoever presents `EVENT_WEBHOOK_SECRET` as `Authorization: Bearer <secret>`. Without one set, every call is refused. Whoever may read subscriptions from the broker can read the secret.
- **The subscription:** with `CALLBACK_BASE_URL`, the backend as the broker reaches it, it keeps `urn:ngsi-ld:Subscription:XanaPDT:MachineWatch`. It needs an identity when sign-in is on, tries again until it has one, and updates what exists after a restart. It isn't deleted on shutdown. The `machine_events` check in the health report gives its state.
- **Platform data:** `MACHINE_WATCH_TYPE` and `MACHINE_WATCH_ATTRIBUTES` say what it watches, as short names under `NGSI_CONTEXT_URL` or as full IRIs. **`status` is a term of NGSI-LD's core context, and the broker keeps that meaning under any context, so on data with full IRIs, name it in full.** A wrong type or attribute matches nothing, and the check still says `ok`. This hasn't been tried on the real platform. **In a tenant, expect nothing to be delivered:** with `NGSI_TENANT` the broker reads a subscription's context from its default tenant only, and drops every notification unless the same context is subscribed there too, so the check is `degraded`.
- **The identity:** `KEYCLOAK_SERVICE_CLIENT_ID` and `KEYCLOAK_SERVICE_CLIENT_SECRET` name a client with a service account, which needs `Factory-Reader` and `Subscriber` on client `scorpio` (or `Factory-Admin`): the first to read and to pass the MQTT broker's check, the second because the context broker lets only `Subscriber` or `Factory-Admin` create, renew and delete a subscription. On the platform it is client `xana`, which holds both and which the chart takes by default. Triggered runs and the subscription use only this, also after a restart, never an operator's token: an operator signing in or out changes nothing. Without one and with sign-in on, the subscription is `not_configured` and says so, and events still start runs, whose platform calls carry no token. Runs that operators start and routes under `/api` never use it.
- **What starts a run:** every event, unless a run that an event started for that machine is still in its first analysis, until it completes, fails, is stopped or pauses for the operator. Paused runs and runs an operator started hold nothing up. From the broker: each entity with an ID, with no comparison against values reported before, as the broker notifies every write. From an alert: one that isn't a repeat, not `ok`, `normal`, `up`, `cleared`, `informational`, `debug` or `trace`, and not `closed`, `expired`, `shelved` or `blackout`. An operator can still start a second run on a machine.
- **When things fail:** a full queue answers 503. While the memory database is down, the event waits. Data it refuses for what it is, or its size, is dropped and logged, and anything else is tried again. A body over 10 MiB answers 413. After a triggered run failed, a machine's events start nothing for 5 minutes: the latest per source is held in memory, and starts when that ends. With the language model down, the run starts and fails visibly. An unknown short name is logged and dropped. **What is in the queue when the backend stops is lost.**
- **Alerta:** it has no outbound webhook, so `alerta/plugin/` sends its alerts, with `XANA_EVENTS_URL` and `EVENT_WEBHOOK_SECRET` set in Alerta's environment. It is loaded by adding the folder to `PYTHONPATH` and `xana_events` to `PLUGINS`, as the local environment does. **The platform's Alerta doesn't load it,** as its chart installs plugins from one fixed repository by name, so it needs an image or chart change there.
- **Answering a triggered run:** an operator's clarification starts a round with that operator's token, not the service identity's. See [Sign-in](#sign-in).

## Dataspace

With `GATEWAY_URL`, the backend is a participant of the IndustryFusion Dataspace. Its contract is `gateway-api.md` in that repository. `GATEWAY_KEYCLOAK_URL` has to be the address the dataspace's services know Keycloak by, as they compare a token's issuer exactly, and `SETTINGS_ENCRYPTION_KEY` is required. The client ID is an operator's `ifric_company_id` claim, or else `GATEWAY_CLIENT_ID`.

The client secret is entered on the Dataspace screen or set in `GATEWAY_CLIENT_SECRET`. Once accepted, it is stored encrypted in `gateway_credentials`. If the key changes, the stored secret can't be read, and the screen asks for it again. The token stays in memory. It is checked every 60 seconds and renewed with 120 seconds left, and after 3 failures in a row renewal stops and the screen says so. The backend connects by itself at startup, with sign-in on or off, and after sign-in when it isn't connected, unless the operator disconnected. An operator who connects it does so as their own company, or as `GATEWAY_CLIENT_ID` without one, never as another operator's. With sign-in on and nobody signed in, the client is `GATEWAY_CLIENT_ID`; a connection that is made stays when an operator of another company signs in, and the status names the client in use. If the dataspace can't be reached, it tries again every 60 seconds until it connects; a rejected credential is not tried again. The same happens after renewal has failed 3 times in a row: renewal stops, and connecting again is tried every 60 seconds, unless the operator disconnected. The `dataspace_connector` health check says why it isn't connected.

The health report's `dataspace_connector` check reads through the participant's adapter, as the contract offers agents nothing that reaches the connector. A connector failing behind a working adapter doesn't show there.

## Escalation

`POST /api/agent/escalate/{id}` sends a support request to the machine's builder, from `awaiting_input` or `awaiting_confirmation`: the data with `POST /outbox/files`, then the incident as a `request` in the same, normal (open) conversation. `GET /api/agent/escalate-preflight/{id}` says first whether that is possible, and why not; for a run in another state the reason names its status. The `escalate` step holds the gateway's `conversation_id`, the request's `message_id` and the data message's `files_message_id`, by which both sides can compare what was sent. Escalating the conversation to direct contact is a separate act in it (see below). `DATA_SHARING_POLICY` decides what may go: `minimal` the machine's entity and alerts, `adjacent` also entities one relationship away, `timeseries` also 24 hours of signal history, of related entities only if those may go too. The dataspace doesn't enforce this, so the backend filters. A capability also needs access `auto` or `approved` for that builder, so `adjacent` sends only the machine's data until `twin:adjacents` is approved on the Dataspace screen. A `policy_check` step shows what was sent and withheld.

A failed send leaves the run's status as it was. Trying again doesn't send the files again, except if the backend stopped just after the gateway accepted them, as the contract has no idempotency key.

## Conversation with the machine builder

`INBOX_POLL_INTERVAL_S` (default 15) sets how often the inbox is read. A message is stored, with its step and ID in one transaction, before it is acknowledged, and a message for no run stays unacknowledged. Only an operator's request sends anything, with `POST /api/agent/conversation-act/{id}`: `inform`, `request`, `escalate` (direct contact), `deescalate`, `close` with one of the protocol's outcomes `resolved`, `withdrawn`, `rejected`, `failed`, `timed_out` or `escalated` (an earlier client's `not_resolved` is sent and recorded as `failed`; `superseded` and other outcomes are refused as `invalid`), and `cancel`, which withdraws one of the operator's own open requests (named by `in_reply_to`, or the only one) while the conversation goes on; without such a request it is refused as `invalid`. While the machine builder has escalated, the backend refuses the operator's `close` and `deescalate` as `conflict` before anything reaches the gateway: only the machine builder can end its escalation. `POST /api/agent/record-close/{id}` records a close communicated elsewhere, also as `superseded`, and `not_resolved` as `failed`.

The incident agent (`POST /api/agent/ask/{id}`) reads and answers, and what it drafts is a suggestion. It has no way to reach the dataspace. It prepares only the acts the conversation's state allows, only the protocol's close outcomes (`resolved` when it names none), and at most one message of a kind per turn. Its answer holds `reply` and `show_messages`: `inbox` or `outbox` when it opened the received or sent messages for the operator's screen, else null.

Evaluation cases for tool selection and behaviour need no dataspace: `python -m xana_agent.conversation.evaluate` runs them by rules, as the tests do, and `python -m app.evaluate` with the configured model.

## IFRIC registry

With `IFRIC_URL`, including its port (the registry's default is 4007), company names, machine builders and factory details come from the IFRIC registry, asked with the dataspace token. The registry and dataspace must share a realm, and a participant's ID must equal its company's `company_ifric_id`, or the registry refuses it. `FACTORY_ID` names the factory when the operator's token has no `ifric_factory_id`.

A machine's builder is asked for with the machine's entity ID, so it has to be the registry's `asset_ifric_id`; if not, the machine has no known builder, and escalation says so. Machine names come from the context broker, as registry assets have none.

A failed name lookup gives an empty name, and a screen shows the identifier. In the health report, `401` and `403` count as failures.

## Documents (RAG)

With `RAG_GATEWAY_URL`, the RAG tool's gateway (its MCP endpoint, in the cluster `http://rag-tool-mcp.xana-pdt.svc.cluster.local:8000/mcp`), the agent searches the documents (RAG), such as machine manuals, during a round, and the System screen's Documents (RAG) pane (`/system#documents`) manages them. The tool runs beside XANA (`rag-tool-microservice/`, Helm chart `helm/charts/rag-tool`); XANA reaches it only through the gateway.

- **Realm:** the manuals belong to a realm, and every call names this deployment's, `KEYCLOAK_REALM`: the realm of the operators' tokens. No request chooses it, so an operator lists, and the agent searches, only their realm's documents. The tool keeps a collection per realm.
- **Keys:** reads (the list, a job, the test search, and the agent's searches) use `RAG_GATEWAY_READ_KEY`, uploads, descriptions and deletions `RAG_GATEWAY_API_KEY`; without a read key the full key reads too. Both come from the rag-tool release's auth Secret and are redacted from logs.
- **In a round:** `retrieve_manuals` (after `observe`) plans queries from the issue, `retrieve_evidence` (after `hypothesize`) from the hypotheses; with several documents the model first chooses the ones that fit the machine and the issue, by their names and descriptions. The passages go to hypothesize, validate and decide, and the decide step's output names the documents and places it relied on (`references`). An unreachable tool, or a realm without documents, never fails a round: the step says why.
- **Models:** the RAG tool's models (embedding, figures and descriptions, reranker) are configured in the tool, apart from the agent's `LLM_*`. The health report's `models` lists them after the agent's, with the roles `rag_embedding`, `rag_vlm` and `rag_reranker` and whether their endpoints list them (`available`, `null` when an endpoint has no model list); a missing embedding or figure model makes the `manuals` check degraded.
- **Uploads:** PDF, Word, PowerPoint, HTML or Markdown, up to 45 MB (the Ingress takes requests up to 64 MB, and the file goes as base64), ingested in the background by the tool's structured pipeline; the same content in the realm again is not ingested twice. Without `RAG_GATEWAY_URL` the routes answer 503 and rounds run without the manuals.

## Local environment

Requirements: Docker with Compose. Run all commands from the repository root.

```bash
docker compose -f backend/compose.yaml up --build
```

This starts:

| Service | Purpose | Host port |
|---|---|---|
| `db` | PostgreSQL with TimescaleDB, holding the databases `memory`, `tsdb` and the broker's | 5432 |
| `broker` | Scorpio NGSI-LD context broker | 9090 |
| `ollama` | Language model server. `ollama-pull` downloads `LLM_MODEL` once (about 5 GB for `llama3.1`). | 11434 |
| `sample-data` | Loads the sample machines, components and sensors, and 24 hours of attribute history ending now. It runs once and keeps later changes. | — |
| `backend` | The backend, reloading on code changes | 8000 |

Data and models are kept in Docker volumes between runs. `docker compose -f backend/compose.yaml down -v` removes them.

**Without a model:** `LLM_PROVIDER=scripted docker compose -f backend/compose.yaml up --build` gives fixed answers and downloads no model: each run asks one question, and proposes a diagnosis once the operator has clarified.

**With a cloud model:** set `LLM_PROVIDER=anthropic` (or `openai`), `LLM_MODEL` and the API key in your shell.

**With OpenVINO Model Server or another OpenAI-compatible server:** set `LLM_PROVIDER=openai`, `OPENAI_BASE_URL` (for OpenVINO Model Server, its `/v3` address), `LLM_MODEL`, and optionally `LLM_PROVIDER_NAME=OpenVINO`. An API key is needed only if the server asks for one.

**With sign-in:** `KEYCLOAK_URL=http://keycloak:8080 KEYCLOAK_PUBLIC_URL=http://localhost:8081 docker compose -f backend/compose.yaml --profile auth up --build`, and open the UI's development server at `http://localhost:5173` (`PUBLIC_URL`'s default in compose; the realm's operator client `xana-operator` also accepts `http://127.0.0.1:5175`, the backend end-to-end tests' UI, and `http://localhost:8000`). *Sign in* leads to Keycloak's page; sign in there as `operator` with password `operator` (`Factory-Admin`), or as `reader` with password `reader` (`Factory-Reader` only), also at once in two browsers. The local Keycloak serves plain http only, which `KEYCLOAK_ALLOW_HTTP=true` allows (for local use; the backend warns at every start, and without it doesn't start, naming `KEYCLOAK_URL` and `KEYCLOAK_ALLOW_HTTP`). The realm in `keycloak/` is for development only; its `xana-events` service account holds `Factory-Reader` and `Subscriber` on `scorpio`, as the platform's `xana`, so with `KEYCLOAK_SERVICE_CLIENT_ID=xana-events` and `KEYCLOAK_SERVICE_CLIENT_SECRET=local-development-only-secret` live updates and machine events run with nobody signed in. For [user management](#user-management), set `KEYCLOAK_USER_ADMIN_CLIENT_ID=xana-user-admin` and `KEYCLOAK_USER_ADMIN_CLIENT_SECRET=local-development-only-user-admin-secret`, and sign in as `tenant-admin` with password `tenant-admin`, a tenant superuser without data rights. The realm's `xana-user-admin` service account holds only `realm-management` `manage-users`, as the platform's, and the realm has the realm roles `Tenant-Admin` and `kms-admin` and a client `fuseki` with `Factory-Admin` and `Factory-Reader`, as the platform.

**With the explorer's history and time-shift:** add `--profile history`, which starts PostgREST (v12, as on the platform) on the sample history. An existing database gains the platform's columns when the sample data loads. To refuse requests without a token, as the platform does, set `XANA_PGREST_ANON_ROLE=` and use the `auth` profile too, with `KEYCLOAK_URL=http://keycloak:8080`.

**With live updates:** add `--profile live`, which starts EMQX (5.8, as on the platform). Here it takes any client; the platform checks a token and a role. See [Data Explorer](#data-explorer). `--profile platform-mqtt` starts another EMQX that checks like the platform, for tests: it needs the `auth` profile, and `emqx/mqtt_auth.py` has the rules.

**With value hints:** add `--profile ontology`, which starts Fuseki and loads sample shapes and knowledge from `sample_data/ontology/`.

**With a dataspace:** run one by its own instructions, and set `GATEWAY_URL`, `GATEWAY_KEYCLOAK_URL`, `GATEWAY_CLIENT_ID` and `SETTINGS_ENCRYPTION_KEY`.

**With the IFRIC registry:** add `--profile ifric`, which starts a stub of the routes the backend uses, with `IFRIC_URL=http://ifric:4007` and `FACTORY_ID=urn:ngsi-ld:Factory:plant-north`. To use the real one, run it from its own repository, on the dataspace's realm.

**With machine events:** set `EVENT_WEBHOOK_SECRET` to any value, `CALLBACK_BASE_URL=http://backend:8000`, and for alerts `XANA_EVENTS_URL=http://backend:8000/events/alert`. With sign-in, the realm has a client for it: `KEYCLOAK_SERVICE_CLIENT_ID=xana-events`, `KEYCLOAK_SERVICE_CLIENT_SECRET=local-development-only-secret`.

**With a dataspace, for tests:** add `--profile dataspace` (and `ifric`), which starts a stub of the dataspace gateway and its identity provider (`sample_data/dataspace_stub.py`). It keeps one factory owner's side of the conversations by the dataspace message protocol and refuses what the protocol refuses; the machine builder is whoever calls `POST /_stub/deliver` (performative, text, outcome, in_reply_to), and `GET /_stub/sent` lists what the backend sent. Start the backend with `GATEWAY_URL=http://dataspace:8091 GATEWAY_KEYCLOAK_URL=http://dataspace:8091/auth GATEWAY_CLIENT_ID=urn:ifric:sample-factory-owner GATEWAY_CLIENT_SECRET=local-development-only-dataspace-secret IFRIC_URL=http://ifric:4007`, a `SETTINGS_ENCRYPTION_KEY` and, for quick replies, `INBOX_POLL_INTERVAL_S=1`. The frontend's `e2e/backend/dataspace.spec.js` runs on it with `XANA_E2E_DATASPACE_URL=http://127.0.0.1:8091`. Not for any other use.

**With alerts:** add `--profile alerts`, which starts Alerta (9.0.4, as on the platform, with its severities) and sends sample alerts in the form the platform's rules give them. The key is `local-development-only-key` unless `ALERTA_API_KEY` is set. Without the profile, the Alerts screen says that Alerta is unavailable, and runs show that source as unavailable.

**Ports in use:** if a host port is taken, set `XANA_DB_PORT`, `XANA_BROKER_PORT`, `XANA_OLLAMA_PORT`, `XANA_KEYCLOAK_PORT`, `XANA_PGREST_PORT`, `XANA_MQTT_PORT`, `XANA_MQTT_MGMT_PORT`, `XANA_MQTT_PLATFORM_PORT`, `XANA_FUSEKI_PORT`, `XANA_ALERTA_PORT` or `XANA_BACKEND_PORT`.

The local environment is for development only. The database trusts local connections, and every port is bound to `127.0.0.1`.

Check it:

```bash
curl 'http://localhost:8000/api/diagnostics?fresh=true'
```

The memory, time-series store, context broker and language model checks should be `ok`. A service with a default address that isn't running, such as Alerta without its profile, shows as `error`, and overall as `degraded`: a report can't tell one not installed from one that stopped. Each check has its `probe` address and a `hint`. A `401` or `403` is a failure, and an empty ontology dataset `degraded`. While the model is still downloading, the language model check is `degraded`.

**With the UI:** in `frontend/`, run `npm run dev`. The development server forwards `/api` and `/ws` to `XANA_BACKEND_URL` (default `http://localhost:8000`).

## API

Fields are snake_case. A refused request answers `{"error": {"kind", "message"}}`: `not_found` (404), `conflict` (409, the run's status does not allow the operation), `invalid` (422), `unauthorized` (401: no valid session, or a role the platform's service refused; 403: a signed-in operator without the role the route's class needs, naming the roles that may), `forbidden` (403: a change without `X-XANA-Request: 1`) or `unavailable` (503 when the memory database cannot be reached, 502 for a service behind the backend such as the context broker or PostgREST).

| Endpoint | Method | Purpose |
|---|---|---|
| `/api/diagnostics` | GET `?fresh=true` | The health of every connection: `{overall, checked_at, checks: [{id, label, status, latency_ms, detail, probe, hint}], models}` |
| `/api/config` | GET | Service addresses, read-only, with passwords masked: `[{key, label, value, deployment_value, changed, editable}]`. They are set at deployment, and no route takes an address from a browser |
| `/api/auth/config` | GET | `{enabled, provider}`: whether sign-in is on |
| `/api/auth/login` | GET `?return_to` | Starts a sign-in: 302 to Keycloak's sign-in page (authorization code flow with PKCE, client `KEYCLOAK_OPERATOR_CLIENT_ID`), setting the sign-in cookie. `return_to` is a path of this site to return to, else `/`. `conflict` if sign-in is off ([Sign-in](#sign-in)) |
| `/api/auth/callback` | GET `?code&state` or `?error&state` | Keycloak's return: checks the sign-in, starts the session and sets the session cookie, ending this browser's earlier session, then 302 to `return_to`. A failed sign-in goes to `/?signin_error=` `denied`, `state`, `unavailable`, `busy` or `failed`. `conflict` if sign-in is off |
| `/api/auth/status` | GET | The caller's own session: `{valid, user, factory_id, company_id, token_expires_in_s, session_idle_expires_in_s, session_expires_in_s, may_read_data, read_role, may_write_data, write_role, may_manage_users, manage_users_role, ended}`; not valid without a session cookie. `may_manage_users` is true only for the realm role `TENANT_ADMIN_ROLE`. `session_idle_expires_in_s` and `session_expires_in_s` say when the session's limits are reached ([Sign-in](#sign-in)); `ended` is `{reason: "session_idle" or "session_expired", after_s}` when the cookie's session ended by one of them, else null. Asking is no activity |
| `/api/auth/logout` | POST | Ends the caller's session only, at Keycloak too, and clears the cookie; `{end_session_url}`, Keycloak's end-session page for the browser to go to (null with sign-in off), with `Cache-Control: no-store` |
| `/api/agent/run` | POST `{machine_id, issue}` | Start a run; answers 202 `{run_id}` before the first step. `machine_id` may be a short name such as `laser-cutter-01` |
| `/api/agent/runs` | GET | Runs that are not archived, newest first. Each has `source`: `operator`, `ngsi` or `alert` |
| `/api/agent/status/{run_id}` | GET | The run with `data`, `steps`, `escalation`, `outbox` and `reopenable` |
| `/api/agent/clarify/{run_id}` | POST `{text, files}` | Answer the agent's question (`awaiting_input`); starts a new round |
| `/api/agent/confirm-resolution/{run_id}` | POST `{confirmed, text, files}` | Confirm (logs the incident) or reject with a reason (new round) in `awaiting_confirmation` |
| `/api/agent/stop/{run_id}` | POST `{reason?}` | Stop an open run, cancelling a round in progress |
| `/api/agent/archive/{run_id}` | POST | Move a finished run to the history; 204 |
| `/api/agent/escalate-preflight/{run_id}` | GET | Whether a support request is possible, why not, the recipient, tier and data that would be sent. Sends nothing |
| `/api/agent/escalate/{run_id}` | POST | Send the support request ([Escalation](#escalation)) |
| `/api/agent/conversation-act/{run_id}` | POST `{act, text, outcome?, in_reply_to?}` | An act of the operator in the conversation ([Conversation with the machine builder](#conversation-with-the-machine-builder)) |
| `/api/agent/ask/{run_id}` | POST `{message}` | A question to the incident agent: `{reply, show_messages}`; nothing is sent |
| `/api/agent/record-close/{run_id}` | POST `{outcome, reason}` | Record the machine builder's close communicated elsewhere; nothing is sent |
| `/api/agent/reopen/{run_id}` | POST | Go on with a run's conversation; `conflict` without one, or after `escalated` or `superseded` |
| `/api/incidents` | GET `?machine_id&status=a,b&from&to` | History, newest first; `from` and `to` are inclusive dates (UTC) |
| `/api/incidents/{id}` | GET | A history record with decision, resolution and the full trace |
| `/api/incidents/{id}/reopen` | POST | Start a new run with the incident's machine and issue; 202 `{run_id}` |
| `/api/ngsi/types`, `attributes`, `stats` | GET | The broker's types and attributes, and the count per type |
| `/api/ngsi/entities` | GET `?type&id&id_pattern&q&limit` | Query. `limit` is 1 to 1000, default 100 |
| `/api/ngsi/entities/{id}` | GET, DELETE | One entity |
| `/api/ngsi/referenced-by` | GET `?entity_id` | The entities that refer to it: `[{id, type, name?, references: [{path, datasetId?}]}]`. `X-Results-Limited` says when not all entities were searched |
| `/api/ngsi/entities/{id}/attrs` | PATCH, POST, DELETE `?name&sub_attribute` | Merge into attributes, add attributes, delete an attribute or sub-attribute; 204 |
| `/api/ngsi/import` | POST `[entity]` | Create or merge; one `{id, result, reason}` per entry. 207 if any failed |
| `/api/ngsi/import/fetch` | POST `{url}` | A document from a public address; `{url, document}` |
| `/api/ngsi/count-by-types` | POST `{types}` | `{types: [{type, count}], total}`: what a deletion of the types would delete; read before the operator confirms one |
| `/api/ngsi/delete-by-types` | POST `{types, expected?}` | `[{type, count, expected?}]`; `expected` is the count per type the operator confirmed. Every call is recorded: a `bulk_deletion {json}` log line and a row of `bulk_deletions` in the memory database |
| `/api/ngsi/deletions` | GET | `{deletions: [{at, requestedBy, types: [{type, expected, count}], total, outcome, message}], detail}`, the latest 50, newest first |
| `/api/ngsi/history` | GET `?entity_id&attribute&from&to&dataset_id` | `[{at, value}]`, oldest first, the newest 5000 |
| `/api/ngsi/attr-status` | GET `?entity_id` | The latest recorded state per attribute: `{name: {deleted, observedAt}}` |
| `/api/ngsi/timeshift/types` | GET `?at` | Types at a past moment |
| `/api/ngsi/timeshift/entities` | GET `?at&type&id&id_pattern&q&limit` | Entities as they were at a past moment |
| `/api/ngsi/ws` | WebSocket `?type&ids=a,b` | Changes as they happen: `{type: "update", entity_id, entity_type, attributes}`, with the whole entity's attributes as the broker notifies them, and `keepalive` every 20 s while quiet. A client that falls behind is closed with code 1013, and one that stops reading is reset after 10 s. A page from another origin is refused (4403) before the handshake, unless `WS_ALLOWED_ORIGINS` lists it; with sign-in on only `PUBLIC_URL`'s origin or a listed one passes, and a missing `Origin` is refused. With sign-in on: no session, 4401; no read role, 4403 with the roles in the close reason; the session ending, 4401 |
| `/api/shacl/hints` | GET `?entity_type&attribute` | `{hint_type, values, minimum, maximum, minimum_exclusive, maximum_exclusive, datatype, detail}`. Always answers: `none` with a reason when Fuseki can't |
| `/api/alerta/alerts` | GET `?status=a,b&severity&environment&service&text&sort&page&page_size` | `{alerts, total, bySeverity, page, pageSize}`. Default: open and acknowledged, most severe and newest first |
| `/api/alerta/alerts/count` | GET `?status=a,b` | `{total, bySeverity}` |
| `/api/alerta/alert/{id}` | GET | An alert with its `history` |
| `/api/alerta/alert/{id}/action` | PUT `{action, text}` | `ack`, `unack`, `shelve`, `unshelve`, `close` or `open`; answers the updated alert |
| `/api/alerta/environments`, `services` | GET | Names |
| `/api/alerta/config` | GET | `{refresh_interval_s}` |
| `/api/ngsi/subscription-health` | GET | `{status, state, detail, expires_at, delivery}` of live updates |
| `/api/users` | GET `?first&max&search` | [User management](#user-management): `{configured, reason, roleSets: [{id, name, roles: [{client, role, label}]}], users: [{id, username, firstName, lastName, email, enabled, passwordChangePending, tenantAdmin, roleSets: {<set id>: {state, missing}}}], first, max, total, more}`. `max` is 1 to 100, default 25; `state` is `held`, `partial` or `none`, `missing` the labels of the roles missing; `total` and the pages count no service account. Off: `configured: false` and `reason` |
| `/api/users` | POST `{username, firstName, lastName, email, roleSets}` | Creates an enabled user; 201 `{user, temporaryPassword}`; the user sets a new password at the first sign-in. All four fields are required; `roleSets` are ids: `factory-admin`, `factory-reader`, `kms-deployer` |
| `/api/users/{id}/roles` | PUT `{roleSets}` | Makes the user hold exactly these role sets; other roles stay. `{user}` |
| `/api/users/{id}/disable`, `/enable` | POST | Disables (ending the user's sessions) or enables; `{user}` |
| `/api/users/{id}/reset-password` | POST | A new temporary password, ending the user's sessions; `{user, temporaryPassword}` |
| `/api/users/{id}` | DELETE `{confirm}` | Deletes the user when `confirm` is its username; 204 |
| `/api/users/actions` | GET | `{actions: [{at, operatorId, operatorUsername, action, targetId, targetUsername, setsBefore, setsAfter, outcome, message}], detail}`, the latest 50, newest first |
| `/api/manuals` | GET | [Documents (RAG)](#documents-rag) of the realm: `[{name, status, uploaded_at, chunks, description, error, job_id, progress, stage, stage_since, processed, total}]`; `status` is `queued`, `processing`, `done` or `failed`; while processing `progress` 0–1 and `stage` (`queued`, `downloading_models`, `parsing`, `chunking`, `embedding` with `processed` of `total`, `describing`) since `stage_since` |
| `/api/manuals` | POST `{name, data_url}` | Starts the ingestion of a document; 202 `{job_id, name, status}`; `done` when the same content is in the realm already, 409 while it is being ingested |
| `/api/manuals/jobs/{job_id}` | GET | `{job_id, name, status, progress, error, chunks}` |
| `/api/manuals/{name}/description` | PUT `{description}` | What the document covers; the agent chooses its documents by it. 204 |
| `/api/manuals/{name}` | DELETE | Removes the document; 204 |
| `/api/manuals/search` | POST `{text, limit}` | The passages the agent would find, best first: `[{document, location, text, score}]`. Reads only |
| `/events/ngsi` | POST | A notification of the context broker. Needs the webhook secret. 202 `{accepted, ignored}`; `unauthorized`, `invalid`, or 503 with the queue full |
| `/events/alert` | POST | An Alerta alert or `{machine_id, issue}`. As above |
| `/ws/run/{run_id}` | WebSocket | `snapshot` first, then `step` and `status` events; `keepalive` every 20 s while quiet; `error` and close code 4404 for an unknown or archived run; a page of another origin is refused (4403), as for `/api/ngsi/ws`; with sign-in on, refused without a session (4401) and without a read role (4403) |

- **Attachments:** `files` items are `{name, type, size, data_url}`: images, PDF or plain text, at most 5 files of 10 MB each. Only the name, type and size are kept.
- **Persistence:** every change is stored before the stream reports it. After a restart, open runs are listed again; a round that was in progress runs again from its start.
- **Archiving:** always an operator's act: a finished run stays listed until then, also after a restart.
- **Concurrency:** at most `MAX_CONCURRENT_ROUNDS` rounds run at once; others wait in status `running`.
- **Automatic archive:** a finished run (`completed`, `failed`, `stopped`, `mb_closed`) with no change for `AUTO_ARCHIVE_AFTER_S` seconds (3600 by default) is archived as an operator archive would, checked every minute. A run whose close hasn't reached the machine builder, or one waiting for anyone, stays. `0` turns it off. The time counts from the run's last stored change, so a restart doesn't reset it.

## Configuration

All settings come from environment variables, or from `backend/.env` when the backend runs outside Docker. [`.env.example`](.env.example) lists every variable with its meaning and default.
- An invalid value stops the backend with a message naming the variable.
- Secrets are never shown: they are not in responses, logs or error messages, and connection URLs are shown with the password masked.

## Development

Runtime dependencies are in `pyproject.toml`. Signed tokens are verified with **PyJWT** (MIT licence), with its `crypto` extra, which uses the **cryptography** package the backend already depends on (Apache-2.0 or BSD-3-Clause) for its encrypted settings and the sign-in cookie.

```bash
cd backend
python3.12 -m venv .venv
.venv/bin/pip install -e "./agent[anthropic,openai]" -e ".[dev]"
.venv/bin/python -m app            # needs the dependencies, e.g. the local environment's db, broker and ollama
```

## Sign-in

Sign-in is on when `KEYCLOAK_URL` is set. Operators sign in on Keycloak's own page, with the OIDC authorization code flow and PKCE (S256), through a confidential client of XANA's own; XANA never sees a password. Keycloak's page takes the password, locks out after repeated failures and runs required actions, such as a new password at the first sign-in. Each operator then has a session of their own: the backend keeps their tokens in memory and fresh (see *Refresh* below). The browser holds only the session cookie, a random 256-bit identifier (`secrets.token_urlsafe(32)`); no token, name or role. Its name and `Secure` follow `PUBLIC_URL`'s scheme, never a forwarded header: `__Host-xana_session` (HttpOnly, SameSite=Strict, Secure, Path=/, no Domain) when `PUBLIC_URL` is https, `xana_session` without Secure when it is http; the backend reads only the name of its own scheme. At most 5 sessions per operator (`sub`): a sixth sign-in ends that operator's own least recently used session, at Keycloak too. At most 200 in all: a sign-in that would add one more is refused (`/?signin_error=busy`), and nobody else's session ends for it; the log says the limit was reached, naming nobody. Signing in again in the same browser ends its earlier session. `GET /api/auth/status` gives the caller's own user and rights.

- **The flow:** the UI's *Sign in* navigates to `GET /api/auth/login?return_to=<the screen>`. The backend keeps nothing: the pending sign-in (`state`, `nonce`, the PKCE verifier, the checked `return_to`, the browser's current session and the time) goes into the sign-in cookie, encrypted and authenticated (Fernet, from `cryptography`) with a key the backend makes at start and keeps in memory only. The cookie is `__Secure-xana_signin` (HttpOnly, SameSite=Lax, Path=/api/auth, 10 minutes, Secure) when `PUBLIC_URL` is https, else `xana_signin`. The browser goes to Keycloak's authorization endpoint at `KEYCLOAK_PUBLIC_URL` with `scope=openid`, the challenge and the return address `PUBLIC_URL/api/auth/callback`; `return_to` never leaves the cookie. At the return the checks run in a fixed order: the cookie must decode with this process's key and be at most 10 minutes old, `state` must match (compared in constant time), and a pending sign-in that completed already is refused (the last 1000 completed are remembered until they expire); only then an `error` ends the sign-in (`denied` for `access_denied`, else `failed`, also when a `code` came along), a missing `code` is `failed`, and at most 8 code exchanges run at once (more end on `unavailable`). The code is exchanged with the verifier and the client's secret at `KEYCLOAK_URL`, the tokens are verified (*Verified tokens* below), the session starts as before, and the browser goes to `return_to`: a path of this site only, checked at the start and again at the return, as given and fully percent-decoded (it must start with exactly one `/`, hold no backslash, tab, newline or other control character, no scheme or host, and be at most 1024 characters), else `/`. Neither a code, a verifier, a token nor the secret is in a response, redirect or log line; Keycloak's `error_description` is never shown.
- **Failed sign-ins** return to `/?signin_error=<kind>`: `denied` (Keycloak refused, such as a user who cancelled), `state` (no, an altered, an expired, a used or a different pending sign-in: the sign-in took over 10 minutes, was started in another window, or before a restart), `unavailable` (Keycloak or its keys can't be reached, it answers 5xx, its certificate doesn't verify, or 8 sign-ins are being completed already), `busy` (all 200 sessions are taken) or `failed` (anything else, such as a refused code, a wrong client secret or a token that fails its checks). The UI shows a message per kind and removes the parameter. A failed sign-in keeps the browser's earlier session.
- **Signing out** (`POST /api/auth/logout`) ends only the caller's session, at the backend and at Keycloak (with the refresh token), clears the cookie and answers `{end_session_url}` with `Cache-Control: no-store`: Keycloak's end-session endpoint with `id_token_hint`, `post_logout_redirect_uri=PUBLIC_URL/` and `client_id`. The UI goes there with `location.replace`, keeping the address nowhere, so Keycloak's own session in the browser ends too, and comes back to the start, where the sign-in screen says "You signed out.". With a valid `id_token_hint` Keycloak asks no confirmation. The ID token holds personal data (name, username, e-mail): it reaches the UI's JavaScript only in this answer, and the backend drops it with the session.
- **The settings:**
  - `KEYCLOAK_OPERATOR_CLIENT_ID` (default `xana-operator`) and `KEYCLOAK_OPERATOR_CLIENT_SECRET`, required with `KEYCLOAK_URL`. On the platform DigitalTwin creates the client and keeps its secret in the Secret `keycloak-client-secret-xana-operator` (key `CLIENT_SECRET`). The client needs: confidential, standard flow only (no direct access grants, no implicit flow), PKCE `S256`, the redirect URI `PUBLIC_URL/api/auth/callback` and the post-logout redirect URI `PUBLIC_URL/`, the claim mappers of `KEYCLOAK_CLIENT_ID` (the platform's roles, `ifric_company_id`, `ifric_factory_id`, the audiences its services check), and no `offline_access` scope.
  - `PUBLIC_URL`, XANA as browsers reach it (for example `https://xana.example.org`), required with `KEYCLOAK_URL`.
  - `KEYCLOAK_PUBLIC_URL`, Keycloak as browsers reach it, when the backend reaches it under another address (locally: `KEYCLOAK_URL=http://keycloak:8080`, which only the containers resolve, and `KEYCLOAK_PUBLIC_URL=http://localhost:8081`). Empty: `KEYCLOAK_URL`.
  - `KEYCLOAK_CLIENT_ID` (default `scorpio`) stays: nobody signs in through it any more, but it is the platform's client whose roles (`Factory-Admin`, `Factory-Reader`) the backend reads from the token and user management assigns.
  - `KEYCLOAK_URL` and `KEYCLOAK_PUBLIC_URL` must be https addresses, or the backend doesn't start, naming the setting; certificates are always verified, with no setting to skip it. `KEYCLOAK_ALLOW_HTTP=true` allows plain http, for local environments only (the compose `auth` profile): the client secret, codes and tokens then cross the network unencrypted, and the backend warns at every start. It also warns at every start when `PUBLIC_URL` is http with sign-in on (the session cookie and the sign-in code are then not encrypted on their way), but starts: the chart is the gate for installations (`allowHttp`).
- **Verified tokens:** every token whose claims the backend reads, the operator's ID and access tokens at the sign-in and after every refresh, and the service client's token, is verified first, with PyJWT against the realm's published keys (`KEYCLOAK_URL/realms/<realm>/protocol/openid-connect/certs`). The header's `alg` must be exactly `RS256`, checked before any key is looked up, so `none`, `HS256` signed with the public key and any other algorithm are refused; the key is the published RSA signing key the header's `kid` names; `exp`, `nbf` and `iat` hold with 30 seconds' leeway; `iss` is `KEYCLOAK_URL` or `KEYCLOAK_PUBLIC_URL` followed by `/realms/<realm>` (a refusal names the issuer it got). The ID token needs `typ` `ID`, the operator client in `aud` and as `azp`, and at the sign-in the `nonce`; an access token needs `typ` `Bearer` and the client that obtained it as `azp` (its `aud` lists the clients whose roles it carries). The keys are cached (`app/tokens.py`): fetched at the first need, again for an unknown `kid` at most once per 60 seconds, and after an hour; a failed fetch keeps the known keys; with none known a sign-in ends on `unavailable`. A token that fails is never used: the sign-in ends on `failed`, a session ends at once, and the service identity counts as having no token. Over plain http (`KEYCLOAK_ALLOW_HTTP`) the keys come over the same connection, so a party that can tamper with it at a key fetch could still swap them; the fetch schedule bounds those moments.
- **Refresh:** 60 seconds before the access token expires the backend refreshes it at the operator client and stores the new access, refresh and ID tokens once verified (always the new refresh token: Keycloak rotates it). A refusal (`invalid_grant`, which Keycloak gives when its session ended, the user was disabled or an administrator ended the session; 401; `invalid_client`; any other 4xx) or a new token that fails its checks ends that session at once. A transport error or a 5xx is tried again every 12 seconds while the current access token is still valid, and ends the session when it runs out. Other sessions are never affected. So a sign-out in Keycloak, a disabled user or a session ended by an administrator reaches XANA within one access-token lifetime (the realm's `accessTokenLifespan`, 300 seconds on the platform), the time the platform's own services accept the token anyway. Back-channel logout, which would end it at once, is a follow-up.
- **The request header:** every request other than GET, HEAD and OPTIONS, the sign-out included, needs `X-XANA-Request: 1`, which the UI sends; without it the answer is 403 `forbidden` and nothing changes. A page of another origin can't send it without a CORS preflight, which the backend never grants: it has no CORS middleware, and no answer carries an `Access-Control-Allow-*` header (a test fails if one is added). SameSite=Strict alone wouldn't cover a page on a sibling subdomain. GET and HEAD routes change nothing (the one exception: reading the KMS area records the outcome of a deployer Job that has already ended). The sign-in is a pair of navigations, without the header; `state`, bound to the browser by the sign-in cookie, protects it instead.
- **The streams' origin:** both WebSockets, `/api/ngsi/ws` and `/ws/run/{id}`, check the page's `Origin` before the handshake is accepted. With sign-in on it must be exactly `PUBLIC_URL`'s origin or one listed in `WS_ALLOWED_ORIGINS`; a missing `Origin` is refused, and the `Host` header decides nothing. With sign-in off both keep the live stream's earlier rule (the `Host` header or the list; a client without `Origin` passes). A refused handshake is closed with 4403 and gets no message.
- **Limits on a session's life:** without `offline_access` the refresh tokens are bound to Keycloak's SSO session, so the realm's `ssoSessionIdleTimeout` and `ssoSessionMaxLifespan` (8 and 24 hours on the platform) end a session: the next refresh fails and the session ends as after failed refreshes. The backend also enforces `SESSION_IDLE_TIMEOUT_S` (default 28800, 8 hours) and `SESSION_MAX_LIFESPAN_S` (default 86400, 24 hours) itself, as a second line, as it refreshes each session in the background, which Keycloak counts as activity. Activity is a request that needs a session, and the opening of a WebSocket; `GET /api/auth/status` isn't (the UI asks every minute, so an open tab would otherwise never time out), nor is the refresh. A session past a limit ends as a sign-out does, at Keycloak too, also without a request: the refresh stops at the limit instead of refreshing, and the live stream closes with 4401. The next request with its cookie gets 401 `unauthorized` with `details: {reason: "session_idle"` or `"session_expired", after_s}`, a message such as "Your session ended after 8 hours without activity. Sign in again.", and clears the cookie; any other cookie that names no valid session is cleared the same way. Both settings must be positive, and idle must not exceed the maximum, or the backend doesn't start. An operator who only watches live updates is signed out after the idle limit too, since an open live stream is no activity, only its opening. The limits apply to every operator of an installation: a control-room screen uses its own account on a XANA installation of its own with longer limits.
- **Restarts:** sessions and tokens live in this process's memory only, and the pending sign-ins' key too. After a restart every cookie is refused with 401, a sign-in started before it ends on `state`, and the UI shows the sign-in screen; Keycloak's session usually still lives, so *Sign in* returns to the screen without asking for the password. One backend process only: more replicas would need a shared store.
- **From a script:** there is no password sign-in, and the API takes only the session cookie. A script signs in as a browser does: follow the redirect of `/api/auth/login`, post Keycloak's sign-in form, and call `/api/auth/callback` with what Keycloak returns, keeping both cookies. `tests/keycloak_flow.py` (Python, httpx) and `frontend/scripts/sign-in.mjs` (Node) do that; the backend's address must then be `PUBLIC_URL`, or the script calls the backend's callback itself, as both do. Anything that needs only the platform's data calls the platform's services with a token of its own, not XANA.
- **The service client** (`KEYCLOAK_SERVICE_CLIENT_ID`, `KEYCLOAK_SERVICE_CLIENT_SECRET`) is the only identity of the machine watch, triggered runs and live updates. See [Machine events](#machine-events) and [Data Explorer](#data-explorer).

**Upgrading from the password sign-in:** create the client (on the platform DigitalTwin's `keycloak-xana-user-management` does, with its Secret), set `KEYCLOAK_OPERATOR_CLIENT_SECRET` and `PUBLIC_URL` (the chart reads the secret and derives the address from the Ingress). `POST /api/auth/connect` is gone; sessions of the old backend end at the restart, as every restart ends them.

To check sign-in in a browser, run `XANA_E2E_SIGNIN=1 XANA_E2E_BACKEND=1 npx playwright test signin sessions` in `frontend/`, with the local environment started with the `auth` profile and the backend's `PUBLIC_URL=http://127.0.0.1:5175` (the tests' UI): the tests sign in on Keycloak's page, `sessions` as `operator` and `reader` at once. `XANA_E2E_KEYCLOAK_URL` is Keycloak as the test machine reaches it (default `http://localhost:8081`). Its restart needs `XANA_E2E_BACKEND_RESTART`, a command that restarts the backend and returns once it answers, and its live updates with nobody signed in the `live` profile, `KEYCLOAK_SERVICE_CLIENT_ID=xana-events` and `XANA_E2E_BROKER_URL`, the context broker's own address (for example `http://localhost:9090`).

**The requesting operator and each route's class, a contract for routes:** with sign-in on, every route under `/api` and both WebSockets (`/api/ngsi/ws`, `/ws/run/{id}`) declare exactly one class as a dependency (`app/api/operator.py`), and `tests/test_route_classes.py` enumerates the app's routes and fails for a route without exactly one, for a class other than the table's, and for a GET or HEAD route of class `write`, `admin` or `KMS`. The classes:

- `OPEN` (no session): `GET /api/auth/config`, `/status`, `/login`, `/callback`. `SESSION` (any valid session): `POST /api/auth/logout`.
- `READ` (`Factory-Admin` or `Factory-Reader`, on `KEYCLOAK_CLIENT_ID` or in the realm): every other read (the service settings, the health report, the explorer's reads and its stream, runs and the run stream, incidents, alerts, the dataspace connection, the registry, stream processing, value hints), and a diagnosis: starting a run, answering its question, asking the incident agent, fetching new messages and starting a run from an incident. A run reads with that operator's token, so a reader reads nothing they couldn't read on the platform.
- `WRITE` (`Factory-Admin`): the explorer's changes; a run's decisions (confirming or rejecting a resolution, stopping, archiving, reopening, escalating, acting in the conversation, approving a data request, answering a recommendation, recording a close); alert actions; connecting and disconnecting the dataspace, and requesting, deciding and setting capabilities and their policy.
- `ADMIN` (`Factory-Admin` on `KEYCLOAK_CLIENT_ID`): adding and removing an allowed context. The contexts' risks are a GET and so of class `READ`, and the route itself still answers them to that role only.
- `MANUALS` (`Factory-Admin`, or the realm role `TENANT_ADMIN_ROLE`): uploading, describing and deleting manuals. `MANUALS_READ` (`Factory-Admin` or `Factory-Reader`, or the realm role `TENANT_ADMIN_ROLE`): listing them, an ingestion's progress, and the test search.
- `KMS` (`KMS_ADMIN_ROLE` or `KMS_IMPORT_ROLE`; the KMS area checks which one an action needs): uploading, removing and acting on packages. `KMS_READ` (a read role, or `KMS_ADMIN_ROLE`): `GET /api/kms` and an action's progress, the one GET with an effect: it records the outcome of a deployer Job that has already ended, the same whoever reads.

Each class resolves the session cookie, refuses a request without a valid session with 401 `unauthorized` (a WebSocket is closed with 4401 before it is accepted), a change without `X-XANA-Request: 1` with 403 `forbidden`, and an operator without the class's role with 403 `unauthorized` naming the roles that may (a WebSocket: 4403, the reason naming them), all before the route does anything; then it makes the operator the current one for the rest of the request. With sign-in off no class checks anything. `/events/*`, `/internal/kms/*` and `/healthz` keep their own checks. A route that needs to know who asks declares a parameter `operator: Operator` (from `app.api.operator`), after its class: an `OperatorSession` with `subject`, `username`, `realm_roles()`, `client_roles()` (on `KEYCLOAK_CLIENT_ID`) and `token()`, or `None` with sign-in off. Nothing else is needed for the platform's token: the token callables of the broker, history, ontology, health, KMS and agent read the current operator's (`app.auth.current_operator()`), so every call a request makes carries its operator's token, and code outside a request (startup, the machine watch, live updates, triggered runs) has none. A round of a run carries the token of the operator whose request started it while their session lasts (`app.auth.acting_as`). Never take an operator's identity from anything the caller sends other than the cookie.

**The audit record:** every request under `/api` with a method other than GET, HEAD or OPTIONS (refusals included), every sign-in (completed, or refused with its kind), sign-out and session end (by a limit, a refused refresh, the limit per operator, a new sign-in in the same browser), and the start and end of every run round write one line on the logger `xana.audit`, at INFO whatever `LOG_LEVEL` says, through the backend's redacting handler: `audit ` followed by one JSON object with `time` (UTC), `event` (`request`, `sign_in`, `sign_out`, `session_end`, `round`), `sub` and `username` of the operator (empty without a session; `service` for the rounds of runs that machine events and alerts started), and where they apply `method`, `route` (the route's path template, such as `/api/agent/confirm-resolution/{run_id}`), `run_id`, `status` (the HTTP status) or `outcome` (the round's end state, the refusal's kind, why a session ended). Never a token, code, cookie, session identifier, query, body, or another path parameter's value. The platform's log collection keeps it; there is no audit table.

**Access logs:** the backend's access log (uvicorn's `uvicorn.access`, through the backend's logging) drops the query of every request under `/api/auth/`, keeping method, path and status: the return from Keycloak carries the code, `state` and the error description there. The UI's nginx logs `/api/auth/` with the path only (`$uri`). The platform's Ingress controller may still log the callback's query: see the helm README.

**Current limits:**

- Serve XANA and Keycloak over TLS: the cookies, the sign-in code and Keycloak's page cross the network. Plain http needs `KEYCLOAK_ALLOW_HTTP=true` (Keycloak) and, in the chart, `allowHttp` (XANA too), and is for local environments only.
- A sign-out in Keycloak reaches XANA at the next refresh, within one access-token lifetime (300 seconds on the platform); back-channel logout is a follow-up.
- A round of a run whose operator's session has ended (sign-out, failed refreshes or a restart) carries no token. A broker that requires one refuses it, and the run shows the source as unavailable; another operator can continue the run.
- All operators see all runs, incidents and conversations; there is no ownership per operator.

## User management

A **tenant superuser**, an operator with the realm role `TENANT_ADMIN_ROLE` (default `Tenant-Admin`), manages the human users of the platform's realm under `/api/users` (the tenant is the realm). Only the realm role counts, never a client role of that name, and it gives no right on the factory's data. The backend calls Keycloak's admin API as the service account of a confidential client of its own, and on for that only when sign-in is on and both of its settings are set:

- `KEYCLOAK_USER_ADMIN_CLIENT_ID`, `KEYCLOAK_USER_ADMIN_CLIENT_SECRET`: set together, and only with `KEYCLOAK_URL`, or the backend doesn't start. On the platform the client is `xana-user-admin` (IndustryFusion/DigitalTwin#1415); its service account holds only `realm-management` `manage-users`, never `view-realm`, `view-clients` or `realm-admin`. So a role is found among those the user may still be given: a realm role through `GET /users/{id}/role-mappings/realm/available`, a client role through the admin console's search `GET /ui-ext/available-roles/users/{id}?search=<role>`, by client ID and name, mapped to the client's internal id it names. A role not listed is held already when the user's role mappings show it, and missing in the realm otherwise (`conflict`). A new user is created first, as its roles are looked up for it, and deleted again when a role is missing or refused. Its token is kept in memory until 30 seconds before it runs out, and neither it nor the secret is in a response, log line or error.
- `TENANT_ADMIN_ROLE` (default `Tenant-Admin`) and `KEYCLOAK_FUSEKI_CLIENT_ID` (default `fuseki`), the knowledge base's client.

The role sets, the only roles XANA assigns: **Factory-Admin** (`factory-admin`): client role `Factory-Admin` on `KEYCLOAK_CLIENT_ID` and on `KEYCLOAK_FUSEKI_CLIENT_ID`; **Factory-Reader** (`factory-reader`): `Factory-Reader` on both; **KMS deployer** (`kms-deployer`): the realm role `KMS_ADMIN_ROLE`. Anything else is refused as `invalid`, whatever Keycloak would allow. The checks, in their order: the routes' class `superuser`, so no session, 401, and signed in but not a tenant superuser, 403 `unauthorized`, with Keycloak asked nothing and the refusal in the audit log; user management off, `conflict` (`GET /api/users` answers `configured: false` with the reason); an unknown role set, `invalid`; a change by a caller whose token has no `sub`, `conflict`; a service account, `not_found` (they are not listed); a tenant superuser, or the caller by the token's `sub`, `conflict` ("Tenant superusers are managed by the installer."); a user with a role of `realm-management`, such as the installer's realm user, `conflict` ("This user administers the realm and is managed by the installer."). Both count roles held through a group, which the user's own mappings don't show: effective client roles come from the admin console's list `GET /ui-ext/effective-roles/users/{id}`. Keycloak 25 doesn't show there a realm role that was made a composite of `realm-management` roles; 26 does. The list marks all of them `readOnly`. A new user's temporary password is 20 letters and digits from `secrets`, in the answer only; the user sets a new password at the first sign-in ([The first password](#the-first-password)). Every change and every refusal of a superuser's change is recorded as a log line `user_admin {json}` and a row of `user_admin_actions` (migration `012`), with every role granted and removed (`rolesGranted`, `rolesRemoved`, as they read), never with a password or token. Just before a mapping is sent, the backend checks once more that each role belongs to a role set.

**The first tenant superuser** is the platform's user `tenant-admin` (IndustryFusion/DigitalTwin#1415), on new platforms and, through its post-upgrade Job, on running ones. Its one-time password is in the platform's Secret `credential-iff-tenant-admin`, and Keycloak asks for a new one at the first sign-in. A platform set up with an earlier test version may have given `Tenant-Admin` to the installer's realm user, who keeps it. XANA never assigns, changes or removes `Tenant-Admin`; another superuser is made in Keycloak's admin console (*Users* → the user → *Role mapping* → *Assign role* → filter by realm roles → `Tenant-Admin`). Locally it is `tenant-admin`.

**Assigning roles in XANA:** the superuser signs in, opens *Users*, and chooses *New user…* (username, first and last name, e-mail, the role sets) or *Roles…* on a user's row. *Factory-Admin* changes the factory's data, *Factory-Reader* reads it, *KMS deployer* deploys KMS packages; a set held only in part is shown as partial, naming what is missing, and saving the row completes or removes it.

**Assigning them by hand in Keycloak**, for example without XANA: in the realm's admin console, *Users* → the user → *Role mapping* → *Assign role*; for Factory-Admin, filter by clients and pick `Factory-Admin` of `scorpio` (`KEYCLOAK_CLIENT_ID`) **and** of `fuseki` (`KEYCLOAK_FUSEKI_CLIENT_ID`); Factory-Reader likewise with `Factory-Reader`; for KMS deployer, filter by realm roles and pick `kms-admin` (`KMS_ADMIN_ROLE`). Only one of the two clients makes the set partial in XANA. Other roles, such as `Factory-Writer`, are kept by XANA and never shown.

**Roles from a group:** XANA changes a user's own role mappings only. What a user has only through a group, or through a role that contains it, is listed apart (`inherited` per role set), and a change that leaves such a role says so in its answer (`notice`) and in the record: that role is taken away in Keycloak.

**When access ends:** disabling, resetting and deleting a user end their XANA sessions at once, live updates included, and their sessions in Keycloak. If Keycloak fails at the latter, the change stands, and the answer and the record say so. A role taken away is gone with the session's next token, within one access-token lifetime (300 seconds on the platform).

### The first password

A new user, and a user whose password was reset, has a temporary password and Keycloak's required action `UPDATE_PASSWORD`. The superuser hands the temporary password over; the user signs in to XANA with it, on Keycloak's sign-in page, where Keycloak asks for a new password before it returns to XANA. XANA never sees either password after it showed the temporary one. A disabled user is refused on Keycloak's page.

**Rotating the `xana-user-admin` secret:** set a new value for the client `xana-user-admin` as the platform's `helm/README.md` describes, not with *Regenerate*, which Keycloak 25 writes into its admin events in clear; put it into the platform's Secret `keycloak-client-secret-xana-user-admin` (key `CLIENT_SECRET`) and redeploy XANA, which reads it from there (`helm/README.md`). Until then, once the token it holds runs out (at most the realm's token lifetime), user management answers that the user management client may not do this; nothing else is affected. Locally, put the new secret into `KEYCLOAK_USER_ADMIN_CLIENT_SECRET` and restart the backend.

To check it in a browser, run `XANA_E2E_SIGNIN=1 XANA_E2E_BACKEND=1 npx playwright test users` in `frontend/` against the local environment with the `auth` profile and the two settings above (`XANA_E2E_KEYCLOAK_URL` if Keycloak isn't at `http://localhost:8081`): the superuser creates a Factory-Reader, the user signs in with the temporary password on Keycloak's page and sets a new one there, and the superuser changes, disables, enables, resets and deletes the user; a Factory-Admin without `Tenant-Admin` is refused.

## Data Explorer

Routes under `/api/ngsi` reach only `NGSI_URL` and `PGREST_URL`, with the requesting operator's token. No route takes an address. They are for operators: the diagnostic workflow has no path to them, and only reads.

- **Names on platform data:** attributes are full IRIs, and answers keep them. A short name in `q` silently matches nothing unless `NGSI_CONTEXT_URL` names a context that maps it. The same goes for the agent's lookups through `partOf` and `measures`. What the broker can't evaluate in `q` (`~=`, `!~=`, `!attr`, ranges and IRIs with a dot) is evaluated by the backend over up to 5000 entities, and the header `X-Results-Limited: scanned=5000, total=5300` says when there were more. Patterns run on RE2, so look-around and back-references are refused.
- **Contexts:** an imported entity may name only an allowed context, because the broker fetches a context from inside the platform: the ETSI core context, the built-in ones (the IFF contexts on `https://industryfusion.github.io/contexts/` and well-known vocabularies such as schema.org, Smart Data Models, FIWARE's and W3C's, each served by its own host), `NGSI_CONTEXT_URL`, what `NGSI_ALLOWED_CONTEXTS` lists, and those added in the System area (`/api/ngsi/contexts`), kept in the memory database. Only an operator with `Factory-Admin` on the platform's client (`KEYCLOAK_CLIENT_ID`) can add or remove one, or check its risks; others see the list. An entry ending in `/` allows what is below it. A context inside an attribute, or one an object context names, is never allowed.
- **Concurrent edits:** one read-then-write at a time per entity, so two adds of one attribute give one `conflict`. Another writer can still change an attribute in between.
- **History:** PostgREST needs `TIMESCALE_TABLE` and `TIMESCALE_ENTITY_TABLE` in the platform's layout. On the platform, the operator's token must carry the `role` claim, which the `scorpio` client's `pgrest_role` scope adds.
- **Import from a URL:** refuses every internal address, also after a redirect, and connects only to the address it checked. 10 MB and 10 s at most.
- **Live updates:** one subscription of 24 hours in the context broker, with an MQTT endpoint on `MQTT_BROKER_NOTIFY_URL`, on the service identity: with sign-in on it starts as soon as the service client has a token (`waiting_for_identity` until then), with nobody signed in; with sign-in off at startup, without a token. Without a service client under sign-in it is `not_configured` and says which variables to set. Its topic is `notifications/<KEYCLOAK_REALM>/xana-explorer/<instance>`, as the platform's MQTT bridge allows a token only topics below its own realm; a realm that isn't one topic level stops the backend at startup, and a token issued for another realm (the last segment of its issuer) leaves live updates in the state `realm_mismatch`, naming both realms, with nothing subscribed. It is renewed when the service token rotates and an hour before it expires, and deleted only on shutdown (`stopped`), never on an operator's sign-out. If the process dies, it runs out by itself, and the next start removes it.
  - **The stream** `/api/ngsi/ws` needs a session whose operator has `Factory-Admin` or `Factory-Reader`: without a session the handshake is refused (4401); without a read role it sends one `error` message naming the roles and closes with 4403; when the session ends, by sign-out or failed refreshes, that operator's stream closes with 4401 and the others go on.
  - **On the platform,** the service client needs `Factory-Reader` and `Subscriber` on client `scorpio`, or `Factory-Admin`: without a read role EMQX refuses its token, without `Subscriber` the context broker refuses the subscription with 403, and the state says which.
  - **What `ok` means:** connected and subscribed. Scorpio reports nothing about failed MQTT deliveries, so `delivery` says whether a change has arrived yet, and a change made here that doesn't arrive in 15 s gives `delivery_failed`.
  - **The token is in the subscription's address,** as the broker has no other way to take MQTT credentials. It isn't logged or returned here, but anyone who may read subscriptions from the broker can read it until it expires.
- **Roles:** reading needs `Factory-Admin` or `Factory-Reader`, changing (edits, deletions, delete by type, import) `Factory-Admin`, on the platform's client (`KEYCLOAK_CLIENT_ID`) or as realm roles, as the broker checks. The session status says which the operator has, and the backend refuses a change without `Factory-Admin` with 403 before the broker. Without sign-in the broker decides. A role granted or taken in Keycloak takes effect with the next token, after a refresh or a new sign-in.
- **Whose rights:** every check uses the requesting operator's roles: a reader's change is refused while an administrator works in another browser. See [Sign-in](#sign-in).

## Alerts

Routes under `/api/alerta` reach only `ALERTA_URL`, with `ALERTA_API_KEY`. A URL that doesn't end in `/api` stops the backend with a message that says so. A stopped Alerta, or one that refuses the key, gives 502.

- **Search:** the text is matched by the backend, over up to 1000 alerts of the other filters, as Alerta's own query language fails on text like an entity ID. `searchLimited` says when there were more.
- **In a run:** the observe step reads open and acknowledged alerts of the machine and up to 5 related entities, by their full IDs, which is what the platform's rules set as `resource`. They are weighted by age alone (1.0 under an hour, 0.7 under a day, 0.3 under a week, 0.1 older), for the machine and four related entities, and at most 20 go to the hypothesize step. If a read fails, the run continues with the others, and shows the source as unavailable.
- **Actions are for operators.** The workflow's source sends only GET requests. All actions use the configured key, so Alerta can't tell operators apart.

## Ontology

The machine ontology and SHACL shapes are read from Fuseki (`FUSEKI_URL`, `FUSEKI_DATASET`). This is a formal model, not document retrieval, and is not part of the RAG exclusion.

- **Graph names** start with `FUSEKI_GRAPH_BASE`: `<base>/shacl.ttl` and `<base>/knowledge.ttl`. On the platform that is `http://<Fuseki's external host>/<realm>`, which differs from the service's address, so it must be set.
- **Tokens:** the operator's token is sent. Through the platform's ingress, operators need `Factory-Admin` or `Factory-Reader` on client `fuseki`; the service `fuseki:3030` itself doesn't check.
- **For the agent (#29):** `xana_agent.sources.FusekiOntologySource` has `query`, `shapes` and `knowledge`, which only read and give errors as data. `query` first refuses the word `service` anywhere in the text, in any case (Fuseki would call any address in a query, and this parser and Fuseki's don't read every text alike), any `\u` or `&#`, and more than 4000 characters. A query that merely holds the word is refused too. Then it refuses updates and what can't be parsed.
- **Query input:** entity types and attributes go into queries only escaped. Tests parse the resulting queries, and try hostile input against a real Fuseki (`TEST_FUSEKI_URL`).

## Language model

- **Ollama:** the prompt size is limited by `LLM_NUM_CTX` (default 32768). Lower it if the server runs out of memory.
- **Failures:** a malformed answer is retried up to three times. If the model is unavailable, starting a run, clarifying, rejecting a resolution and reopening an incident answer `unavailable` (503) within `HEALTH_TIMEOUT_S`.
- **Health:** `/api/diagnostics` also lists `models`: `[{name, role, provider, available}]`.
- **Tracing (optional):** install with `pip install -e ".[tracing]"` and set `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY`. Traces go to `LANGFUSE_HOST`, or `LANGFUSE_BASE_URL`, its newer name, such as your own Langfuse server; without either, to Langfuse's default. Two different addresses stop the backend at startup. Model calls are traced with the run ID as session, plus the machine and round. Without the keys or the package, nothing is traced and nothing changes.

## Deployment

The image in `Dockerfile` is the one used in production and by the local environment. It runs as a non-root user, and `/healthz` answers without checking dependencies. To install on Kubernetes, see [`helm/README.md`](../helm/README.md).

Database TLS: `POSTGRES_SSLMODE` and `POSTGRES_SSLROOTCERT` are added to both database URLs, unless a URL already states them.

## Tests and checks

```bash
cd backend
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/pytest                   # agent package and service tests
```

- **Database tests:** tests marked `db` need PostgreSQL with TimescaleDB. Point `TEST_DATABASE_URL` at a server where the user may create databases, for example `TEST_DATABASE_URL=postgresql://xana@localhost:5432/postgres .venv/bin/pytest`. Without it they are skipped.
- **Real services:** `tests/test_explorer_real.py` runs against a real broker and PostgREST, with `TEST_BROKER_URL`, `TEST_PGREST_URL` and `TEST_TSDB_URL`. Without them it is skipped. It writes rows in the platform's table layout.
- **Real Fuseki:** `tests/test_ontology_real.py` needs `TEST_FUSEKI_URL`; `tests/test_live_updates_real.py` needs `TEST_MQTT_URL` too.
- **Real Keycloak:** `tests/test_contexts_real.py` and the token tests of `tests/test_live_updates_real.py` sign in on the local realm's page with httpx (`tests/keycloak_flow.py`), through its operator client `xana-operator` with the return address under `http://localhost:8000` (`TEST_OPERATOR_CLIENT_SECRET` if its secret isn't the development one).
- **Real Keycloak:** `tests/test_sessions_real.py` needs `TEST_KEYCLOAK_URL`, the address Keycloak names as its issuer (the `auth` profile's `http://localhost:8081`), and for its tests with a backend that reaches Keycloak elsewhere `TEST_KEYCLOAK_INTERNAL_URL`. The sign-in in a browser: `XANA_E2E_SIGNIN=1 npm run test:e2e:backend -- signin.spec.js sessions.spec.js` in `frontend/`, against a backend with sign-in on.
- **Real MQTT:** `tests/test_live_updates_real.py` needs `TEST_BROKER_URL`, `TEST_MQTT_URL` and `TEST_MQTT_NOTIFY_URL`, and for tokens, roles and rotation `TEST_MQTT_PLATFORM_URL`, `TEST_MQTT_PLATFORM_NOTIFY_URL` and `TEST_KEYCLOAK_URL`. `TEST_MQTT_CONTAINER` and `TEST_MQTT_PLATFORM_CONTAINER` name the containers it restarts. Without them those tests are skipped.
- **CI:** the `Backend` workflow runs linting, the formatting check, all tests including the database tests, and a check of `compose.yaml` on every pull request that touches `backend/`. Its `integration` job starts the local environment with `LLM_PROVIDER=scripted` and runs the UI's end-to-end tests on the backend data source (`frontend/e2e/backend/`); it also runs when the UI's data layer changes.

## Sample data

`sample_data/sample-data.json` is generated from the UI mock's seed, so the backend's machines are the ones the UI shows. Do not edit it by hand. After changing the seed, run `npx vite-node scripts/export-sample-data.mjs` in `frontend/`; a frontend test fails while the two differ.
