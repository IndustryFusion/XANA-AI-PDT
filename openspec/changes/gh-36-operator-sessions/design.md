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
- Every route declares the role it needs, and every change and run round leaves an audit line naming the person.
- No token is believed without its signature, and no secret crosses a network in clear outside an installation that
  says, with an explicit flag, that it accepts plain HTTP.

**Non-Goals:**

- Sessions across restarts or across replicas.
- Per-operator ownership of runs, incidents, conversations or the dataspace connection.
- Back-channel logout from the identity provider (a follow-up, decision 14).
- Configuring the access logs of the platform's Ingress controller (decision 15 says what they hold).

## Decisions

### 1. Sessions in backend memory, keyed by an opaque cookie

At the end of the sign-in (decision 9) the backend creates a session (tokens, refresh task, last use) under a
256-bit identifier from the operating system's cryptographic random source (Python's `secrets.token_urlsafe(32)`)
and sets it as the session cookie (decision 11: HttpOnly, SameSite=Strict, Path=/, Secure and named
`__Host-xana_session` when `PUBLIC_URL` is https). Tokens never leave the backend. Sessions are bounded per subject
and in total (decision 12). A sign-in from a browser that already holds a session ends the old session once the new
one is granted; the start of the sign-in, a navigation from XANA's own page, still carries the Strict cookie, so the
backend notes the old session there, in the pending sign-in, as the return from the provider's site doesn't carry it.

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

### 4. CSRF: SameSite=Strict, a fixed request header, no CORS, safe reads, and the streams' origin

SameSite=Strict keeps the cookie off cross-site requests. It does not cover same-site but cross-origin pages (another
app on a sibling subdomain of the same registrable domain), which IndustryFusion installations commonly have. So every
non-safe request (anything but GET, HEAD and OPTIONS), the sign-out included, must carry `X-XANA-Request: 1`. The
sign-in is a pair of GET navigations (decision 9), which can't carry a header and don't need it: login CSRF is
prevented there by the `state` bound to the browser's sign-in cookie.

The header protects only as long as two things hold, which this change makes requirements with tests:

- **No CORS.** A browser sends a custom header cross-origin only after a CORS preflight, and only if the answer allows
  it. The backend has no CORS middleware today and adds none: a preflight from any origin gets no
  `Access-Control-Allow-*` header, and no answer ever carries `Access-Control-Allow-Credentials`. The test asserts both
  on the app (a preflight from a foreign origin, and that no CORS middleware is installed), so that adding one later
  fails the build. The UI's proxy adds no CORS headers either. (The Vite development server is local only.)
- **Safe methods are safe.** GET and HEAD carry no header and, on a top-level navigation from a sibling, the cookie
  too; so they must not change anything. The route table of decision 13 marks every GET/HEAD route as a read, and the
  test fails for a GET/HEAD route declared as a change. A review of today's GET routes found one with an effect: the
  KMS state (`GET /api/kms`) and an action's progress (`GET /api/kms/actions/{job}`) record the outcome of a deployer
  Job that has already ended, so that the record is complete when nobody watched the dialog. That is kept as the one
  named exception: it records a fact that is already true and that any later read would record identically, the
  caller chooses nothing, and nothing reaches the platform or a third party. *Alternative:* a background task that
  completes ended Jobs; more moving parts for the same record, rejected for now.

**The streams' origin.** Browsers apply neither the same-origin rule nor CORS to WebSockets, and a same-site page's
WebSocket handshake carries the Strict cookie. So with sign-in on, both WebSockets (`/api/ngsi/ws` and
`/ws/run/{id}`) accept a handshake only when its `Origin` is exactly `PUBLIC_URL`'s origin (scheme, host and port), or
one listed in `WS_ALLOWED_ORIGINS`, which an administrator sets explicitly; it is no longer compared with the `Host`
header, which the client chooses. A handshake without `Origin` is refused with sign-in on: every browser sends it,
and a non-browser client has no business on the streams. With sign-in off, both streams keep the live stream's
current rule (the `Host` header or the allow-list; no `Origin` passes), so `/ws/run/{id}`, which has no check today,
gains it too. The check runs before the handshake is accepted, so a refused page gets no message.

Alternatives:

- *Synchronizer token* (a CSRF token per session, sent back in a header): equivalent protection here, with more moving
  parts; the fixed header is enough while the backend allows no foreign origin.
- *SameSite only*: leaves the sibling-subdomain case open.
- *Origin check on every request instead of the header*: browsers omit `Origin` on some same-origin GETs, and the
  header is already in place in the UI; kept for the streams only, where the header can't be set.
- *Allow a missing `Origin` on the streams under sign-in*: would admit any script with a stolen cookie value; nobody
  needs it.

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
after sign-in, the caps of decision 12, the limits of decision 8, the cookie of decision 1.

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
  TLS. What plain HTTP would still expose (XANA's session cookie, the sign-in code on its way back, and, towards
  `KEYCLOAK_URL`, the client secret and refresh tokens) is refused unless an installation sets an explicit flag
  (decisions 10 and 17). This answers the TLS point of #36.
- **Addresses:** `PUBLIC_URL`, XANA as browsers reach it, gives the redirect address `<PUBLIC_URL>/api/auth/callback`
  and the post-logout address `<PUBLIC_URL>/`, both registered at the client. It is a setting rather than taken from
  the request's `Host`, so that a forged header can't choose where Keycloak sends a code; `CALLBACK_BASE_URL` is the
  backend as the context broker reaches it, a different address with other rules. The chart derives `PUBLIC_URL` from
  the Ingress host. `KEYCLOAK_PUBLIC_URL`, Keycloak as browsers reach it (default `KEYCLOAK_URL`), gives the
  authorization and end-session endpoints; the token endpoint stays under `KEYCLOAK_URL`, which locally is an address
  only the containers resolve. Endpoints are built from the realm's issuer, as the backend fetches no discovery
  document today.
- **The pending sign-in** lives in the browser, not in the backend (decision 12): the start creates `state`, `nonce`
  and a PKCE verifier (`S256` challenge) and puts them, with the checked `return_to`, the browser's current session
  (if any) and the time, into the sign-in cookie, encrypted and authenticated with a key the backend makes at start.
  The cookie is HttpOnly, SameSite=Lax so that it comes back from Keycloak's site, Path `/api/auth`, 10 minutes, and
  Secure and named `__Secure-xana_signin` when `PUBLIC_URL` is https (decision 11). The return decodes it (a cookie
  that doesn't decode, is older than 10 minutes or comes from before a restart is no pending sign-in), compares
  `state` in constant time, then exchanges the code with the verifier and the secret. The ID token and the access
  token are verified (decision 10); the ID token must carry the `nonce`, the issuer `KEYCLOAK_URL` or
  `KEYCLOAK_PUBLIC_URL` followed by `/realms/<realm>` (Keycloak names itself by the address it was reached at,
  unless its hostname is fixed), and the client in `aud` (and as `azp`).
- **Return address:** `return_to` is accepted only as a path of XANA's own origin, so the sign-in can't be used as an
  open redirect. It is never sent to Keycloak (not in `state`, not in the redirect address): it travels only inside
  the encrypted sign-in cookie, is checked at the start, and checked again after the cookie is decoded at the return.
  The check works on the value as received (query decoding is done once by the framework) and on its fully
  percent-decoded form, and refuses either if it doesn't start with exactly one `/`, contains a backslash or a control
  character (tab, newline and carriage return included, which browsers strip from addresses, turning `/<tab>/host`
  into `//host`), has a scheme or a host, or is longer than 1024 characters. A refused `return_to` ends on `/`.
- **The callback's parameters:** the order is fixed: the sign-in cookie, then `state`; only then `error` (if present,
  no code is exchanged even when a `code` came along, and the kind is `denied` for `access_denied`, else `failed`);
  then a missing `code` is `failed`; only then the exchange.
- **Errors** end on the UI as `/?signin_error=<kind>` (`denied`, `state`, `unavailable`, `busy`, `failed`): the UI
  words them, so nothing Keycloak wrote reaches the page, and no code or token is logged.
- **Sign-out** ends the session as before (backend, and the refresh token at Keycloak) and answers the end-session
  address with `id_token_hint`, `post_logout_redirect_uri` and `client_id`; the UI navigates there, so that Keycloak's
  SSO cookie in the browser can't sign the operator straight back in. Keycloak doesn't ask for a confirmation with a
  valid `id_token_hint`, also when the backend has already ended the session. The answer therefore hands the session's
  ID token to the UI's JavaScript. It is kept that way (decision 18): the ID token holds personal data (name, username,
  e-mail), so the answer is `Cache-Control: no-store`, the UI keeps it nowhere (no storage, no log, no state beyond
  the navigation) and navigates with `location.replace`, and the backend drops it with the session.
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

### 10. Tokens are verified; the identity provider is reached over HTTPS

The review of this change showed the gap in gh-21's reasoning: OpenID Connect lets a client trust an ID token from the
token endpoint without its signature only over server-authenticated TLS, and `KEYCLOAK_URL` may be plain http inside a
cluster. Both measures are taken, as each covers what the other can't:

- **Signatures.** Every token whose claims the backend reads (the operator's ID and access tokens at the sign-in and
  after every refresh, and the service client's access token) is verified before any claim is used:
  - the header's `alg` must be exactly `RS256` (Keycloak's default realm key); `none`, every `HS*` and every other
    algorithm are refused before a key is looked up, so a public key can't be misused as an HMAC secret;
  - the key is chosen by the header's `kid` from the realm's published keys,
    `<KEYCLOAK_URL>/realms/<realm>/protocol/openid-connect/certs`, taking only RSA keys meant for signing;
  - `exp`, `iat` and `nbf` are checked with 30 seconds of leeway (an `iat` more than 30 seconds in the future is
    refused); `iss` must be `KEYCLOAK_URL` or `KEYCLOAK_PUBLIC_URL` followed by `/realms/<realm>`;
  - the ID token: `typ` `ID`, the operator client in `aud`, `azp` the operator client, and at the sign-in the
    pending sign-in's `nonce`;
  - an access token: `typ` `Bearer` and `azp` the client that obtained it (the operator client, or the service
    client). Its `aud` is not checked: Keycloak lists there the clients whose roles the token carries (`scorpio`,
    `account`), not the client that asked.
  A token that fails is not used: at the sign-in the browser ends on `failed`; after a refresh the session ends at
  once (decision 14); a service token that fails counts as the service identity having no token.
- **The key cache.** Keys are fetched at the first verification after start, kept, and fetched again when a token
  names an unknown `kid` (at most once per 60 seconds; a key rotation in Keycloak adds the new key before using it) or
  when the keys are older than an hour (so a key Keycloak removed stops being trusted within the hour). A failed fetch
  keeps the known keys; with no key known, the sign-in ends on `unavailable` and a refresh counts as a transport
  failure. The fetch uses the backend's own HTTP client and timeouts, never a blocking call.
- **HTTPS.** `KEYCLOAK_URL` and `KEYCLOAK_PUBLIC_URL` must be `https` addresses, or the backend doesn't start, unless
  `KEYCLOAK_ALLOW_HTTP=true`, an explicit local-only flag set by the compose `auth` profile, the CI services job and
  the chart's `allowHttp` (decision 17). Certificates are verified; there is no "skip verification" setting.

**The platform's Keycloak.** The DigitalTwin chart runs Keycloak with plain HTTP only (`httpEnabled`, `proxy: edge`,
the Service `keycloak-service` on port 8080) and ends TLS at Keycloak's Ingress, with a cert-manager certificate. So a
production installation sets `keycloakUrl` to the platform's `https` address through that Ingress (what
`helm/README.md` already asks for), and the backend's calls to Keycloak go through verified TLS. The in-cluster
`http://keycloak-service.<namespace>.svc.cluster.local:8080/auth` is the "local" case: allowed only with `allowHttp`,
for k3d and other clusters whose network is trusted. What remains on that path, honestly:

- signatures stop a party on the path from forging an identity **only if the keys are Keycloak's**, and the keys come
  over the same http connection: a party able to tamper with it during a key fetch can swap the keys and then sign
  any identity. The fetch schedule bounds the moments (first use after start, an unknown `kid` at most once a minute,
  hourly), where without verification every token exchange would do; it doesn't remove the risk;
- the client secret, codes, refresh and access tokens cross the cluster network in clear, and anyone who can read
  that traffic can take sessions. Signatures do nothing about that.

Hence the flag: plain http is a statement that the network is trusted, not a supported production setup.

**Library.** The backend depends on `cryptography` (Apache-2.0 or BSD-3-Clause) already, for the settings' Fernet
encryption, and has no JWT/JOSE library. This change adds **PyJWT** (MIT) with its `crypto` extra, which uses that
same `cryptography`: `jwt.decode` with `algorithms=["RS256"]`, `issuer`, `audience`, `leeway` and the required
claims, and `PyJWK` to read the published keys. The key cache is the backend's own (async, on its HTTP client), not
PyJWT's `PyJWKClient`, which fetches synchronously and refetches on every unknown `kid` without a limit.

Alternatives:

- *Verify with `cryptography` alone* (no new dependency): JOSE parsing, algorithm handling and claim checks by hand,
  where the known mistakes (algorithm confusion, lenient base64, missing claims) are easy to make. Rejected.
- *authlib* (BSD-3-Clause): a full OAuth client and server toolkit, most of it unused here. Rejected as too big.
- *joserfc* (BSD-3-Clause): sound, but less widely used than PyJWT. *python-jose* (MIT): long maintenance gaps and a
  past algorithm-confusion advisory. Rejected.
- *HTTPS only, no signatures*: enough where TLS is real, nothing where the flag allows http. *Signatures only*: the
  secret and refresh tokens would still travel in clear. Both are taken.
- *Pin the keys at start-up only*: survives no key rotation without a restart. *A configured public key*: one more
  secret-like setting to keep in step with Keycloak. Rejected.

### 11. Cookies follow `PUBLIC_URL`, with prefixes on HTTPS

Whether a cookie is `Secure` is decided by `PUBLIC_URL`'s scheme, for both cookies, and never by a forwarded header,
which a client or a missing proxy hop could change. With `PUBLIC_URL` https:

- the session cookie is `__Host-xana_session`: `Secure`, `Path=/`, no `Domain`, so neither a sibling subdomain nor a
  plain-http page can set or overwrite it (browsers enforce the prefix's rules);
- the sign-in cookie is `__Secure-xana_signin`: `Secure`, `Path=/api/auth`. `__Host-` would need `Path=/`, which
  would send the encrypted pending sign-in with every request; `__Secure-` at least guarantees it was set over https.

With `PUBLIC_URL` http (allowed only locally, decision 17), the names are `xana_session` and `xana_signin`, without
`Secure`. The backend reads only the names that belong to its `PUBLIC_URL`'s scheme, so a cookie under the other name
is no session. The UI's proxy no longer needs to forward the scheme for the backend's sake.

Alternatives: *the forwarded scheme* (the previous design): a spoofed or missing `X-Forwarded-Proto` drops `Secure`
on an https installation. *`Secure` always*: breaks the local http environment. Rejected.

### 12. Bounded sessions, and a pending sign-in that costs the backend nothing

Two floods are possible without these rules: any valid account, even one without a role, could push other operators
out of a least-recently-used cap; and an unauthenticated client could fill the pending sign-ins.

- **Per subject:** at most 5 sessions per `sub` (an operator's desk, control room, laptop and tablet). A sixth
  sign-in of the same person ends that person's own least recently used session, at the backend and at the provider.
- **In total:** at most 200 sessions. When all 200 are taken, a sign-in that would add a session (a subject below its
  own cap) is refused: the tokens are dropped, the browser ends on `/?signin_error=busy` ("XANA is at its limit of
  signed-in sessions."), and nobody else's session ends. A sign-in that replaces one (same browser, or the subject's
  own oldest) is not refused. The log says the cap was reached, without naming anyone.
- **Pending sign-ins are stateless:** the pending sign-in is the sign-in cookie itself, encrypted and authenticated
  (Fernet: AES-128-CBC and HMAC-SHA256, from `cryptography`, already a dependency) with a key the backend creates at
  start and keeps in memory only. The backend holds nothing per started sign-in, so starting sign-ins costs memory
  in the browser only; a forged or altered cookie doesn't decode; 10 minutes are checked from the token's own time;
  a restart makes older cookies undecodable, as it ends sessions anyway. The cookie holds `state`, `nonce`, verifier,
  `return_to` (at most 1024 characters), the browser's current session identifier and the time: well under a browser's
  4 KB cookie limit.
- **Used once:** the code is single-use at Keycloak and bound to the PKCE verifier of this cookie, and the ID token to
  its `nonce`, so a replayed return can't start a second session from another code. Beyond that, the backend
  remembers the identifiers of pending sign-ins that **completed** until they expire (at most 1000, which only
  successful sign-ins create): a replay of a completed one ends on `state` without a call to Keycloak; a replay of a
  failed one reaches Keycloak, which refuses the used code, and ends on `failed`. Beyond 1000 the oldest identifier
  is dropped, which only lets its replay reach Keycloak and end on `failed` the same way.
- **Exchanges are bounded:** at most 8 code exchanges with Keycloak run at once; a return beyond that ends at once on
  `unavailable`. A client that starts sign-ins and returns with made-up codes can't make the backend hammer Keycloak,
  and sessions already started are unaffected.

Alternatives:

- *Least recently used across everyone* (the previous design): lets anyone evict others. Rejected.
- *Refuse sign-ins of accounts without any XANA-relevant role*: removes roleless sessions, but the status screen that
  tells such a person which role they lack is how they get help; the per-subject cap bounds them as well. Not taken.
- *Rate limits per client address on login and callback*: behind the Ingress and the UI's proxy the backend sees the
  proxy's address, unless it trusts forwarded addresses, which a client can forge unless the proxy chain is pinned per
  installation. Unreliable here; the stateless cookie removes the memory to flood instead, and the exchange bound
  protects Keycloak.
- *The in-memory pending store with a cap of 1000* (the previous design): an unauthenticated client could drop every
  real pending sign-in by starting 1000 of its own. Rejected.

### 13. Every route declares its role

A session alone says who someone is, not what they may do; the reads behind the backend partly use XANA's own
credentials (Alerta's key, the memory database, the dataspace connection) or the service identity's results (runs
started by machine events), so the backend must gate them itself, or a session without any Factory role could read
through XANA what it can't read on the platform (a confused deputy). Each route declares one class:

- **open**: no session; **session**: any valid session; **read**: Factory-Admin or Factory-Reader (on the platform's
  client or in the realm, as *Rights on the factory's data*); **write**: Factory-Admin; **admin**: Factory-Admin on the
  platform's client (the allowed contexts, as today); **KMS**: the KMS area's roles, as today (`KMS_ADMIN_ROLE` for
  deploy, undeploy, verify and removal; `KMS_IMPORT_ROLE` or `KMS_ADMIN_ROLE` for upload and import).
- A signed-in operator without the class's role is refused as `unauthorized` with 403, naming the roles that may, and
  the route does nothing. With sign-in off there are no classes, as before.

| Routes | Class |
| --- | --- |
| `GET /api/auth/config`, `/api/auth/status`, `/api/auth/login`, `/api/auth/callback` | open |
| `POST /api/auth/logout` | session |
| `GET /api/config`, `GET /api/diagnostics` | read |
| Explorer reads: `GET /api/ngsi/` `types`, `attributes`, `contexts`, `prefixes`, `stats`, `entities`, `entities/{id}`, `referenced-by`, `deletions`, `history`, `attr-status`, `timeshift/types`, `timeshift/entities`, `subscription-health`; `POST /api/ngsi/` `entities-by-id`, `count-by-types`, `attr-status-by-id`; `GET /api/shacl/hints`, `/api/shacl/units`; WebSocket `/api/ngsi/ws` | read |
| Explorer changes: `PATCH`, `POST`, `DELETE /api/ngsi/entities/{id}/attrs`; `DELETE /api/ngsi/entities/{id}`; `POST /api/ngsi/delete-by-types`, `/api/ngsi/import`, `/api/ngsi/import/fetch` | write |
| `POST` and `DELETE /api/ngsi/contexts` | admin |
| `GET /api/ngsi/contexts/risks` | read, and the route's own Factory-Admin check (every GET is open, session or read) |
| Run reads: `GET /api/agent/` `runs`, `status/{id}`, `escalate-preflight/{id}`, `outbox-status/{id}`, `message-files/{id}/{message}`; WebSocket `/ws/run/{id}` | read |
| Diagnosis: `POST /api/agent/` `run`, `clarify/{id}`, `ask/{id}`, `refresh-conversation/{id}`; `POST /api/incidents/{id}/reopen` | read |
| Run decisions: `POST /api/agent/` `confirm-resolution/{id}`, `stop/{id}`, `archive/{id}`, `reopen/{id}`, `escalate/{id}`, `conversation-act/{id}`, `approve-data-request/{id}`, `recommendation-reply/{id}`, `record-close/{id}` | write |
| `GET /api/incidents`, `GET /api/incidents/{id}` | read |
| `GET /api/alerta/` `config`, `alerts`, `alerts/count`, `alert/{id}`, `environments`, `services` | read |
| `PUT /api/alerta/alert/{id}/action` (acknowledge, close, ...) | write |
| `GET /api/gateway/` `config`, `status`, `token-claims`, `peers`, `peers/{id}/capabilities`, `access-levels`, `policies`, `capabilities/requests` | read |
| `POST /api/gateway/connect`, `/disconnect`, `/capabilities/requests`, `/capabilities/policy`; `PATCH /api/gateway/capabilities/requests/{id}` | write |
| `GET /api/ifric/` `config`, `status`, `factory`; `POST /api/ifric/` `resolve`, `resolve-machines`, `resolve-builders` | read |
| `GET /api/streaming/flink`, `/flink/jobs/{id}/backpressure`, `/kafka/lag` | read |
| `GET /api/kms`, `GET /api/kms/actions/{job}` | read, or `KMS_ADMIN_ROLE` |
| `POST /api/kms/packages`, `DELETE /api/kms/packages/{digest}`, `POST /api/kms/actions` | KMS |

Outside the table, with their own checks: `/healthz`, `/events/*` (webhook secret), `/internal/kms/*` (deployer's
token).

**Why a diagnosis needs only the read role.** A run reads the factory's data with the requesting operator's token,
so it reads exactly what that reader may read, and writes only XANA's own run record; nothing reaches the platform,
Alerta or anyone outside the factory. Starting one, answering its question, asking the incident agent, fetching new
messages and starting a run from an incident are steps of that diagnosis. **Why the decisions need the write role.**
Confirming a resolution writes the incident record that every operator and later runs rely on; stopping, archiving
and reopening change a run for everyone; escalating, sending to a machine builder, approving a data request and
answering a recommendation reach a party outside the factory, a data request with the factory's data; changing
Alerta, the dataspace connection or a capability policy changes shared state, with XANA's own credentials. A reader
may watch and diagnose; an administrator decides. `tenant-user-management` may refine the classes with role sets; the
table stays the single place that says it.

**How it's enforced.** The table is code: each route carries its class as a dependency, and one test enumerates the
app's routes (HTTP and WebSocket) and fails for a route under `/api` or `/ws` without exactly one class, for a GET or
HEAD route of class write, admin or KMS (decision 4), and, per class, checks that a session without the role is
refused with 403 before the handler runs.

Alternatives:

- *Gate only factory-data routes* (the previous design): leaves the rest readable and changeable by any session.
  Rejected.
- *The read role for every run route*: a reader could close incidents and talk to machine builders. Rejected.
- *The write role for starting runs*: a reader couldn't use XANA's main function, though a run gives them nothing
  they couldn't read. Rejected.
- *A XANA role of its own for runs*: belongs to `tenant-user-management`'s role sets, not to this change.

### 14. Refresh: a refusal ends the session, a network failure is retried

The refresh starts 60 seconds before the access token expires, as before. Its outcome decides:

- **Granted:** the new access token, the new refresh token (always stored, as Keycloak rotates it when the realm's
  `revokeRefreshToken` is on, and the old one is then dead) and a new ID token if any replace the old ones, once
  verified (decision 10). One refresh runs at a time per session.
- **Refused** (the token endpoint answers 400 `invalid_grant`, which Keycloak gives when its session ended, the user
  was disabled or the token revoked; or 401 or `invalid_client`; or the new token fails verification): the session
  ends at once, as a sign-out does. Retrying would only repeat the refusal.
- **Not reached** (a connection error, a timeout or a 5xx): retried every 12 seconds while the current access token is
  still valid; it stays in use meanwhile. When it expires without a successful refresh, the session ends. With the
  platform's 300-second token that is 5 tries over a minute, as before, but bounded by time instead of a count.

**How fast a Keycloak-side sign-out takes effect.** An administrator ending the operator's session in Keycloak,
disabling the user or the operator signing out in another application reaches XANA at the next refresh: at most one
access-token lifetime (the realm's `accessTokenLifespan`, 300 seconds on the platform). The platform's services accept
the operator's access token until it expires anyway, so XANA's bound is the platform's. **Follow-up:** OpenID Connect
back-channel logout (Keycloak calls XANA with a signed logout token, verified as in decision 10, and the session ends
at once) needs an address Keycloak reaches and a setting on the `xana-operator` client in DigitalTwin; it gets its
own issue.

Alternatives: *count failures regardless of kind* (the previous design): a revoked session lives on for five more
tries. *Refresh on demand only*: rejected in decision 8.

### 15. Sign-in codes stay out of access logs

The return from Keycloak carries `code`, `state`, `session_state`, `iss` and, on failure, `error` and
`error_description` in its query. Three access logs see it:

- **The backend's** (uvicorn's `uvicorn.access`, which goes through the backend's own logging): a filter drops the
  query of every request under `/api/auth/` from the access line, keeping method, path and status. The "no secrets"
  test covers the access log too.
- **The UI's proxy** (XANA's nginx): `/api/auth/` is logged with a format that has the path without the query
  (`$uri`, not `$request`).
- **The platform's Ingress controller**: its logs are the platform's. Traefik's access log is off by default; nginx's
  logs the request line with the query. The helm README says that these logs hold the code, and that the controller's
  log format can leave the query out. It is not a secret worth much there: the code is single-use, valid for
  Keycloak's code lifespan (60 seconds by default), bound to the PKCE verifier that only the browser's encrypted
  cookie holds, and useless without the client secret; `state` is useless once used.

Alternative: *a POST callback* (`response_mode=form_post`): keeps the code out of every access log, but needs a
SameSite=None sign-in cookie (a cross-site POST doesn't carry Lax cookies) and an HTML answer. Rejected for now.

### 16. An audit line per change and per run round

Who did what must be answerable from the logs: the reason gh-21's shared session had to go.

- **What:** every request under `/api` with a method other than GET, HEAD or OPTIONS, whatever its outcome (refusals
  included); a sign-in completed or refused (with its kind), a sign-out and a session ended by a limit or a refresh;
  each run round when it starts and when it ends.
- **Fields:** `time` (UTC), `event` (`request`, `sign_in`, `sign_out`, `session_end`, `round`), `sub` and `username`
  of the operator (empty without a session; `service` for rounds of triggered runs), `method` and `route` as the
  route's path template (`/api/agent/clarify/{run_id}`), `run_id` when the route or round has one (for a start, the
  run it created), `status` (the HTTP status) or `outcome` (the round's end state, the refusal's kind).
- **Never:** tokens, codes, cookies, session identifiers, query strings, request bodies, or other path parameters'
  values (an entity ID can say more than needed).
- **Where:** a log line on the logger `xana.audit`, starting with `audit ` and followed by one JSON object, written
  at INFO whatever `LOG_LEVEL` says, through the backend's redacting handler. The platform's log collection keeps it.

Alternatives:

- *A table in the memory database*: queryable and outliving log rotation, but needs a migration, a retention rule, a
  reader with its own access rules, and protection from the backend's own writes. Not now: the Users area of
  `tenant-user-management` keeps its own record of user and role changes; the KMS actions and bulk deletions already
  record who asked, and stay.
- *Log only at DEBUG*: invisible where it matters. Rejected.

### 17. Plain HTTP only with an explicit flag

- **Chart:** a new value `allowHttp` (default `false`). With sign-in on, the render stops when `PUBLIC_URL` (given,
  or derived as `http://` because the Ingress has no TLS Secret), `keycloakUrl` or `keycloakPublicUrl` is an `http`
  address, naming the value and `allowHttp`, unless `allowHttp` is `true`; then the chart passes
  `KEYCLOAK_ALLOW_HTTP=true` when `keycloakUrl` or `keycloakPublicUrl` is http. A local k3d cluster sets it in its
  environment values; the default environment file says what it allows.
- **Backend:** refuses an http `KEYCLOAK_URL` or `KEYCLOAK_PUBLIC_URL` without `KEYCLOAK_ALLOW_HTTP=true` (decision
  10), and warns at every start when `PUBLIC_URL` is http: the session cookie and the sign-in code then cross the
  network unencrypted. It doesn't refuse an http `PUBLIC_URL`: the compose environment and the development server are
  http, and the chart is the gate for installations.

Alternatives: *a warning only* (the previous design): an installation without a TLS Secret silently runs sign-in over
http. *Refuse http always*: breaks every local environment. Rejected.

### 18. The sign-out's ID token

The end-session address needs the ID token as `id_token_hint`, so that Keycloak ends its session without asking. The
sign-out's answer gives it to the UI's JavaScript, which navigates there. Kept, with the mitigations of decision 9
(`Cache-Control: no-store`, nothing stored, `location.replace`, personal data named in the README).

Alternatives:

- *Sign-out as a form POST navigation answered with 303 to the end-session address*: the ID token never reaches
  JavaScript, but still travels in the address of a GET to Keycloak (its history entry and its Ingress log, as now),
  and the sign-out would need a second CSRF defence (an `Origin` check) because a form can't send the header. Script
  on XANA's own origin could act as the operator anyway. Not worth a second mechanism.
- *No `id_token_hint`*: Keycloak asks the operator to confirm on its own page. A second click for the same outcome.
- *An auto-submitting POST form to Keycloak's end-session endpoint*: needs inline script or a page of its own.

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
- **Conflict with gh-21 "Other decisions"** (claims of tokens the backend fetched itself are read without verifying
  their signature): replaced by decision 10. architecture.md's Sign-in paragraph says tokens are verified.
- **New runtime dependency:** PyJWT (MIT) with its `crypto` extra, on the existing `cryptography` (decision 10);
  `backend/pyproject.toml` names it, as AGENTS.md requires a dependency to be called for by the design.
- **Narrower access for readers:** with sign-in on, a Factory-Reader can no longer stop, archive, confirm or escalate
  runs, act on alerts or change the dataspace connection (decision 13); these were open to any caller before.

## Risks / Trade-offs

- [The dataspace connection reads its own token's claims without verifying them] → that token comes from the
  dataspace realm over https with the gateway's own client credentials, not from an operator or the platform; it
  names no XANA role. Verifying it against the dataspace realm's keys is a follow-up.
- [A restart signs everyone out] → Documented; the UI shows the sign-in screen at the first 401 and returns to the
  screen. Same as today for the one session.
- [Installs without the `xana` client lose machine events and live updates under sign-in] → The DigitalTwin chart
  creates the client by default (new and existing realms); the health report and chart `NOTES` say why they are off.
- [Many sessions mean many refresh tasks and calls to Keycloak] → Capped at 200, and 5 per person; each refresh is
  one call per token lifetime.
- [All 200 sessions are taken, by many people or a flood of accounts] → New sign-ins end on `busy` with a message
  until sessions end by sign-out or their limits; nobody already signed in is pushed out. An installation with more
  operators raises the cap in a later change; the log says when the cap is reached.
- [The realm signs with another algorithm than RS256] → Every sign-in ends on `failed`, and the log names the
  algorithm. Keycloak's default is RS256 and the platform's realm uses it; a setting for other algorithms is not
  added until someone needs it.
- [`allowHttp` set on a production platform] → The secret and tokens travel in clear inside the cluster; the chart's
  comment, the helm README and the backend's start-up warning say so. Token signatures still stop forged identities
  unless the key fetch itself is tampered with (decision 10).
- [Keycloak can't be reached for its keys] → Known keys stay in use; without any, sign-ins end on `unavailable` and
  refreshes are retried as transport failures, as with any outage of Keycloak.
- [A Keycloak-side sign-out takes up to one access-token lifetime to reach XANA] → Stated (decision 14); back-channel
  logout is the follow-up.
- [The platform's Ingress logs the callback's code] → Documented (decision 15); the code is single-use, short-lived
  and useless without the verifier and the client secret.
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
   `keycloak-client-secret-xana-operator` in the platform namespace. `keycloakUrl` must be the platform's https
   address, and XANA's Ingress needs a TLS Secret (or `publicUrl` an https address), unless the installation sets
   `allowHttp: true` (local clusters).
3. Rollback: the previous image restores the shared session; no stored data changes, so no data migration either way.
