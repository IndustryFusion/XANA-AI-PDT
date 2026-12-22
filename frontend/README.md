# XANA AI PDT — Operator UI

React 18 + Vite frontend for XANA AI PDT. It runs completely on built-in mock data; a backend can be attached later through the UI data interface without changing any screen. See [`architecture.md`](../architecture.md) → Frontend and [`docs/data-interface.md`](docs/data-interface.md).

## Requirements

Node.js 22 or later.

## Run

```bash
npm ci
npm run dev
```

The development server listens on all network interfaces (port 5173, or the next free port), so it can be opened from another machine at `http://<host-ip>:5173`; `npm run preview` does the same on port 4173. Use `npm run dev -- --port <port>` to pick a port. With the mock data source, *Sign in* signs in at once, with no password.

## With the backend

The development server forwards `/api` and `/ws` to the backend at `XANA_BACKEND_URL` (default `http://localhost:8000`, the local environment in [`../backend`](../backend/README.md)), for example `XANA_BACKEND_URL=http://localhost:18000 npm run dev`.

`backend/sample_data/sample-data.json` is exported from the mock seed, so the backend's sample machines are the mock's. After changing the seed, run `npx vite-node scripts/export-sample-data.mjs`; a unit test fails while the two differ.

## Image

`Dockerfile` builds the UI on the backend data source, served by nginx on port 8080. nginx forwards `/api` and `/ws` to `XANA_BACKEND_URL`, including WebSockets, with a 300 second timeout and a 64 MB body limit. To deploy, see [`helm/README.md`](../helm/README.md).

## Commands

| Command | What it does |
|---|---|
| `npm run dev` | Development server with mock data and the mock data controls |
| `npm run build` | Production build in `dist/` |
| `npm run preview` | Serves the production build |
| `npm run lint` | ESLint, including the data-boundary rules |
| `npm test` | Unit, component and data-interface tests (Vitest) |
| `npm run test:bundle` | Checks that the production build contains no development-only controls and loads the chart library only on demand (run after `build`) |
| `npm run test:e2e` | End-to-end and accessibility tests (Playwright); starts the dev server itself |

The first end-to-end run needs a browser: `npx playwright install chromium`.

## Data source

The data source is chosen at build time with `VITE_DATA_SOURCE`:

| Value | Data source |
|---|---|
| `mock` (default) | Deterministic mock data in the browser; no backend needed |
| `backend` | Runs, incident history and system health from the backend; every other area from the mock data |

An unknown value shows a configuration error naming the setting and the accepted values.

**On the backend:** start the backend (`backend/README.md`, for example the local environment with `LLM_PROVIDER=scripted`), then `VITE_DATA_SOURCE=backend npm run dev`. The development server forwards `/api` and `/ws` to `XANA_BACKEND_URL` (default `http://localhost:8000`). Which operations the backend serves is listed in [`docs/data-interface.md`](docs/data-interface.md#backend-source). With sign-in on, each browser has its own session: requests send its cookie on the UI's own origin and `X-XANA-Request: 1` on every change, and a request refused for want of a session shows the sign-in screen. *Sign in* goes to the identity provider's page, which returns to the screen; with sign-in on, the backend's `PUBLIC_URL` must be this server's address (`http://localhost:5173` by default), which the identity provider returns to.

**End-to-end tests on the backend:** with the local environment running on the scripted model, `npm run test:e2e:backend` runs `e2e/backend/` against it (`XANA_BACKEND_URL` to point elsewhere). `e2e/backend/dataspace.spec.js` needs the dataspace stub (backend README, *With a dataspace, for tests*) and `XANA_E2E_DATASPACE_URL`; without it, it is skipped. `npm run test:e2e` keeps running the mock tests only. To refresh the recorded backend answers used by the unit tests: `node scripts/record-backend-fixtures.mjs` (`BACKEND_URL`, default `http://localhost:8000`).

`VITE_SESSION_CHECK_MS` (optional) overrides how often the session is re-checked (default 60000 ms); the end-to-end tests use it to exercise session expiry.

## Mock data controls

In development builds a **Mock data controls** button (bottom left) opens a panel to:

- add latency or force a failure per interface area, to see loading and error states;
- switch sign-in on or off, or expire the current session;
- set the dataspace connection state, make the dataspace gateway unreachable, or let the configuration provide the dataspace credential;
- choose the **scenario** of the next started run and the **playback speed** of simulated runs;
- interrupt and restore the live connection of an open run, to see the run view reconnect;
- make live entity updates in the data explorer unavailable;
- switch off the occasional new alerts raised while the Alerts area is open;
- reset the mock data to its seed.

### Simulated runs

A run engine in the mock plays the agent workflow with realistic delays (divided by the playback speed) and a simulated machine builder that answers support requests and acts. Started runs follow the scenario chosen in the controls (default: happy path):

| Scenario | Operator actions | Run states |
|---|---|---|
| Happy path | Confirm | running → awaiting_confirmation → running → completed |
| Low confidence | Clarify, confirm | running → awaiting_input → running → awaiting_confirmation → running → completed |
| Rejected resolution | Reject with reason, confirm | running → awaiting_confirmation → running → awaiting_confirmation → running → completed |
| Escalation within tier | Send a support request, send a request | running → awaiting_input → awaiting_machine_builder |
| Request beyond tier | Send a support request, approve or decline | … → awaiting_machine_builder → awaiting_operator_approval → awaiting_machine_builder |
| Machine-builder recommendation | Send a support request, answer "resolved" | … → awaiting_machine_builder → awaiting_recommendation_review → completed |
| Machine builder closes | Send a support request, check status | … → awaiting_machine_builder → mb_closed |
| Stop and reopen | Send a support request, stop, reopen | … → awaiting_machine_builder → stopped → awaiting_machine_builder |
| Direct contact | Send a support request, request direct contact, close as escalated | … → awaiting_machine_builder → stopped (not reopenable) |
| Failure | — | running → failed |
| Degraded data | Confirm | running (time-series database unavailable) → awaiting_confirmation → running → completed |

In the simulated conversation, a support request's step holds a conversation ID and the IDs of the request and the data message; withdrawing a request sends a `cancel` naming one of the operator's open requests ("We withdraw this request." without a text) and leaves the conversation and the run as they are, and one naming anything else is refused; a question to the incident agent about what was sent or received opens the outbox or the inbox. Entity data attached to an inform or a request is previewed, confirmed and refused as on the backend, with the tier `minimal`: the machine's own data goes once confirmed, with a data step and a file message before the message, linked entities (one relationship away, in either direction) are refused naming the tier, and another act with entities is refused as `invalid`. The seeded open runs and the twelve past incidents are produced by the same engine. The scenarios are defined as data in `src/data/sources/mock/scenarios/`.

### Entities and alerts

The mock entities are NGSI-LD entities of one factory (lines, machines, components, sensors) with every attribute kind: properties with units, observation times and sub-attributes, relationships, IRI values, geo, JSON, language, list and vocabulary properties. Sensor values and machine states have a deterministic history over the 7 days before the mock data was created, which also drives time-shift and live updates (every 5 s divided by the playback speed). Importing from a URL works with the sample documents listed in [`docs/data-interface.md`](docs/data-interface.md); the mock makes no network requests. Sixteen seeded alerts in two environments reference the factory's machines.

### Dataspace and system

The factory is connected to the dataspace with the data-sharing tier `minimal`; after disconnecting, connect again with the credential `plant-north-secret` (shown as a hint below the form). Four machine builders are compatible peers, with seeded policies and five capability requests. The System area checks nine dependencies; a saved service address under the reserved `.invalid` domain does not answer, to show a failing dependency. Details in [`docs/data-interface.md`](docs/data-interface.md).

### Flink

The Flink area has three panes with their own addresses, as the System screen: Health (`/flink#health`, the default: the cluster, headed by the one verdict on stream processing, and Kafka), Deployment (`/flink#deployment`: the jobs, which link to that verdict, and KMS packages with their **Deployer runs**) and Logs (`/flink#logs`: each job's exceptions and restarts, and the **History of KMS actions**). The mock's validation job restarted twice, with two exceptions; Core Services has none. The KMS history starts with an earlier dry run and an undeploy refused to `kim`, and records every deploy, undeploy and import asked for in the mock, refused ones included. The development controls (`streaming`, `kms`) stop jobs, take Flink or Kafka down and take the KMS roles away. Details in [`docs/data-interface.md`](docs/data-interface.md).

### Documents (RAG)

The System area's Documents (RAG) pane (`/system#documents`) lists the documents the agent searches, such as machine manuals, with upload, description, delete and a test search; simulated runs search them before and after their hypotheses and cite them in the proposed resolution. The mock holds sample manuals; uploads are ingested in a few seconds (divided by the playback speed), Markdown files are searchable by their sections, and a file whose name contains `corrupt` fails.

Settings are stored in `localStorage` (`xana.mock.controls`); operator changes to mock data live in `sessionStorage` for the current tab. Production builds do not contain the controls.

## Structure

```
src/
  app/        shell: router, session gate, sign-in, header, entity references, not-found and configuration error
  ui/         design tokens, themes and shared components
  data/       UI data interface, facade, mock and backend data sources
  features/   one folder per area (dashboard, incidents, history, explorer, alerts, dataspace, system)
  assets/     brand: the XANA AI ring mark and lettering, one image per theme (shown by `app/Brand.jsx`)
public/       favicons: the ring mark, one per browser colour scheme
tests/        Vitest tests, mirroring src/
e2e/          Playwright tests
docs/         data-interface.md
```

Runtime dependencies: `react`, `react-dom`, and `recharts` for attribute-history charts in the data explorer (loaded on demand, not part of the other areas' code).

Rules enforced by lint: screens import data only from `src/data` (never from `src/data/sources/`), and only data sources may use `fetch`, `WebSocket`, `EventSource` or `XMLHttpRequest`.
