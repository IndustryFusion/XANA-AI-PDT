# Design: One session per operator

## Context

See proposal.md for the motivation. Today one in-memory session object (password grant on the platform's public
client `scorpio`) is created at startup, and its `token` is handed as a callable to every long-lived service: the
context broker client, live updates, attribute history, the ontology source, the agent's context, health, KMS and the
dataspace connection's company id. Sign-in hooks start live updates, wake the machine watch and tell the gateway
connection. Triggered work takes "the service identity, or else the signed-in operator". Routes under `/api` and the
streams `/api/ngsi/ws` and `/ws/run/{id}` have no access check; the explorer, KMS and health gate on the one session's
roles.

The single-process constraint stays: `architecture.md` already states the in-memory run manager is enough for one
process, and the chart runs one backend replica.

## Goals / Non-Goals

**Goals:**

- A request knows its operator, and everything it does uses that operator's token and roles.
- Several operators work at once, with independent sign-in, refresh and sign-out.
- Unattended work has exactly one identity, the service client.
- A contract that `tenant-user-management` builds on: the requesting operator (subject, username, realm and client
  roles, token) available to any route through one dependency, which refuses with 401 when there is none.

**Non-Goals:**

- Sessions across restarts or across replicas; verifying token signatures (the backend still only reads claims of
  tokens it fetched itself over its own connection to the provider, see gh-21 "Other decisions"; OpenID Connect allows
  this for an ID token received directly from the token endpoint).
- Per-operator ownership of runs, incidents, conversations or the dataspace connection.

## Decisions

### 1. Sessions in backend memory, keyed by an opaque cookie

At the end of the sign-in (decision 9) the backend creates a session (tokens, refresh task, last use) under a random
256-bit identifier and sets it as cookie `xana_session` (HttpOnly, SameSite=Strict, Path=/, Secure when the request reached the UI over HTTPS, i.e.
the scheme the UI's proxy forwards). Tokens never leave the backend. Sessions are kept in a dictionary of at most 200;
signing in beyond that ends the least recently used one. A sign-in from a browser that already holds a session ends the
old session once the new one is granted; the start of the sign-in, a navigation from XANA's own page, still carries
the Strict cookie, so the backend notes the old session there, as the return from the provider's site doesn't.

Alternatives:

- *Give the browser the access token* (bearer header from the UI): tokens in JavaScript reach any XSS, refresh moves to
  the browser, and the public client's refresh token would sit in browser storage. Rejected.
- *Signed, self-contained cookie* (tokens encrypted in the cookie): no server state, but tokens exceed cookie size
  limits and revocation at sign-out needs a deny list anyway.
- *Sessions in the memory database*: survives restarts, but stores refresh tokens at rest (gh-21 decision 3C was
  rejected for the same reason) and is not needed for one process.

### 2. A per-request operator, without rewiring every service

A dependency on the `/api` routers (and the two WebSocket handlers) resolves the cookie to a session, refuses with 401
if there is none (only when sign-in is on), and places the operator in a request-scoped context variable. The token
callables handed to the broker, history, ontology, health, KMS and agent read "the current operator's token" from that
context variable instead of a global session. Code running outside any request (startup, the machine watch, live
updates, the event worker, the inbox poller) has no current operator and so gets no operator token by construction.

Operator-started rounds of a run run in tasks the run manager schedules, so they don't inherit the request's context
reliably. The run manager records, per round, the session that started it (start, clarify, confirm, reopen) and the
round looks the token up from that session while it is valid; when the session has ended the round gets no token,
which is today's behaviour with nobody signed in.

Alternatives:

- *Pass the operator explicitly through every service call*: clearest, but touches every client signature for no
  behavioural gain; the context variable keeps the change contained and is easy to test.
- *One service-object instance per session*: multiplies broker clients and caches per operator.

### 3. Which routes require a session

With sign-in on: everything under `/api` and `/ws/run/{id}`, except `GET /api/auth/config`, `GET /api/auth/status`
(answers "not valid" without a session), and the sign-in's `GET /api/auth/login` and `GET /api/auth/callback`
(decision 9). `/events/*` keep the webhook secret,
`/internal/kms/*` the deployer's projected token, `/healthz` stays open for the kubelet. With sign-in off nothing
changes.

Alternative: *protect only the routes that change something* (the minimal fix): reads would still expose factory data
with nobody's token, and the UI would show data to a browser that never signed in. Rejected.

### 4. CSRF: SameSite=Strict plus a fixed request header

SameSite=Strict keeps the cookie off cross-site requests. It does not cover same-site but cross-origin pages (another
app on a sibling subdomain of the same registrable domain), which IndustryFusion installations commonly have. So every
non-safe request, the sign-out included, must carry `X-XANA-Request: 1`. The sign-in is a pair of browser navigations
(decision 9), which can't carry a header; login CSRF is prevented there by the `state` bound to the browser's sign-in
cookie. A browser sends a custom header
cross-origin only after a CORS preflight, which the backend doesn't grant to foreign origins. The WebSocket handlers
keep their origin check (live updates already refuse foreign origins) and additionally need the cookie.

Alternatives:

- *Synchronizer token* (a CSRF token per session, sent back in a header): equivalent protection here, with more moving
  parts; the fixed header is enough while the backend allows no foreign origin.
- *SameSite only*: leaves the sibling-subdomain case open.

### 5. Background work uses only the service client

The machine watch, triggered runs (events and alerts) and the shared live-updates subscription take the service
identity's token, and nothing else. The fallback "or else the signed-in operator" is removed: with several operators
there is no "the" operator, and a run must not act as whoever happened to sign in last. Without a service client, the
machine watch and live updates report `not_configured` with the reason; webhook events are still accepted and their
runs carry no token, so a broker that requires one shows the source as unavailable in the run.

The platform gets the client by default: the DigitalTwin change `gh-1414-keycloak-xana-user-management` (IndustryFusion/DigitalTwin#1415) creates a confidential
client `xana` with a service account that holds the `scorpio` client roles `Factory-Reader` and `Subscriber`
directly. `Factory-Reader` lets it read and passes the MQTT broker's check; `Subscriber` is needed because the context
broker allows creating, renewing and deleting a subscription only to `Subscriber` or `Factory-Admin` (measured on k3d:
with `Factory-Reader` alone, reading and listing answer 200 and creating a subscription 403, so live updates and machine
events cannot start). It does not get `Factory-Admin`, which would let it change data. It must not rely
on the realm's `factory-admin` client scope, whose hard-coded role mapper is the reason `kms-deployer` tokens carry no
Factory role on clusters where the mapper's role is empty. Its secret is `keycloak-client-secret-xana` (key
`CLIENT_SECRET`) in the platform namespace, which XANA's chart already names as a commented lookup; this change makes
the lookup active and defaults the ID to `xana` when the Secret is found.

Alternatives:

- *Last signed-in operator with a read role*: keeps installs without the client working, but runs act as a random
  person and stop when they sign out. Rejected.
- *Live updates with one subscription per operator*: exact per-operator rights at the broker, but one broker
  subscription and MQTT topic per session. The stream is already gated per operator by the read role, and the
  service client reads the same data a reader may. Rejected.

### 6. Live-update stream gating

The shared subscription delivers every change; `/api/ngsi/ws` forwards changes only to sockets whose session is valid
and whose operator has Factory-Admin or Factory-Reader, and closes a socket when its session ends. Sign-out no longer
deletes the subscription.

### 7. UI

The HTTP layer sends `credentials: 'same-origin'` (the UI and backend share the origin through the UI's proxy and the
development server's proxy) and the request header on non-safe requests. Any 401 from a route that needs a session
moves the shell to the sign-in screen, keeping the requested screen. No token handling in the browser.

So a 401 has to mean "no valid session" and nothing else: a signed-in operator who lacks the role a request needs
(the KMS area's `kms-admin`, or `Factory-Admin` or `kms-admin` for an upload) is refused as `unauthorized` with 403,
as a reader's change of the data already is, and stays signed in. A 401 from a service behind the backend still
arrives as `unauthorized`, which is why the gate checks the session before it acts (`backend/run-api`, *Stable error
kinds*).

### 8. XANA ends its own sessions: 8 hours idle, 24 hours at most

Operators first signed in through the platform's client `scorpio`, which has `offline_access` among its default
scopes, so the refresh token was an offline token that Keycloak's SSO session limits (`ssoSessionIdleTimeout`,
`ssoSessionMaxLifespan`) don't reach. Since decision 9 they sign in on the dedicated client `xana-operator` without
`offline_access`, so Keycloak's maximum now ends a session's refreshes after 24 hours. Its idle limit still never
does: the backend refreshes every session in the background whether its operator is working or not (decision 1), and
each refresh counts as activity for Keycloak. So the backend enforces both limits itself, as the line that knows
what activity is, with Keycloak's maximum as a second line:

- `SESSION_IDLE_TIMEOUT_S`, default 28800 (8 hours), and `SESSION_MAX_LIFESPAN_S`, default 86400 (24 hours): the
  values the platform realm gets for `ssoSessionIdleTimeout` and `ssoSessionMaxLifespan` (DigitalTwin change
  `gh-1414-keycloak-xana-user-management`), so an operator meets the same limits in XANA as in the platform's other UIs.
  Both must be positive and idle must not exceed the maximum; otherwise the backend doesn't start. There is no "0 =
  off": an unlimited session is exactly what this decision removes.
- Idle is the time since the last request carrying the session that needs one (every route behind the session
  dependency, and the WebSocket handshake). The session status does not count: the UI asks it every minute, so an
  open but forgotten tab would keep a session alive for ever. The session's own refresh does not count either. The
  maximum counts from the sign-in.
- Expiry is checked lazily on every resolution of the cookie (any request, the status included) and in the
  background: the refresh task sleeps at most until the next limit, and once a limit is reached it ends the session
  instead of refreshing it. Ending is the sign-out path: the refresh stops, the tokens are dropped, the provider is
  told to end the refresh token, the live stream closes with 4401.
- The backend remembers, for the last 200 ended sessions, which limit ended them, by the cookie's identifier. The
  next request with that cookie is refused with 401 `unauthorized`, `details.reason` `session_idle` or
  `session_expired`, and clears the cookie; the status, asked with that cookie, says the same, so that the UI can tell
  the operator why they have to sign in again.

Alternatives:

- *Rely on Keycloak alone*: the client without `offline_access` (decision 9) bounds the refresh token by Keycloak's
  maximum, but not idleness, which the background refresh hides. Kept as the second line, not the only one.
- *Refresh only on demand* (when a request finds the token old): makes Keycloak see idleness, but its idle limit is
  then the refresh token's, which for an offline token is the offline idle timeout (30 days by default). Rejected.
- *Count the status poll as activity*: simpler, but a tab left open would never time out. Rejected.

### 9. Sign-in at the identity provider: authorization code flow with PKCE on a dedicated client

Operators no longer type their password into XANA. `GET /api/auth/login` redirects the browser to Keycloak's
authorization endpoint; Keycloak's own page takes the password, runs its brute-force protection and any required
action (such as `UPDATE_PASSWORD` for a temporary password), and sends the browser back to `GET /api/auth/callback`
with a code, which the backend exchanges for tokens. From there the session is created exactly as before: the steps
after sign-in, the cap of 200, the limits of decision 8, the cookie of decision 1.

- **Client:** a confidential client of its own, `KEYCLOAK_OPERATOR_CLIENT_ID` (default `xana-operator`, created by
  the DigitalTwin chart) with its secret `KEYCLOAK_OPERATOR_CLIENT_SECRET` (Secret
  `keycloak-client-secret-xana-operator`, key `CLIENT_SECRET`, looked up as the service client's). Standard flow only,
  PKCE `S256` required, no direct access grants and no `offline_access`: refresh tokens are bound to Keycloak's SSO
  session, so its idle and maximum times apply, and a failed refresh ends the XANA session as before.
  `KEYCLOAK_CLIENT_ID` (`scorpio`) stays: it names the platform's client whose roles the broker checks and the role
  sets of user management assign; nobody signs in through it any more. Refreshes and the provider-side sign-out use
  the operator client.
- **No password over plain HTTP:** no password reaches XANA any more, so XANA can't send or accept one over plain
  HTTP; the password goes to Keycloak's page, whose address (`KEYCLOAK_PUBLIC_URL`) is the platform's to serve with
  TLS. What plain HTTP still exposes is XANA's session cookie (not marked `Secure` then) and the sign-in code on its
  way back: `helm/README.md`'s warning says so, and outside the local environment the chart derives an `https`
  `PUBLIC_URL` when the Ingress has a TLS Secret. This answers the TLS point of #36: a default installation never
  carries a password through XANA.
- **Addresses:** `PUBLIC_URL`, XANA as browsers reach it, gives the redirect address `<PUBLIC_URL>/api/auth/callback`
  and the post-logout address `<PUBLIC_URL>/`, both registered at the client. It is a setting rather than taken from
  the request's `Host`, so that a forged header can't choose where Keycloak sends a code; `CALLBACK_BASE_URL` is the
  backend as the context broker reaches it, a different address with other rules. The chart derives `PUBLIC_URL` from
  the Ingress host. `KEYCLOAK_PUBLIC_URL`, Keycloak as browsers reach it (default `KEYCLOAK_URL`), gives the
  authorization and end-session endpoints; the token endpoint stays under `KEYCLOAK_URL`, which locally is an address
  only the containers resolve. Endpoints are built from the realm's issuer, as the backend fetches no discovery
  document today.
- **The pending sign-in:** the start creates `state`, `nonce` and a PKCE verifier (`S256` challenge), keeps them in
  memory under a random identifier, and gives the browser only that identifier in the cookie `xana_signin`
  (HttpOnly, SameSite=Lax so that it comes back from Keycloak's site, Path `/api/auth`, Secure when `PUBLIC_URL` is
  https, 10 minutes). The return takes the pending sign-in out of memory whatever happens (single use), checks its age
  and compares `state` in constant time, then exchanges the code with the verifier and the secret. The ID token is
  read like the access token (fetched by the backend itself, signature not checked) and must carry the `nonce`, the
  issuer `KEYCLOAK_URL` or `KEYCLOAK_PUBLIC_URL` followed by `/realms/<realm>` (Keycloak names itself by the address
  it was reached at, unless its hostname is fixed), and the client in `aud` (and as `azp` when there are several).
  At most 1000 sign-ins are pending; one more drops the oldest.
- **Return address:** `return_to` is accepted only as a path of XANA's own origin, so the sign-in can't be used as an
  open redirect.
- **Errors** end on the UI as `/?signin_error=<kind>` (`denied`, `state`, `unavailable`, `failed`): the UI words
  them, so nothing Keycloak wrote reaches the page, and no code or token is logged.
- **Sign-out** ends the session as before (backend, and the refresh token at Keycloak) and answers the end-session
  address with `id_token_hint`, `post_logout_redirect_uri` and `client_id`; the UI navigates there, so that Keycloak's
  SSO cookie in the browser can't sign the operator straight back in. Keycloak doesn't ask for a confirmation with a
  valid `id_token_hint`, also when the backend has already ended the session.
- **Scripts:** the API accepts only the session cookie, no bearer token, and the password sign-in is gone. A script
  can drive the same browser flow (the real-Keycloak tests do, with an HTTP client that posts Keycloak's login form);
  anything that only needs the platform's data calls the platform's services with a token of its own.

Alternatives:

- *Keep the password grant* (`scorpio`, `directAccessGrantsEnabled`): XANA handles every password, Keycloak's
  required actions can't run (a temporary password needs a detour through the account page), its brute-force
  protection sees only XANA, and the grant is deprecated by OAuth 2.1. Rejected.
- *The public client `scorpio` with the code flow*: no secret, but `scorpio` is shared, has `offline_access` by
  default and allows the password grant; changing it touches every other user of the platform. Rejected.
- *Tokens in the browser* (a SPA with PKCE and no backend session): rejected in decision 1.
- *The discovery document*: one more call and cache at start-up for addresses that follow from the issuer. Not
  needed today.

## Architectural implications and conflicts

- **Conflict with architecture.md, "Sign-in"**: it states one session per process and an open API, and the machine
  events paragraph says the identity is "a service client of its own, or else the signed-in operator". Both are
  replaced by this change; architecture.md is updated in the same pull request.
- **Settles gh-21 open decisions 1 and 2** with options 1B (one session per operator) and 2B (the API requires a
  session). gh-21 decision 3 (unattended identity) was settled by the service client of #30 and is now the only
  unattended identity.
- **Conflict with existing specs**: `backend/machine-events` "Service identity" (scenario "Not configured" used the
  operator's token), `backend/live-updates` (subscription started by and tied to the operator's sign-in) and
  `backend/service-runtime` (machine events as part of the operator's access) change, as the delta specs state.
- Scripts and tests that call `/api` with sign-in on now need a session cookie, which only the browser sign-in
  (decision 9) gives.
- **Conflict with gh-21's password sign-in** (`backend/authentication` "Sign-in", `operator-ui/app-shell` "Sign-in
  when authentication is enabled"): replaced by the authorization code flow, on which a temporary password is set on
  Keycloak's page at the first sign-in, without a detour through the account page.

## Risks / Trade-offs

- [A restart signs everyone out] → Documented; the UI shows the sign-in screen at the first 401 and returns to the
  screen. Same as today for the one session.
- [Installs without the `xana` client lose machine events and live updates under sign-in] → The DigitalTwin chart
  creates the client by default (new and existing realms); the health report and chart `NOTES` say why they are off.
- [Many sessions mean many refresh tasks and calls to Keycloak] → Capped at 200; each refresh is one call per token
  lifetime.
- [A forgotten browser keeps a session alive] → The backend ends a session after `SESSION_IDLE_TIMEOUT_S` without
  activity and `SESSION_MAX_LIFESPAN_S` after sign-in (decision 8); sign-out ends it at once, at the provider too.
- [A screen that only watches live updates is signed out after the idle limit] → Intended (decided 2026-12-12): an
  open live stream is no activity, only its opening; otherwise a forgotten screen would never time out. The limits
  apply to every operator of an installation, not per account: a control-room screen signs in with its own account
  on a XANA installation of its own whose `SESSION_IDLE_TIMEOUT_S` and `SESSION_MAX_LIFESPAN_S` are set longer, or an
  installation that only control rooms use raises them for all its operators. The upgrade notes say so.
- [Rounds of a long run lose their token when the operator signs out] → Intended: an operator's run must not outlive
  their authority; the run shows the source as unavailable, and another operator can continue it.
- [Header requirement breaks ad-hoc API clients] → The password sign-in a script could use is gone (decision 9): the
  backend README says so, how the real-Keycloak tests drive the browser flow instead, and that the platform's own
  services take a token directly.
- [The client is missing on the platform] → The backend doesn't start with sign-in on and no operator client secret,
  and the chart stops the render with the same message; deploy the DigitalTwin chart with `xana-operator` first.
- [A wrong `PUBLIC_URL`, or a redirect address not registered at the client] → Keycloak shows its own "Invalid
  redirect uri" page; the helm README names the addresses to register, and the chart derives `PUBLIC_URL` from the
  Ingress.
- [Keycloak names itself by another address than `KEYCLOAK_URL` and `KEYCLOAK_PUBLIC_URL`] → the ID token's issuer
  doesn't match and every sign-in ends as `failed`; the log names the issuer it got, and either setting fixes it.

## Migration Plan

1. Deploy the DigitalTwin Keycloak change first (client `xana`), or accept machine events and live updates off until
   then.
2. Deploy XANA. Everyone signed in is signed out once by the restart and signs in again, now on Keycloak's page.
   The platform's realm needs the client `xana-operator` (DigitalTwin) with XANA's `<PUBLIC_URL>/api/auth/callback`
   as redirect address and `<PUBLIC_URL>/` as post-logout address, and its Secret
   `keycloak-client-secret-xana-operator` in the platform namespace.
3. Rollback: the previous image restores the shared session; no stored data changes, so no data migration either way.
