# Proposal: One session per operator

Issue: #36

## Why

The backend keeps one identity provider session per process (`gh-21-keycloak-sign-in`, decision 1A) and its API is
open (decision 2A). Whoever signed in last supplies the token for every caller: another browser, or any client that
can reach the backend, acts as that operator without credentials, and a second sign-in replaces the first for
everyone. That was accepted for single-operator installations. Tenant user management (the follow-up change
`tenant-user-management`) makes XANA a tool for several people with different roles at once, which a shared session
cannot support: a reader signing in would demote an administrator mid-work, and no request could be attributed to a
person. gh-21 named both gaps as open decisions; this change settles them with options 1B and 2B.

## What Changes

- **BREAKING** Operators sign in on the identity provider's own page: `GET /api/auth/login` redirects to Keycloak with
  the authorization code flow and PKCE on the dedicated confidential client `xana-operator`
  (`KEYCLOAK_OPERATOR_CLIENT_ID`, `KEYCLOAK_OPERATOR_CLIENT_SECRET`), and `GET /api/auth/callback` completes it. XANA's
  username and password form and the password grant go away; Keycloak runs its brute-force protection and required
  actions such as setting a new password. `PUBLIC_URL` (XANA as browsers reach it) and `KEYCLOAK_PUBLIC_URL`
  (Keycloak as browsers reach it) give the addresses. Sign-out also ends Keycloak's session in the browser.
- **BREAKING** One session per operator instead of one per process. Signing in sets an HttpOnly, SameSite=Strict
  session cookie in that browser only (`__Host-xana_session`, Secure, when `PUBLIC_URL` is https); each session holds
  its own tokens and keeps them fresh. Signing in elsewhere no longer replaces anyone, and signing out ends only that
  operator's session. At most 5 sessions per person and 200 in all; when all are taken a new sign-in is refused
  rather than pushing anyone out.
- Tokens are verified: every token whose claims the backend reads is checked against the realm's published keys
  (RS256 only, by `kid`), with its issuer, audience, party and times. `KEYCLOAK_URL` and `KEYCLOAK_PUBLIC_URL` must be
  https unless `KEYCLOAK_ALLOW_HTTP=true`, a local-only flag; the chart refuses http addresses unless `allowHttp`.
- The pending sign-in lives encrypted in the browser's sign-in cookie, so starting sign-ins costs the backend no
  memory; code exchanges are bounded.
- **BREAKING** With sign-in on, every route under `/api` and the run stream `/ws/run/{id}` require a valid session
  (401 otherwise), except the auth configuration, the sign-in's start and return, and the session status. The webhooks under `/events` and the
  deployer's `/internal/kms` keep their own checks.
- Requests that change something carry a fixed request header that the UI sends; requests without it are refused. The
  backend allows no CORS, GET and HEAD routes change nothing, and both WebSockets accept only `PUBLIC_URL`'s origin.
- **BREAKING** Every route declares the role it needs: reads (runs, incidents, alerts, streams included) need
  Factory-Admin or Factory-Reader; decisions on runs, alerts, the dataspace connection and capabilities need
  Factory-Admin; a reader can still start and answer diagnostic runs.
- A refused refresh (`invalid_grant`) ends the session at once; a Keycloak-side sign-out reaches XANA within one
  access-token lifetime.
- Every change, sign-in, sign-out and run round writes an audit line naming the person; sign-in codes stay out of
  the backend's and the UI proxy's access logs.
- Every call a request makes to the platform carries the token of the operator who made it, and every role check
  (read, write, KMS) uses that operator's roles.
- **BREAKING** Background work - the machine-watch subscription, runs started by machine events and alerts, and the
  live-update subscription - uses only the service client (`KEYCLOAK_SERVICE_CLIENT_ID`). The fallback to "the"
  signed-in operator is removed. Without a service client, machine events and live updates are `not_configured` and
  say why.
- Runs an operator starts carry that operator's token for the rounds they start, as long as their session lasts.
- Sessions end after `SESSION_IDLE_TIMEOUT_S` without activity (default 8 hours) and `SESSION_MAX_LIFESPAN_S` after
  sign-in (default 24 hours), the platform realm's limits, which don't reach XANA's sessions by themselves: the backend
  keeps them fresh in the background, which Keycloak counts as activity. The session status doesn't
  count as activity. The UI says why the operator has to sign in again.
- The chart reads the operator client's secret from the platform's Secret `keycloak-client-secret-xana-operator` and
  derives `PUBLIC_URL` from the Ingress host.
- The chart takes the platform's service client `xana` by default when its Secret `keycloak-client-secret-xana` exists
  in the platform namespace (created by the DigitalTwin change `gh-1414-keycloak-xana-user-management` (IndustryFusion/DigitalTwin#1415)).
- The UI sends the cookie and header, and returns to the sign-in screen on any 401.
- A signed-in operator without the role a request needs is refused with 403, not 401 (the KMS area's roles), so
  that a 401 always means a missing or ended session and the UI signs in again only then.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `backend/authentication`: sign-in through the identity provider's page (authorization code flow with PKCE), its
  state, return address and settings, sign-out at the provider, sessions per operator in a cookie, sessions required on the API, the request header,
  tokens and role checks of the requesting operator, sign-out of one session, limits on sessions, limits on a
  session's life and their settings; verified tokens and the provider's keys, HTTPS to the provider, cookie names and
  `Secure` from `PUBLIC_URL`, stateless pending sign-ins, refresh outcomes, a role per route, no CORS, safe reads, the
  streams' origin, the audit record and access logs without codes.
- `backend/run-stream`: the run stream refuses pages of another origin.
- `backend/machine-events`: the subscription and triggered runs use only the service identity.
- `backend/live-updates`: the shared subscription uses the service identity; the browser stream needs a session with a
  read role; sign-out no longer deletes the subscription.
- `backend/service-runtime`: machine events and live updates are `not_configured` without a service identity; the
  operator's access is the requesting operator's, and no longer covers the machine watch.
- `operator-ui/app-shell`: a *Sign in* button that goes to the identity provider, its error messages, sign-out
  through the provider, sign-in per browser, sign-out of this browser only, any 401 shows the sign-in screen, which
  says when a session ended by its limits or XANA is at its limit of sessions, and a missing role is shown where it
  happens, not as a sign-in.
- `deployment/kubernetes`: the platform's `xana` service client is taken by default when its Secret exists; the
  session limits are environment keys; the operator client and XANA's address; plain HTTP only with `allowHttp`; the
  UI's proxy logs no sign-in codes.
- `backend/local-environment`: the development realm's operator client; `KEYCLOAK_ALLOW_HTTP` in the authentication
  profile.
- `backend/run-api`: `unauthorized` answers 403 for a signed-in operator without the needed role, 401 only without
  a valid session; the kind `forbidden` (403) is listed.

## Out of Scope

- Sessions that survive a backend restart (tokens stay in memory only; a restart means signing in again).
- More than one backend process (sessions live in one process's memory; horizontal scaling needs a shared store).
- Per-operator ownership or visibility of runs, incidents or conversations: all operators keep seeing all runs.
- Creating users and assigning roles: the follow-up change `tenant-user-management`.
- Creating the `xana` and `xana-operator` clients in Keycloak: the DigitalTwin change `gh-1414-keycloak-xana-user-management` (IndustryFusion/DigitalTwin#1415).
- A bearer-token API for scripts.
- Back-channel logout from the identity provider (a follow-up issue; until then a Keycloak-side sign-out takes effect
  within one access-token lifetime).
- An audit table in the database or an audit view in the UI (the audit record is a log line; the Users area of
  `tenant-user-management` keeps its own record of user and role changes).
- Rate limits per client address, and the access-log format of the platform's Ingress controller (documented only).
- Signature algorithms other than RS256.

## Impact

- **architecture.md**: the "Sign-in" paragraph (one session per process, open API) and the machine events paragraph
  (service client "or else the signed-in operator") are replaced; the API table gains the session requirement; the
  live updates description names the service identity; sign-in happens on the identity provider's page; tokens are
  verified, and the API table names each route's role. The gh-21
  open decisions 1 and 2 are settled (see design).
- **Depends on** the DigitalTwin change `gh-1414-keycloak-xana-user-management` (IndustryFusion/DigitalTwin#1415) for the clients `xana` and `xana-operator`.
- **Backend**: sign-in and sign-out routes, a session store, a per-request operator used by the broker, history,
  ontology, health, KMS, explorer and run routes; the machine watch, live updates and triggered runs take only the
  service identity.
- **Frontend**: the HTTP and WebSocket layer (credentials, request header, 401 handling); the sign-in screen becomes a
  button to the identity provider; sign-out goes through the provider.
- **Helm**: default `keycloakServiceClientId` and the lookup of `keycloak-client-secret-xana`; the operator client
  (`keycloakOperatorClientId`, lookup of `keycloak-client-secret-xana-operator`), `publicUrl` derived from the Ingress,
  `keycloakPublicUrl`, `allowHttp`; README. The UI's nginx log format for `/api/auth/`.
- **Local environment**: the development realm gains a second operator and gives `xana-events` `Factory-Reader` and
  `Subscriber` on `scorpio`, as the platform's `xana` holds them, so two sign-ins and live updates can be tested.
- **Local environment**: the development realm gains the confidential client `xana-operator`.
- **Clients of the API**: scripts calling `/api` with sign-in on need a session cookie and the request header; the
  password sign-in that gave one is gone.
- **New dependency**: PyJWT (MIT licence) with its `crypto` extra, which uses the `cryptography` package the backend
  already depends on (Apache-2.0 or BSD-3-Clause).
- **Readers**: with sign-in on, Factory-Reader no longer covers stopping, archiving, confirming or escalating runs,
  alert actions or the dataspace connection; these need Factory-Admin.
