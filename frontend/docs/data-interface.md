# UI data interface

Screens obtain all data through this interface (`src/data`). A **data source** implements it, and `VITE_DATA_SOURCE` selects it without changing any screen:
- `mock` (default, `src/data/sources/mock`): everything in the browser;
- `backend` (`src/data/sources/backend`): every operation comes from the backend, and none from the mock (see [Backend source](#backend-source)).

The operation list is defined in `src/data/interface.js` (`OPERATIONS`); result shapes of implemented operations are in `SHAPES` and checked by `tests/data/interface.test.js`. A new data source must pass those tests.

## Conventions

- Every operation is `async` and resolves with its result or rejects with a `DataError`.
- `DataError` has `area`, `kind` and `message`. Kinds:

  | Kind | Meaning |
  |---|---|
  | `unavailable` | The source or the system behind it cannot be reached, or the operation is not implemented yet |
  | `not_found` | The requested item does not exist |
  | `conflict` | The item is not in a state that allows the operation (for example acting on a finished run) |
  | `invalid` | The input was rejected |
  | `unauthorized` | Credentials or session are not valid |

- Live data uses `subscribeX(params, onEvent)`, which returns `unsubscribe()`. The source handles reconnection and polling; screens only see events. Failures arrive as `{ type: 'error', error }` events.
- Timestamps are ISO 8601 strings. Entity identifiers are NGSI-LD URIs.
- Status: every operation is **implemented** on the mock source. An operation a data source does not implement rejects with `unavailable`.

## Backend source

Served by the backend. It doesn't use the mock source, and `tests/data/backendSource.test.js` keeps it that way:

| Area | Operations | Backend |
|---|---|---|
| runs | `listActiveRuns`, `startRun`, `getRun`, `subscribeRun`, `clarify`, `confirmResolution`, `escalationPreflight`, `getRelatedEntities`, `escalate`, `getOutboxStatus`, `sendConversationAct`, `askAgent`, `approveDataRequest`, `replyToRecommendation`, `refreshConversationStatus`, `recordMachineBuilderClose`, `reopenRun`, `stopRun`, `archiveRun` | `/api/agent/…`, `/ws/run/{runId}` |
| incidents | `listIncidents`, `getIncident`, `reopenIncident` | `/api/incidents` |
| session | `getAuthConfig`, `getSession`, `signIn`, `signOut`, `getFactory` | `/api/auth/config`, `status`, `connect`, `logout`, `/api/ifric/factory` |
| entities | `getStats`, `listTypes`, `listAttributes`, `queryEntities`, `getEntity`, `listReferrers`, `updateAttributes`, `appendAttributes`, `deleteAttribute`, `deleteEntity`, `importEntities`, `fetchImportDocument`, `deleteByTypes`, `countByTypes`, `listDeletions`, `getAttributeHistory`, `getAttributeStatus`, `listTypesAt`, `queryEntitiesAt`, `subscribeEntities`, `getLiveUpdateHealth`, `getValueHints`, `getUnits`, `getPrefixes` | `/api/ngsi/…`, `/api/ngsi/ws`, `/api/shacl/hints`, `/api/shacl/units` |
| alerts | `listAlerts`, `countAlerts`, `getAlert`, `applyAlertAction`, `listEnvironments`, `listServices`, `getAlertSettings` | `/api/alerta/…` |
| dataspace | `getConnection`, `connect`, `disconnect`, `listPeers`, `getPeerCapabilities`, `listCapabilityRequests`, `decideCapabilityRequest`, `setCapabilityPolicy`, `resolveNames`, `resolveBuilders` | `/api/gateway/…`, `/api/ifric/…` |
| system | `getHealth`, `getServiceSettings`, `saveServiceSettings`, `listAllowedContexts`, `checkContext`, `allowContext`, `removeAllowedContext` | `/api/diagnostics`, `/api/config`, `/api/ngsi/contexts`; saving service settings is refused here as `conflict` |
| knowledgeBase | `listDocuments`, `uploadDocument`, `getIngestJob`, `updateDescription`, `deleteDocument`, `query` | `GET`/`POST /api/manuals`, `GET /api/manuals/jobs/{id}`, `PUT /api/manuals/{name}/description`, `DELETE /api/manuals/{name}`, `POST /api/manuals/search`; always the operator's realm |
| users | `listUsers`, `createUser`, `setUserRoles`, `disableUser`, `enableUser`, `resetUserPassword`, `deleteUser`, `listUserActions` | `GET`/`POST /api/users`, `PUT /api/users/{id}/roles`, `POST /api/users/{id}/disable`, `/enable`, `/reset-password`, `DELETE /api/users/{id}` (body `{ confirm }`), `GET /api/users/actions` |

There are no development controls on this source. `SERVED` in `src/data/sources/backend/index.js` lists what is served.

- **Stopped backend:** until the backend has answered, `getAuthConfig` reports `backendUnreachable: true` and sign-in as off, so the app opens and each area shows its own state. The session gate checks again every 10 seconds, and applies the real configuration when the backend answers. Once the backend has answered, a failed `getAuthConfig` or `getSession` stays `unavailable`.
- **Transport:** relative paths (`/api/…`, `/ws/…`), so the development server's proxy reaches the backend (`XANA_BACKEND_URL`). `VITE_BACKEND_BASE` sets another prefix or origin. Requests time out after 15 s.
- **Session:** every request sends the browser's session cookie of this origin (`credentials: 'same-origin'`; the cookie is HttpOnly, so no script reads it), and every request other than GET, HEAD and OPTIONS, the sign-out included, carries `X-XANA-Request: 1` (the sign-in is a pair of navigations and needs none), without which the backend refuses it. The UI therefore reaches the backend on its own origin, through its proxy; a `VITE_BACKEND_BASE` of another origin gets no cookie. A 401 from any route other than `/api/auth/…`, or a stream closed with 4401, raises the facade's `SESSION_REFUSED` event; the session gate then checks the session and shows the sign-in screen if it has ended. A signed-in operator without the role a request needs is refused with 403 `unauthorized`, naming the roles that may: the caller shows it where the request was made, and the operator stays signed in. Sign-out goes on to the identity provider's end-session address with `location.replace`, and the address, which holds the ID token, is kept nowhere.
- **Keys:** the backend uses snake_case; keys are converted both ways, recursively, including step input and output and state data. Values are never changed. Attached files are sent as `{ name, type, size, data_url }`. Answers holding attribute names are not converted: names are data, and `max_temp` stays `max_temp`.
- **Errors:** a backend refusal keeps its kind and message. Without one, HTTP 401/403 map to `unauthorized`, as does the backend's `forbidden` (a change without the request header), 404 to `not_found`, 409 to `conflict`, 422 to `invalid`, anything else to `unavailable`. A backend that cannot be reached or does not answer is `unavailable`, in the calling area only.
- **Run stream:** the WebSocket's first message is the snapshot. A lost connection emits `{ type: 'connection', state: 'reconnecting' }` and reconnects after 0.5, 1, 2, 4 and then every 8 s; the new snapshot replaces the screen's state. An unknown or archived run (an `error` event, or close code 4404) ends the stream with `not_found`; close code 4401 (the session ended) with `unauthorized`, without reconnecting; a stream that never opened ends with `unavailable`, and the screen offers a retry. `keepalive` messages are not forwarded.
- **Explorer:** on the backend source, names are what the broker gives: full IRIs on platform data, unless the backend's `NGSI_CONTEXT_URL` maps them. Patterns use RE2, so look-around and back-references are refused as `invalid`. An expression the broker can't evaluate is evaluated by the backend over the first 5000 entities, and the list's `limited` says when there were more. `importEntities` fails an entity whose `@context` isn't among the allowed contexts (`listAllowedContexts`). `getAttributeHistory` gives an empty list for an unknown entity, as the history store can't tell it from one without rows, so its `not_found` doesn't occur. Points of an attribute with several datasets also have `datasetId`. A service behind the backend that is stopped or failing gives `unavailable`, and the message names it.
- **Live updates:** `subscribeEntities` opens `/api/ngsi/ws`. Its stream ends with one `error` event of kind `unavailable`, for example when the backend closes a client that fell behind (code 1013); screens resubscribe when `getLiveUpdateHealth` is `ok` again. `getLiveUpdateHealth` also has `state`, `expiresAt` and `delivery` (`confirmed` once a change has arrived, `unconfirmed` until then). `ok` means connected and subscribed. The context broker reports nothing about failed MQTT deliveries, so a broken path between it and MQTT shows only when a change made through this backend doesn't arrive within 15 s (`delivery_failed`). An `update` holds the whole entity as the broker notifies it, so screens compare to see what changed. Changes during an outage aren't replayed, so screens read what they show again after resubscribing. Deleted entities aren't notified.
- **Alerts:** answers aren't key-mapped, as an alert's `attributes` are data. A search covers up to 1000 alerts of the other filters. `searchLimited` says when there were more, `searched` how many were looked at, and then `total` and `bySeverity` count only those; the screen says so. Severities are Alerta's, which on the platform include `up` and `down`. Alerta failing or refusing its key gives `unavailable`, with a message naming it.
- **Dataspace:** `getConnection` also has `detail`, a sentence on what is wrong, such as token renewal failing or why connecting by itself failed, `renewalFailures`, `clientId`, the client in use while connected, else the one a connection would use, and `connecting`, true while the backend tries again by itself because the dataspace can't be reached. `credentialConfigured` is true when the backend has a secret it can read, from its configuration or stored encrypted. A status from the gateway maps to the interface's: `auto` and `approved` to `granted`, `on-request` and `pending` to `default`, `denied` to `denied`. A peer's `name` is its company's from the IFRIC registry, or its participant ID without an answer. `listPeers` also has `capabilitiesUnavailable`, for a peer whose capabilities couldn't be read. A gateway failing or not connected gives `unavailable`, and a role the dataspace refuses gives `conflict`.
- **IFRIC registry:** `resolveNames` leaves out an unknown ID and gives an empty name for a failed lookup, and screens then show the identifier. `resolveBuilders` leaves out machines without a known builder. `getFactory` holds what the registry returned: `owner` is `null` if it can't be read and `location` is `null` without a city and country. It is `not_found` when the registry doesn't know the factory or no factory is known, and `unavailable` when the registry refuses or fails. Answers keyed by identifier aren't key-mapped.
- **Machine events:** a run from an event appears and behaves like any other, with `source` `ngsi` or `alert`, and without a call by the operator. It says so in lists and in the run view.
- **Escalation:** `escalate` sends a support request: the data first, then the incident as a `request` in one normal (open) conversation; escalating that conversation to direct contact is the separate act `escalate` of `sendConversationAct`. `escalationPreflight` says whether a support request is possible; for a run in another state its reason names the run's status and says that a support request is possible while the run waits for input or a confirmation. It also has `withheld`: `[{ label, category, reason }]`, what the tier or the builder's access holds back. The `escalate` step's output holds the gateway's `conversationId`, the request's `messageId` and the data message's `filesMessageId`. `escalate` can take minutes, as it sends through the dataspace, so it has a longer limit. It fails with the gateway's reason and leaves the run as it was, and a failed send is an `escalate_failed` step with `{ error, filesSent }`; escalating again doesn't send the files again. An `outbox` entry also has `kind`: `files` (the data sent with the support request), `request` (the support request) or `message` (a later act of the operator), and `error` when it failed. `delivered` means the receiver accepted the notification.
- **Conversation:** only an operator's call sends. A `request` naming a capability moves the run to `awaiting_operator_approval`, within the tier or not. An `inform` with a `recommendation` in its payload moves it to `awaiting_recommendation_review`. A message also has `freeText` for a request naming no capability, which `grant` and `deny` can't answer, `capability`, `filesUrl` to download what it brought, and `filesUnavailable`. `outcome` holds the protocol's values. An operator's `close` takes `resolved`, `withdrawn`, `rejected`, `failed`, `timed_out` or `escalated`, in `open` and `direct_contact_operator` (see `closeOutcomes`); `not_resolved`, which earlier clients sent, is accepted and sent and recorded as `failed`, `superseded` and any other outcome are refused as `invalid`, and a stored `not_resolved` is shown as "Failed". While the machine builder has escalated (`direct_contact_machine_builder`), `close` and `deescalate` are refused as `conflict` before anything is sent: only the machine builder can end its escalation; from `open`, `escalated` sends `escalate` first and the `close` only once the machine builder's side has accepted it, within 60 seconds, else `conflict` with the reason and nothing more sent; all of it ends within 290 seconds, inside the 300-second limit of a send. A stopped run's incident resolution names the outcome. The operator's `cancel` withdraws one of the operator's own requests that has no reply and wasn't withdrawn: the one `inReplyTo` names, or the only one when there is exactly one and none is named. It is sent naming that request, and the conversation and the run's status stay as they are. Without an open request, with several and none named, or naming another message (an unknown ID, an answered or withdrawn request, the support request), it is refused as `invalid` and nothing is sent. `recordMachineBuilderClose` takes the operator's outcomes and `superseded`; `not_resolved` is recorded as `failed`. `stopped` data can also have `closePending` and `closeProblem`, when the close couldn't be sent yet; it is repeated until it is accepted. A `grant_failed` step means a failure in granting; with `granted`, the grant went out and its files didn't: approving again sends only the files. Sends and `askAgent` have a longer limit. `askAgent` answers `{ reply, showMessages }`: `showMessages` is `inbox` or `outbox` when the incident agent opened the received or sent messages in its turn (the later of the two when it opened both), else null, and the run view then opens the messages dialog on that tab.
- **System:** a check also has `probe`, where it looked, and `hint`, what to look at. A check of a service that refuses (401, 403) is `error`, and an empty ontology dataset is `degraded`. Service settings have `editable: false`, and the screen shows them read-only: addresses are set at deployment, and none is taken from a browser.
- **Users:** the backend's names of the user management answers are read in `src/data/sources/backend/users.js` only, which gives the interface's shapes; its request bodies are camelCase (`firstName`, `lastName`, `roleSets`). The temporary password is in the answer of `createUser` and `resetUserPassword` and nowhere else; the UI shows it once.
- **Shapes:** `tests/data/backendShapes.test.js` checks every served operation against `SHAPES` with answers recorded from a real backend (`tests/data/backend-fixtures/`, recorded with `scripts/record-backend-fixtures.mjs`).

## session — implemented

| Operation | Input | Result | Errors |
|---|---|---|---|
| `getAuthConfig()` | — | `{ enabled, provider, backendUnreachable? }`: whether sign-in is required, the identity provider's name, and, on the backend source, that the backend has not answered yet | `unavailable` |
| `getSession()` | — | `{ valid, user: { username, name, email } \| null, factoryId, companyId, tokenExpiresInS, mayReadData, readRole, mayWriteData, writeRole, mayManageUsers, manageUsersRole }`; `tokenExpiresInS` is the time left on the current token, or `null`; `mayReadData`/`mayWriteData` say whether the operator may read (Factory-Admin or Factory-Reader) and change (Factory-Admin) the factory's data, `null` without a session, and `readRole`/`writeRole` name the roles that may; `mayManageUsers` says whether the operator is a tenant superuser (`false` without a session) and `manageUsersRole` names the role that may (`realm role Tenant-Admin`; a client role of that name does not count), which gives no right on the data by itself | `unavailable` |
| `signIn({ returnTo })` | `returnTo`: the screen to return to (path, query and fragment) | `{ redirect, session }`: on the backend source `redirect` is the backend's `/api/auth/login?return_to=…`, where the UI navigates to (the identity provider's page asks for the password, a new one at the first sign-in, and returns to `returnTo`), and `session` is null; a source that signs in at once (the mock) answers `redirect: null` and the new `session` (as `getSession`) | `unavailable` |
| `signOut()` | — | `{ endSessionUrl }`: the identity provider's end-session page, where the UI navigates to so that the provider's session ends too and returns to XANA's start; null without one (sign-in off, the mock) | `unavailable` |
| `getFactory()` | — | `{ id, name, owner \| null, location: { city, country } \| null }` | `not_found`, `unavailable` |

**Failed sign-ins.** The backend's return from the identity provider sends a failed sign-in to `/?signin_error=<kind>`,
`denied`, `state`, `unavailable` or `failed`; the session gate reads it once, removes it from the address and shows its
message (an unknown kind as `failed`).

**Mock specifics.** There is no identity provider to go to: *Sign in* signs `operator` in where they are, and *Sign
out* shows the sign-in screen at once.

## runs — implemented

| Operation | Input | Result | Errors |
|---|---|---|---|
| `listActiveRuns()` | — | `RunSummary[]`: `{ runId, incidentId \| null, machineId, issue, status, startedAt, updatedAt, escalationRef \| null, source, machineBuilder \| null }`, newest first; `source` is `operator`, `ngsi` (a machine event) or `alert`; `machineBuilder` is `{ id, name \| null }` for an escalated run. The backend archives finished runs by itself after `AUTO_ARCHIVE_AFTER_S` without a change, so a run can leave the list without an operator | `unavailable` |
| `startRun({ machineId, issue })` | machine entity ID (or its short name) and issue text | `{ runId }` | `invalid`, `unavailable` |
| `getRun(runId)` | run ID | `Run` (below) | `not_found` |
| `subscribeRun(runId, onEvent)` | run ID, callback | `unsubscribe()`; events below | via `error` event |
| `clarify(runId, { text, files })` | clarification text, attached files | `{ status }` | `conflict`, `invalid` |
| `confirmResolution(runId, { confirmed, text, files })` | confirm, or reject with reason (required) and files | `{ status }` | `conflict`, `invalid` |
| `getRelatedEntities(runId)` | run ID | `{ entities: [id] \| null }`: the entities linked to the run's machine, whose data goes out when the machine builder is granted the related entities; null when they can't be read. Sends nothing; on the backend source it waits up to 60 seconds | `not_found` |
| `escalationPreflight(runId)` | run ID | whether a support request is possible: `{ possible, reason \| null, recipient: { id, name } \| null, data: [{ label, category, entities? }], sharingTier }`; the item of related entities has `entities`, the IDs of the entities linked to the machine (empty when none is), when the backend could read them | `not_found` |
| `escalate(runId)` | run ID; sends the support request, possible while the run is `awaiting_input` or `awaiting_confirmation` | `{ status, escalationRef }` | `conflict`, `unavailable` |
| `approveDataRequest(runId, { approved, note, requestId })` | decision on the data request shown; `conflict` if another is waiting by now | `{ status }` | `conflict` |
| `replyToRecommendation(runId, { action, message, recommendationId })` | `resolved` \| `still_failing` \| `escalate`, on the recommendation shown; `conflict` if another is waiting by now | `{ status }` | `conflict`, `invalid` |
| `sendConversationAct(runId, { act, outcome, text, inReplyTo, entities, confirmation })` | `inform`, `request`, `grant`, `deny`, `escalate` (ask for direct contact), `deescalate` (end direct contact), `close` (with `outcome`), `cancel` (withdraw one of the operator's open requests, named by `inReplyTo`); `entities` and `confirmation: { digest, carryOver }` see "Entity data with a message" | `{ status, convState }` | `conflict` (also: entity data not confirmed, confirmed for other data, outside the tier or denied), `invalid` |
| `askAgent(runId, message)` | free text to the incident agent | `{ reply, showMessages: inbox \| outbox \| null }` | `unavailable`, `conflict` |
| `getOutboxStatus(runId)` | run ID | `[{ messageId, status }]` delivery status (`pending`, `delivered`, `failed`) of sent messages | `not_found` |
| `refreshConversationStatus(runId)` | run ID | `{ status }` after checking whether the machine builder closed the conversation | `not_found` |
| `recordMachineBuilderClose(runId, { outcome, reason })` | close outcome (the operator's or `superseded`) and reason | `{ status }` | `conflict`, `invalid` |
| `reopenRun(runId)` | run ID | `{ status }` | `conflict` (not reopenable) |
| `stopRun(runId)` | run ID | `{ status }` | `conflict` |
| `archiveRun(runId)` | run ID of a finished run | nothing; the run becomes an incident | `not_found` (also when archived meanwhile), `conflict` (run still open, or its close hasn't reached the machine builder) |

Operations on a run in a state that does not allow them reject with `conflict`.

**Run** (`getRun`, and the `run` of a `snapshot` event): the `RunSummary` fields plus

- `data`: state data of the current status (below);
- `steps[]`: completed steps `{ node, input, output, at }` in order;
- `escalation`: `{ ref, recipient: { id, name }, tier, data: [{ label, category }], sentAt }` once escalated, else `null`;
- `outbox`: `[{ messageId, status }]` as returned by `getOutboxStatus`;
- `reopenable`: whether `reopenRun` is possible.

On the backend source, the output of an `observe` step holds `alerts`: `[{ id, resource, event, severity, status, text, value, service, environment, lastReceived, ageHours, weight }]`, highest weight first.

**Run events** (`subscribeRun`): the first event is the run's current state; then, in order:

- `{ type: 'snapshot', run }`: the run's complete current state. Always the first event, and sent again after a lost connection was recovered; it replaces everything the screen knew about the run.
- `{ type: 'step', node, input, output, at }`: one per completed agent step. `node` is the step kind (for example `observe`, `hypothesize`, `validate`, `decide`, `act`, retrieval, `policy_check`, `clarification`, `resolution`, `escalate`, `suggest` or `message`); screens must accept unknown kinds and show them generically.
- `{ type: 'status', status, data, summary }`: a state change; `status` is one of `running`, `awaiting_input`, `awaiting_confirmation`, `awaiting_machine_builder`, `awaiting_operator_approval`, `awaiting_recommendation_review`, `mb_closed`, `completed`, `failed`, `stopped`; `data` carries what that state needs; `summary` is the run's `RunSummary` after the change (for example a newly assigned incident number).
- `{ type: 'connection', state: 'reconnecting' }`: the live connection was lost and the source is recovering it. Screens show that they are reconnecting; recovery is signalled by the next `snapshot`. A backend adapter emits this when its WebSocket drops and recovers with a reconnect plus a status poll.
- `{ type: 'error', error }`: the stream failed and could not be recovered (for example `not_found` for a run that is not active).

**State data** (`data`) per status:

| Status | `data` |
|---|---|
| `running` | `{}` |
| `awaiting_input` | `{ question, confidence, threshold }` |
| `awaiting_confirmation` | `{ rootCause, recommendedAction, confidence, rejected: [{ rootCause, recommendedAction, reason, at }] }` |
| `awaiting_machine_builder` | `{ escalationRef, builder }` |
| `awaiting_operator_approval` | `{ escalationRef, builder, requestId, text, tier, requested[], withinTier[], needsApproval[] }`; items are `{ label, category }` |
| `awaiting_recommendation_review` | `{ escalationRef, builder, recommendationId, summary, actions[] }` (actions in order) |
| `mb_closed` | `{ outcome, reason, reopenable, recordedBy: machine_builder \| operator }` |
| `completed` | `{ rootCause, recommendedAction, confidence, incidentLogged, resolvedBy? }` |
| `failed` | `{ error, node }` |
| `stopped` | `{ by, reason, reopenable, outcome?, closePending?, closeProblem? }`: with `closePending`, the machine builder hasn't been told yet, and archiving is refused as `conflict` |

**Conversation.** The conversation with the machine builder is part of the step list: every message is a `message` step with output `{ messageId, sender: agent \| operator \| machine_builder, act, text, convState, inReplyTo?, outcome?, dataRequest?, recommendation?, internal? }`. `convState` is the conversation state after the message: `open`, `direct_contact_operator`, `direct_contact_machine_builder` or `closed`. `internal` messages (questions to the incident agent and its answers, notes) are never sent to the machine builder. Which acts are valid in which state is defined once in `src/data/conversationActs.js`, used by screens and data sources alike. `policy_check` steps record what was sent under which data-sharing tier and what was withheld; `suggest` steps carry the agent's suggested next acts `{ suggestions: [{ act, text }] }`.

**Attachments.** `clarify` and `confirmResolution` accept `files: [{ name, type, size, dataUrl }]`: files read in the browser, `dataUrl` holding the content as a data URL. Images, PDF and plain text; at most 5 files per submission and 10 MB per file, enforced by the UI. The mock keeps only `name`, `type` and `size`.

## incidents — implemented

| Operation | Input | Result | Errors |
|---|---|---|---|
| `listIncidents({ machineId, status, from, to })` | optional filters: machine entity ID, outcome(s), closing date range (`YYYY-MM-DD`, inclusive, UTC days) | `IncidentSummary[]`: `{ id, number, machineId, issue, outcome, rootCause, escalated, escalationRef, startedAt, closedAt, reopenedRunId, source }`, newest first | `unavailable` |
| `getIncident(id)` | incident ID | `IncidentSummary` plus `decision`, `resolution`, `builder`, `escalation`, `conversation` (messages as above, with `at`) and `trace` (all steps with input and output) | `not_found` |
| `reopenIncident(id)` | incident ID | `{ runId }` of the new run; an escalated incident continues its conversation (`awaiting_machine_builder`), otherwise a new analysis starts | `conflict` (already reopened and still active) |

`outcome` is the final run status: `completed`, `failed`, `stopped` or `mb_closed`.

## entities — implemented

Entities are NGSI-LD entities in compacted form: `id`, `type` and one member per attribute. Attribute kinds: `Property` (`value`), `Relationship` (`object`), `GeoProperty` (`value` as GeoJSON), `JsonProperty` (`json`), `LanguageProperty` (`languageMap`), `ListProperty` (`valueList`), `VocabularyProperty` (`vocab`); a `Property` whose value is `{ "@id": iri }` is IRI-valued. Attributes may carry `unitCode`, `observedAt`, `datasetId` and sub-attributes (members that are attributes themselves). The data source returns terms and IRIs as the broker does; the UI performs no JSON-LD expansion.

| Operation | Input | Result | Errors |
|---|---|---|---|
| `getStats()` | — | `{ entityCount, typeCount, byType: [{ type, count }] }` | `unavailable` |
| `listTypes()` | — | type names, sorted | `unavailable` |
| `listAttributes()` | — | attribute names, sorted | `unavailable` |
| `queryEntities({ type, id, idPattern, q, limit, offset, attrs, hasAttr })` | type(s) and ID(s) (comma-separated), ID regular expression, NGSI-LD query expression `q`, result limit 1–1000 (default 100), `offset` (matches to skip, default 0), `attrs` (comma-separated attributes to return, as the broker's `attrs`: only those, and only entities with one of them), `hasAttr` (one attribute: only entities that have it, whole unless `attrs` is given) | entities in ID order; the list has `total`, the number of matches, when it is known (not past the last match); if a search stopped early, it also has `limited: { scanned, total }` and screens say so | `invalid` (with the reason, also for a negative offset or more than one `hasAttr`), `unavailable` |
| `getEntity(id)` | entity ID | entity | `not_found` |
| `updateAttributes(id, attrs, { path })` | `{ [name]: fragment }`; each fragment is merged into the existing attribute (`{ value }` changes the value and, unless the fragment sets `observedAt`, stamps the observation time; an attribute-valued member adds or replaces a sub-attribute). With `path` (sub-attribute names, one per level below `name`), `attrs` holds one attribute and its fragment is merged into the sub-attribute at that path; the rest stays at every level | nothing | `not_found` (entity, attribute, or the first missing level of `path`, named), `invalid` (with the reason, e.g. text for a numeric value) |
| `appendAttributes(id, attrs, { path })` | `{ [name]: attribute }` new attributes. With `path`, `{ [name]: { [sub]: attribute } }` adds sub-attributes to the sub-attribute at that path | nothing | `not_found` (also a missing level of `path`), `conflict` (name exists), `invalid` |
| `deleteAttribute(id, name, { subAttribute, path })` | attribute, one of its sub-attributes (`subAttribute`), or the sub-attribute at `path` at any depth; with several datasets it is removed from each that has it | nothing | `not_found` (also a missing level of `path`, named) |
| `deleteEntity(id)` | entity ID | nothing | `not_found` |
| `importEntities(entities)` | list of entities; an existing ID is replaced, so its attributes that are not in the list are removed | `[{ id, result: created \| updated \| failed, reason }]` per entity | `invalid` (not a list) |
| `fetchImportDocument(url)` | http(s) URL | `{ url, document }`: the parsed JSON document | `invalid` (not a URL, an internal address, a URL with credentials, too large, or not JSON), `unavailable` (cannot be fetched) |
| `countByTypes(types)` | type names | `{ types: [{ type, count }], total }`: what `deleteByTypes` would delete, each type once; a type that is not listed counts 0. Read before the operator confirms a deletion | `unavailable` |
| `deleteByTypes(types, expected?)` | type names; optionally the count per type the operator confirmed, `{ [type]: count }` | `[{ type, count, expected? }]` deleted per type, with the confirmed count beside it when one was sent: a differing one means the count changed before the delete. Every call is recorded (`listDeletions`) | `unavailable` |
| `listDeletions()` | – | `{ deletions: [{ at, requestedBy, types: [{ type, expected, count }], total, outcome, message }], detail }`: the latest bulk deletions, newest first. `requestedBy` is null without sign-in, a type's `count` null when a failure came before it, `outcome` `succeeded` or `failed` with the failure in `message`. Without a memory database, or when it can't be read, the list is empty and `detail` says why; the backend's log then holds the record (`bulk_deletion {json}` lines) | `unavailable` |
| `getAttributeHistory(id, name, { from, to, path })` | entity, attribute, ISO range (default: all); with `path`, the sub-attribute at that path below the attribute (only its values under that parent) | `[{ at, value }]` oldest first; empty if nothing was recorded in the range. If only the newest values fit, the list also has `limited: { newest }` | `not_found`, `invalid` |
| `listReferrers(id)` | entity ID, also of an entity that does not exist | the entities that refer to it, by a relationship or an IRI value at any depth, in ID order: `[{ id, type, name?, references: [{ path, datasetId? }] }]`, `path` being the attribute and the sub-attributes below it; with `limited: { scanned, total }` if the search stopped early | `invalid`, `unavailable` |
| `getAttributeStatus(id)` | entity ID | `{ [name]: { deleted, observedAt } }`: the latest recorded state per attribute, also of attributes that no longer exist; `{}` if nothing was recorded | `unavailable` |
| `listTypesAt(at)` | past ISO timestamp | type names at that moment | `invalid` (not in the past), `unavailable` |
| `queryEntitiesAt(at, query)` | past ISO timestamp, query as `queryEntities` without `offset`, `attrs` and `hasAttr`, which are ignored | entities as they were at that moment | `invalid`, `unavailable` |
| `subscribeEntities({ type, ids }, onEvent)` | optional type or entity IDs, callback | `unsubscribe()`; events `{ type: 'update', entityId, attributes: { [name]: attribute } }` with the changed attributes, and perhaps others that didn't change | via `{ type: 'error', error }`; after an error no further events arrive |
| `getLiveUpdateHealth()` | — | `{ status: ok \| unavailable \| not_configured, state, detail }`: whether live updates can be delivered; `state` is the backend's state (`active`, `connecting`, `waiting_for_identity`, `not_configured`, `stopped`, `subscription_failed`, …) and `detail` its reason | `unavailable` |
| `getPrefixes()` | — | `{ prefixes: [{ prefix, namespace }], detail }`: the prefixes the configured JSON-LD context defines (terms whose IRI ends in `/` or `#`); an empty list without a configured context, and with `detail` saying why when it can't be read | `unavailable` |
| `getValueHints({ entityType, attribute })` | entity type and attribute | `{ hintType: enum \| range \| datatype \| none, values, minimum, maximum, minimumExclusive, maximumExclusive, datatype, units, detail }`: allowed values and range from the data model, and `units`, the unit codes it allows for the attribute (empty when it names none). `none` when nothing is known or it can't be read, and then `detail` says why | `unavailable` |
| `getUnits()` | — | `{ source: knowledge \| built_in, units: [{ code, symbol, name }], detail }`: the units to offer for `unitCode`, UN/CEFACT common codes: those the knowledge describes, else a built-in list of common ones | `unavailable` |

**Query expression (`q`).** The operators `==`, `!=`, `>`, `>=`, `<`, `<=`, `~=` (regular expression), `!~=`, `attr` (exists) and `!attr` (does not exist), combined with `;` (and, binds tighter) and `|` (or) and parentheses. Paths: `attr`, `attr.subAttribute`, `attr[key]` (member of an object value). Values: `"text"`, numbers, `true`/`false`, ranges `1..5`, lists `"a","b"`, unquoted identifiers or dates. Relationships compare their `object`, list and language attributes match if any element matches. A pattern for `~=` and `!~=` is the text as written, also unquoted: `serial~=20` finds `M20-A`, and `serial~="M","Z"` matches either. A syntax error rejects the query as `invalid` with the position.

**Live updates.** A screen subscribes while it shows live data and polls `getLiveUpdateHealth()` to show whether updates work: `active` is working, `connecting` and `waiting_for_identity` (the backend's service identity has no token yet) are connecting, anything else is unavailable with `detail` as the reason, such as `not_configured` (sign-in is on and no service client is set). The stream ends with `unauthorized` when the operator has no read role (the backend's message names the roles) or their session ended. After an `error` event it checks again after 1, 2, 5 and 10 s and resubscribes once live updates work again.

**Short names.** The UI shows http(s) IRIs as `prefix:local`, with prefixes from `getPrefixes()`, a fixed list of well-known vocabularies and names it derives per namespace; it expands typed short names before calling the data source. The data source itself always takes and returns full IRIs.

**Mock specifics.**

- *History:* sensor `value` attributes have a value every 5 minutes and machine `status` attributes one every 2 hours, for the 7 days before the mock data was created and up to now. They are computed on demand from the entity ID and the time, so they are the same on every load. Other attributes have no history.
- *Time-shift is an approximation:* the mock knows when entities were created (seed entities: long ago; imported ones: at import) and deleted (seed: one sensor and one camera deleted a day earlier; plus deletions in the session). For a past moment it hides entities created later, includes entities deleted later, and takes `value`/`status` from the history; all other attributes show their current values, and attribute edits are not versioned.
- *Live updates:* every 5 s divided by the playback speed of the mock data controls, sensor values change slightly (the subscribed entities, or three sensors per interval in turn). The controls' *Live entity updates* setting, or a failure of the `entities` area, makes live updates unavailable.
- *Search limit:* the controls' `searchCap` makes entity and alert searches stop after that many items and say so, as the backend does on a large installation. Off by default.
- *Import from URL:* the mock makes no network requests. It serves these sample documents and reports every other URL as `unavailable`:
  - `https://samples.example.org/ngsi-ld/line-d.json`: a new production line with a machine and a sensor (created);
  - `https://samples.example.org/ngsi-ld/machine-names.json`: new names for two laser cutters (updated);
  - `https://samples.example.org/ngsi-ld/incomplete.json`: an entity without a type (the preview reports it).
- *Value hints:* machine `status`, `operatingMode` and `machineType`, and line `shifts`; a range for sensor `value`, and a data type for machine `manufacturer`.
- *Prefixes:* the configured context defines `samples` for `https://samples.example.org/ngsi-ld/`.
- *Sub-attribute history:* a sub-attribute's history is its current value at its observation time, if that falls in the range.

## alerts — implemented

| Operation | Input | Result | Errors |
|---|---|---|---|
| `listAlerts({ status, severity, environment, service, text, sort, page, pageSize })` | status(es) (default `open`, `ack`), severity(ies), environment, service, free text (ID, resource, event, text, value, service), `sort`: `severity` (default: most severe, then newest) or `time` (newest first), page (from 1) and page size (default 50) | `{ alerts, total, bySeverity, page, pageSize, searchLimited?, searched? }`: one page of alert summaries (without history), the total number matching, and the number per severity for the same filter without the severity filter; with `text`, whether the search stopped early, and how many it looked at | `unavailable` |
| `countAlerts({ status })` | optional status filter (default: open and acknowledged) | `{ total, bySeverity: { [severity]: count } }` | `unavailable` |
| `getAlert(id)` | alert ID | alert with `history` | `not_found` |
| `applyAlertAction(id, { action, text })` | `ack`, `unack`, `close`, `open` (reopen), `shelve`, `unshelve`; optional note | updated alert with `history` | `not_found`, `conflict` (action does not fit the status, e.g. acknowledging an acknowledged alert), `invalid` |
| `listEnvironments()` | — | environment names | `unavailable` |
| `listServices()` | — | service names | `unavailable` |
| `getAlertSettings()` | — | `{ refreshIntervalS }`: the automatic refresh interval until the operator chooses another | `unavailable` |

**Alert:** `{ id, resource (entity ID), event, text, severity, status, environment, service[], group, value, origin, type, createTime, lastReceiveTime, duplicateCount, attributes }`; `getAlert` and `applyAlertAction` add `history: [{ at, type: new \| status \| note, status, severity, text, user }]`, oldest first. Statuses: `open`, `ack` (acknowledged), `shelved`, `closed` (also `expired`, `blackout`, `unknown` from an alert manager). Actions: `ack` open → ack, `unack` ack → open, `shelve` open/ack → shelved, `unshelve` shelved → open, `close` open/ack/shelved → closed, `open` closed → open. There is no bulk operation; screens apply an action to each selected alert.

**Mock specifics.** Sixteen seeded alerts on the factory's machines in the environments *Production* and *Commissioning*. In development, while the Alerts area lists alerts, a new alert is raised about every 60 s divided by the playback speed; the controls' *Raise new alerts occasionally* setting switches this off.

## dataspace — implemented

| Operation | Input | Result | Errors |
|---|---|---|---|
| `getConnection()` | — | `{ state: connected \| expired \| disconnected \| not_configured, participantId, expiresAt, credentialConfigured, sharingTier }`: `credentialConfigured` tells whether the configuration provides the credential for `connect`; `sharingTier` is the configured data-sharing tier (`minimal`, `adjacent` or `timeseries`; `null` when not configured) | `unavailable` |
| `connect({ secret })` | credential; may be omitted when `credentialConfigured` | connection (as `getConnection`) | `unauthorized` (credential rejected), `unavailable` (gateway unreachable), `conflict` (not configured) |
| `disconnect()` | — | nothing | `conflict` (not configured), `unavailable` |
| `getConnectionConfig()` | — | `{ configured, gatewayUrl, keycloakUrl, registryUrl, realm, clientId }`: addresses with any password masked, the client in use; never a secret, key or token | `unavailable` |
| `listPeers()` | — | `[{ id, name, capabilities[], accessLevel }]` compatible participants; `accessLevel` is `standard`, `elevated` or `restricted` (see `getAccessLevels`), or `null` when it couldn't be read | `unavailable` (also when not connected) |
| `getAccessLevels()` | — | `{ peers: [{ peerId, name, accessLevel \| null, approved[], error }], counts: { standard, elevated, restricted, unknown } }`: from what each peer may access here, `elevated` with any capability approved for it, else `restricted` with any denied, else `standard`; a peer whose access can't be read is `unknown`, with the reason | `unavailable` (also when not connected) |
| `getPeerCapabilities(peerId)` | peer ID | `{ peerId, name, atPeer: [{ capability, status }], here: [{ capability, status }] }`: what this factory may access at the peer, and what the peer may access here; `status` is `granted`, `denied` or `default` | `not_found`, `unavailable` (not connected) |
| `listCapabilityRequests()` | — | `[{ id, requesterId, capability, purpose, requestedAt, status: pending \| approved \| denied, note, decidedAt }]` incoming requests, pending first, then newest first | `unavailable` (also when not connected) |
| `decideCapabilityRequest(id, { approved, note })` | decision and optional note | updated request; approving grants the capability to the requester (`here` shows `granted`) | `conflict` (already decided; the message names the decision), `not_found` |
| `setCapabilityPolicy({ peerId, capability, action })` | `action`: `grant`, `deny` or `reset` (back to default) for what the peer may access here | nothing | `invalid` (unknown action or capability), `not_found` (unknown peer), `unavailable` (not connected) |
| `resolveNames(ids)` | registry IDs of participants | `{ [id]: name }`; unknown IDs are omitted | `unavailable` |
| `resolveBuilders(machineIds)` | machine entity IDs | `{ [machineId]: builderName }`; machines without a known builder are omitted | `unavailable` |
| `resolveMachines(machineIds)` | machine entity IDs | `{ [machineId]: assetName }` from the registry's asset records; machines it doesn't name are omitted | `unavailable` |

**Capabilities and tiers.** `twin:direct` (the machine entity), `twin:adjacents` (linked components) and `twin:history` (signal history). The data-sharing tier is deployment configuration: `minimal` shares `twin:direct`, `adjacent` adds `twin:adjacents`, `timeseries` adds `twin:history`.

**Connection changes.** After a successful `connect` or `disconnect` the data facade raises `CONNECTION_CHANGED` (`onDataEvent` in `src/data`); views showing the connection pass it to `useData` as `refreshOn` and reload at once. A backend adapter gets this for free.

**Mock specifics.** Connected by default with participant `participant-plant-north`, a session of 8 hours (expired once past) and the tier `minimal`. The credential is `plant-north-secret` unless the controls' *Configuration provides the dataspace credential* is set; *Dataspace gateway reachable* off makes `connect` fail as `unavailable`. A connection state preset in the controls applies until the operator connects or disconnects. Four peers (the machine builders of the factory's machines), seeded policies, and five capability requests (three pending, one from a service company that is not a peer).

## knowledgeBase — the machine manuals

The documents the agent searches during a round: manuals, procedures and specification sheets of the operator's realm. The backend chooses the realm (its `KEYCLOAK_REALM`); no operation names one. Factory-Admin or a tenant superuser may change them, Factory-Reader reads and searches them (`useManualsAccess` in `src/app/session.jsx`). The documents are indexed by section, with their tables and figures; a document name is unique.

| Operation | Input | Result | Errors |
|---|---|---|---|
| `listDocuments()` | — | `[{ name, status: queued \| processing \| done \| failed, uploadedAt, size?, chunks, description, error, jobId, progress }]` newest first; `progress` (0–1) while ingesting, `error` when failed; `size` where known (the mock) | `unauthorized`, `unavailable` |
| `uploadDocument({ file })` | `file`: `{ name, type, size, dataUrl }` read in the browser; PDF, Word (`.docx`), PowerPoint (`.pptx`), HTML or Markdown by extension and MIME type, at most 45 MB | `{ jobId }`; the document is listed at once with status `queued` | `invalid` (type or size, with the reason), `conflict` (the mock: name exists; the backend: the same content is being ingested), `unauthorized` |
| `getIngestJob(jobId)` | job ID | `{ jobId, name, status, progress, error, chunks }`; screens poll it every second until `done` or `failed` | `not_found` |
| `updateDescription(name, description)` | document, text | nothing | `not_found`, `unauthorized` |
| `deleteDocument(name)` | document; also removes a failed or running ingestion | nothing | `not_found`, `unauthorized` |
| `query({ text, limit })` | test question; `limit` 1–20 passages (default 8) | passages `[{ document, location, text, score }]`, most relevant first, as the agent would find them; `location` is a page or section, `score` 0–1; empty when nothing matches | `invalid` (empty question, a limit out of range), `unavailable` |

**Mock specifics.** Seeded manuals, procedures and specification sheets for the factory's machines, including one failed ingestion. Ingestion advances in five steps of 0.8 s (divided by the playback speed); a file whose name contains `corrupt` fails at 60 %. Markdown files are split into passages at their headings (location `section <heading>`); other files yield one passage from their name, since the mock does not parse PDF or Word. Retrieval ranks passages by the share of question terms they contain (deterministic).

## system — implemented

| Operation | Input | Result | Errors |
|---|---|---|---|
| `getHealth({ fresh })` | `fresh`: check anew instead of returning a cached result | `{ overall, checkedAt, checks: [{ id, label, status, latencyMs, detail }], access: [{ id, label, status, detail }], models: [{ name, role, provider, available }] }`; `models` lists the models in use (`role` is `agent`); statuses `ok`, `degraded`, `error`, `unknown`, `not_configured` (no such service set up here, such as no dataspace: neutral, and never part of `overall`); overall is `degraded` when some and `error` when all checks fail. The checks are availability, independent of the operator; `access` (`broker_read`, `broker_write`, `mqtt_read`) is what the operator who asks may do, checked with their own token; machine events run on the service identity, so they appear only as the `machine_events` check, `ok`, `no_role`, `refused` (a role the broker refuses: likely a misconfiguration), `not_signed_in` or `unknown`, and never changes `overall` | `unavailable` |
| `getServiceSettings()` | — | `[{ key, label, value, deploymentValue, changed, editable? }]`: the address in use, the deployment's address, and whether an operator override is in use. On the mock source, the context broker, time-series store, message broker and alert manager. On the backend source, every service, read-only with `editable: false` | `unavailable` |
| `saveServiceSettings(changes)` | `{ [key]: address \| null }`; `null` (or the deployment value) resets to the deployment value. Addresses are URLs with scheme `http`, `https`, `ws`, `wss` or `mqtt`. On the mock source only | settings (as `getServiceSettings`) | `invalid` (with the reason; nothing is saved), `conflict` (on the backend source, always) |
| `listAllowedContexts()` | — | `{ contexts: [{ url, source: core \| built_in \| deployment \| added, removable, label }], editable, mayChange, changeRole, detail }`: the JSON-LD contexts an imported entity may name; an entry ending in `/` allows every context below it. `label` names a core or built-in one, such as `schema.org`. `editable` is false without a memory database; `mayChange` is false unless the signed-in operator has `changeRole` (`Factory-Admin` on the platform's client); `detail` says when the added ones can't be read | `unavailable` |
| `checkContext(url)` | a context's URL | `{ risks: [string] }`: what allowing it risks beyond trusting its owner, such as plain http or an address inside the network | `invalid` (not a plain http(s) URL), `unauthorized` (not `changeRole`) |
| `allowContext(url)` | a context's URL | the list (as `listAllowedContexts`) | `invalid` (not a plain http(s) URL, or allowed already), `unauthorized` (not `changeRole`), `unavailable` (no memory database) |
| `removeAllowedContext(url)` | a context added here | the list (as `listAllowedContexts`) | `not_found` (not among the added ones), `unauthorized` (not `changeRole`), `unavailable` |

**Mock specifics.** Nine dependency checks with fixed latencies, the manuals' (`manuals`) among them. Checks of services with a setting report the address in use in `detail`; a host under the reserved `.invalid` domain does not answer, to show a failing dependency. Failures injected for `entities`, `alerts`, `knowledgeBase` or `dataspace`, or an unreachable gateway in the controls, fail the matching check. Overrides are kept in the mock store.

## streaming — implemented

Read-only: the Flink cluster, its jobs and the health of stream processing, a job's backpressure, and Kafka
consumer lag. Each operation reads its own sources, so one can fail while the others answer.

| Operation | Input | Result | Errors |
|---|---|---|---|
| `getFlinkOverview({ fresh })` | `fresh`: read anew instead of the reading of the last seconds | `{ checkedAt, flinkUrl, version, cluster: { taskmanagers, slotsTotal, slotsFree, taskmanagerList: [{ id, slots, freeSlots, cpuCores, memory: { processBytes, flinkBytes, taskHeapBytes, managedBytes, networkBytes } }], deployments, pods }, health: { status, reason, core, validation }, jobs: [{ id, name, state, startTime, durationMs, tasksTotal, tasksRunning, role }], finishedJobs, problems }`. `health.status` is `unhealthy` while the Core Services job does not run, `healthy` when it and the SHACL validation run, else `degraded`; `reason` says why. `jobs` are those not finished, and the last of a name with none active; `role` is `core`, `validation` or absent; `finishedJobs` counts the others. `deployments` and `pods` are null when the Kubernetes API can't be read, and `problems` says why | `unavailable` (Flink not configured or not reachable; `details.probe` is the address tried) |
| `getJobBackpressure(jobId, { fresh })` | a running job's id | `{ jobId, level, checkedAt, vertices: [{ id, name, parallelism, level, ratio, busyRatio }] }`; levels `ok`, `low`, `high`, `unknown` (no sample yet); `level` is the worst vertex's; vertices most backpressured first | `not_found` (Flink doesn't know the job), `unavailable` |
| `getKafkaLag({ fresh })` | as `getFlinkOverview` | `{ checkedAt, bootstrap, health: { status, behind: [{ topic, kind, name, lag }] }, grace: { minRecords, samples, stalenessS }, topics: [{ topic, partitions, endOffset, consumers: [{ kind, name, lag, behind, ambiguous? }] }], problems }`: every KafkaTopic resource in the platform's namespace; `kind` is `group` (committed offsets) or `flink` (what a running job's Kafka sources read); consumers with lag first; `behind` when the lag against the topic's end `grace.stalenessS` seconds earlier was at least `grace.minRecords` in `grace.samples` readings in a row; `health.status` is `degraded` while any consumer is behind, else `healthy`; `ambiguous` when Flink's name for the topic fits more than one; `problems` says when Flink's jobs could not be read | `unavailable` (Kafka not configured or not reachable, or the topics can't be listed; `details.probe` is the address tried) |

**Mock specifics.** A cluster of two TaskManagers with Core Services and the SHACL validation running, and ten of
the platform's topics. The development controls stop Core Services or the validation, make Flink or Kafka
unreachable, put backpressure on Core Services and lag on `iff.alerts` and the validation.

## kms — implemented

KMS packages for the platform's deployer Job: what the validation (Flink) holds, the uploaded packages, and the
record of every action. The validation is deployed and undeployed (role `kms-admin`); a package's main model is
imported into the Data Explorer (`Factory-Admin` or `kms-admin`, who may also upload).

| Operation | Input | Result | Errors |
|---|---|---|---|
| `getKmsState()` | — | `{ enabled }` only when KMS deployment is off; else `{ enabled, role, mayDeploy, mayImport, importRoles, targets: [{ target, deployed: { name, version, digest } \| null, busy: { holder, since } \| null }], packages: [{ name, version, format, digest, size, uploadedBy, uploadedAt }], actions: [action], problems }`; `targets` holds the `validation` only; `actions` are the latest 50, newest first, each ended one with its outcome even when nobody read its progress; `problems` says what of the platform could not be read | `unavailable` |
| `uploadPackage({ name, dataUrl })` | a `.kms.zip` as a data URL | the package as listed, with its `verification` and `preparation`, and `file`; the same content again is listed once. A new package is checked and built (prepared) once: the upload starts the deployer's `verify` Job (recorded as action `package`/`verify`), unless the package has a verdict and a build for the deployer's current build key, or a check runs; if the Job can't start, the package stays `unverified` and `message` says why | `unauthorized` (no role), `invalid` (not a KMS package; the message names why), `conflict` (KMS deployment off) |
| — | each listed package's `verification` | `{ status, sdk, problems: [{ severity, message, file?, focus? }], truncated, message }`; `status` `verifying`, `verified`, `rejected`, `unverified` (no verdict for the deployer's current SDK; deploy still works, its Job checks once) or `failed` (the check could not run; `message` says why). From XANA's record: the newest verdict (verified or rejected) stays while the package is checked again | — |
| — | each listed package's `preparation` | `{ status, build, message }`; `status` `preparing` (its verify Job runs), `ready` (built for the deployer's current build key `build`), `not_prepared` (no build for that key: a deploy builds itself) or `failed` (the latest preparation for that key built nothing; `message` says why; offered again). When the deployer's build key changes (ConfigMap `kms-deployer-prepared`), XANA prepares the packages again by itself, the newest first, one at a time, never while another action runs or a Lease is held (recorded with `requestedBy` `xana`) | — |
| — | each listed package's `decision` | what a deploy of a `ready` package does, known before any Job: `unchanged` (its build's validation fingerprint, from its `kms-deployer-prepared` entry, is the running one in `shacl-validation-fingerprint`; the deploy still replaces a validation that does not run all its tasks), `replace`, or `first` (no validation runs); `null` when not ready or the running fingerprint can't be read. The deploy dialog shows it at once: Deploy needs no dry run, which stays an option | — |
| `removePackage(digest)` | an uploaded package's digest | `{ removed: { name, version, digest } }`: the package is off the list; its actions stay in the record, and the removal is one of them (`target` `package`, `action` `remove`, ended at once). Nothing else changes: not the validation, not the imported entities | `unauthorized` (the upload role is needed), `not_found`, `conflict` (the validation runs it, or an action with it has not ended), `unavailable` (whether the validation runs it can't be read) |
| `startAction({ target, action, digest, dryRun })` | `validation` with `deploy` (and the package's `digest`) or `undeploy`; `model` with `import` (and a `digest`); `package` with `verify` (and a `digest`: verify again, never a dry run); `dryRun` defaults to true. Deploy and import are refused (`conflict`) for a package whose verification `rejected` it or is still `verifying`; an `unverified` or `failed` one goes ahead, its Job checks it once | the action: `{ job, target, action, dryRun, package, requestedBy, requestedAt, outcome, exitCode, result, finishedAt, state, steps, log }`, `state` `pending` | `unauthorized`, `invalid` (an action the target has not), `not_found` (no such package), `unavailable` (the platform refused the Job: not listed in its `kmsDeployer.callers`, or no deployer), `conflict` |
| `getAction(job)` | an action's `job` | the action as above; `state` `pending`, `running` or `finished`; `steps: [{ step, status, at, reason }]` with `status` `started`, `completed` or `failed`; `log` the deployer's lines; `phase` `pending`, `running`, `catching_up` (a deploy whose validation runs the new package, while its re-snapshot and catch-up go on in the same Job and its Lease stays held) or `finished`; `deployed` its first `catching-up` progress line, `progress` the newest (`{ phase, validation, job, step, steps }`), `resync` the newest resync step `{ step, steps, name, status }`; once finished, `outcome` (`succeeded`, `failed`, `invalid`, `rejected`, `busy`, `precondition`), `exitCode` and the deployer's `result` (`model` counts `entities`, `create`, `update` of an import; `validation.decision` `unchanged` or `replace`; `lease` for busy) | `not_found`, `conflict` |

**Mock specifics.** The validation holds `example 0.9.0`, `example 1.0.0` is uploaded and the record holds one
earlier dry run. A file is a package when named `<name>-<version>.kms.zip`. An import creates 14 entities the first
time and updates them after. An action advances one step each time it is read. The development controls turn KMS
deployment off, take `kms-admin` or both roles away, make a target busy, or make real actions on a target fail.

## users — implemented

The realm's users, managed by a tenant superuser (the session's `mayManageUsers`): the three role sets XANA assigns,
and nothing else, a temporary password handed over once, and the record of every change and refusal. Every
operation needs the realm role `Tenant-Admin` of the signed-in operator; the backend checks it before it asks the
identity provider anything. A user who holds it, the caller included, is listed with `tenantAdmin` and can't be
changed here; neither can a user who holds a role of `realm-management`, such as the installer's realm user. Both are
listed with `readOnly`.

| Operation | Input | Result | Errors |
|---|---|---|---|
| `listUsers({ search, first, max })` | `search` over username, names and e-mail; `first` the offset, `max` the page size (25 by default, at most 100) | `{ configured, reason, roleSets: [{ id, name, roles: [{ role, client, label }] }], users: [user], total, more, first, max }`; `configured: false` with the `reason` (the user management client is not set up, or sign-in is off) and nothing else; `roleSets` are Factory-Admin (`Factory-Admin` on `scorpio` and `fuseki`), Factory-Reader (likewise) and KMS deployer (realm role `kms-admin`, `client` null); a user is `{ id, username, firstName, lastName, email, enabled, passwordChangePending, tenantAdmin, readOnly, roleSets: [{ set, status, missing: [label], inherited: [label] }] }`, `status` `held`, `partial` (naming the `missing` roles as they read, such as `Factory-Admin on fuseki`) or `none` by the user's own roles, `inherited` the roles the user has only through a group or another role; service accounts are not listed; `more` when another page follows | `unauthorized` (no session, or not a tenant superuser), `unavailable` |
| `createUser({ username, firstName, lastName, email, roleSets })` | all four fields required; `roleSets` the sets' `id`s | `{ user, temporaryPassword }`: the user, enabled, with a password change pending; the temporary password is in this answer only; the user sets a new password at their first sign-in, on the identity provider's sign-in page | `invalid` (a field empty or not valid, or an unknown role set; the message names it), `conflict` (the username or e-mail is taken, a role missing in the realm, user management off), `unauthorized`, `unavailable` |
| `setUserRoles(id, roleSets)` | the sets the user shall hold, exactly | `{ user, notice }`: the user as listed, roles outside the sets kept; `notice` (or null) says what the superuser must know though the change stands, here that a group or another role still gives a role | `invalid`, `conflict` (a tenant superuser, or the caller), `not_found`, `unauthorized`, `unavailable` |
| `disableUser(id)` / `enableUser(id)` | a user's `id` | `{ user, notice }`; disabling keeps the role sets and ends the user's sessions; `notice` says when those at the identity provider could not be ended | `conflict`, `not_found`, `unauthorized`, `unavailable` |
| `resetUserPassword(id)` | a user's `id` | `{ user, temporaryPassword, notice }`, the password in this answer only, `notice` as for disabling; the old password stops working, the user's sessions end, a password change is pending | `conflict`, `not_found`, `unauthorized`, `unavailable` |
| `deleteUser(id, { confirm })` | `confirm`: the user's username, as typed | nothing | `invalid` (no or another username confirmed: nothing is deleted), `conflict`, `not_found`, `unauthorized`, `unavailable` |
| `listUserActions()` | — | `{ actions: [{ at, operatorId, operatorUsername, targetId, targetUsername, action, setsBefore, setsAfter, rolesGranted, rolesRemoved, outcome, message }], detail }`: the latest 50, newest first; `action` `create`, `roles`, `disable`, `enable`, `reset_password` or `delete`; `setsBefore`/`setsAfter` role set ids; `rolesGranted`/`rolesRemoved` every role mapped and unmapped, as they read (`Factory-Admin on scorpio`); `outcome` `succeeded`, `failed` or `refused`; never a password; `detail` says why there are none, such as no memory database | `unauthorized`, `unavailable` |

**Mock specifics.** 31 users: the signed-in `operator` and `installer` are tenant superusers, `john.smith` holds
Factory-Reader, `mary.smith` Factory-Admin on `scorpio` only (partial) and `Factory-Writer`, `lena.weber` is
disabled, `tom.berg` has a password change pending, `rosa.team` has Factory-Reader only through a group, and 24 workers (`worker-01` to `worker-24`) hold Factory-Reader. Without sign-in, user
management is not configured. The development controls take Tenant-Admin from the signed-in operator, turn user
management off (no admin client), make the identity provider unreachable for everything but the record or keep it from ending sessions, or leave
the record without a memory database.

- **Entity data with a message:** `sendConversationAct` with `entities` (an `inform` or a `request` only; another act with `entities` fails as `invalid`) first sends their data, all values and active alerts, as a file message of its own (`entities.json`), under `twin:direct` for the machine alone and `twin:adjacents` otherwise, then the text. The backend source always passes `entities`, an empty list when none are given, and `confirmation` as `{ digest, carry_over }`; a refusal's details come back in interface terms (`confirmationNeeded`, `preview.approvalNeeded`, `refused`). Only the run's machine and the entities linked to it can go (others fail as `invalid`). Nothing goes out, and no access changes, before the operator confirmed exactly that data:
  - Without `confirmation` it fails as `conflict` with `details: { confirmationNeeded: true, preview }`, `preview` being `{ receiver: { id, name }, capability, label, tier, entities, files, access, approvalNeeded, digest }`: what would go, to whom, under which tier, and whether the machine builder's access (`access`, as the gateway reports it) needs an approval for it. Screens show it in a dialog and send again with `confirmation: { digest, carryOver }`, `digest` from the preview.
  - A `digest` that doesn't match what would go now (other entities, another machine builder, another access) fails the same way, with the current `preview`.
  - Data the deployment's tier (`DATA_SHARING_POLICY`) excludes fails as `conflict` with `details: { refused: 'tier', tier, capability }`, data the machine builder is denied with `details: { refused: 'denied', capability }`, both before anything is sent, with or without a confirmation; the message says why.
  - When `approvalNeeded`, the send approves the capability for this machine builder and takes the approval back after it, unless `carryOver` is true: then it stays for later support requests to that machine builder. It is taken back also when the files or the text fail. `auto` and `approved` access is left as it is.

  The data step is a `policy_check` with `entities`, `messageId`, `filesUrl` (a copy of exactly what was sent; instead `copyNotKept`, the reason, when the copy is above 50 MB) and `approval` (`unchanged`, `taken_back`, `kept` or `take_back_failed`, which the decision says in words); a grant's step has the same files. A suggestion of the incident agent may carry `entities`; using it still goes through the confirmation. The mock behaves the same: a run's related entities are the seeded entities one relationship away from its machine, in either direction; its tier is `minimal`, so only the machine's own data goes and related entities are refused naming the tier, and its access comes from the mock's dataspace policies (the machine's own data is `auto` by default).
