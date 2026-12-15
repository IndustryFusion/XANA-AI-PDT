# Tasks

Coverage of the changed backend and frontend code stays above 80 %; each group lands its own tests and documents.

## 1. Sessions per operator (backend)

- [x] 1.1 Replace the one session with a session store: sign-in creates a session under a 256-bit id from `secrets.token_urlsafe(32)`, its own tokens and refresh task; at most 5 per subject (the subject's own least recently used ends, at the backend and the provider) and 200 in all (a sign-in that would add one is refused as `busy`, tokens dropped, nobody evicted); a second sign-in in the same browser ends the earlier one; verify with unit tests against a fake identity provider, written first: two operators at once, refresh per session, the sixth sign-in of one subject, the 201st sign-in refused while all 200 stay, re-sign-in in one browser and a subject at its own cap both succeeding at 200, roleless accounts bounded per subject
- [x] 1.2 Set and clear the session cookie with name and `Secure` from `PUBLIC_URL`'s scheme only (`__Host-xana_session`, Secure, Path=/, no Domain on https; `xana_session` on http), HttpOnly, SameSite=Strict; read only the name of the configured scheme; remove the forwarded-scheme logic (and the UI proxy's comment about it); verify with API tests of *Session cookie*: attributes on https and http `PUBLIC_URL`, `X-Forwarded-Proto` changing nothing, the other name refused with 401, sign-out clearing the right name
- [x] 1.3 Sign-out ends only the caller's session, at the backend and the provider; verify with a test that B keeps their session and token after A signs out, and that A's old cookie gets 401
- [x] 1.4 Add the per-request operator (subject, username, realm and client roles, token) as one dependency on the `/api` routers and the WebSockets, refusing with 401 with sign-in on, except auth config, status and sign-in; document it in the backend README as the contract for later routes; verify with a route-table test that every `/api` and `/ws` route except the three is refused without a cookie, that `/events`, `/internal/kms` and `/healthz` keep their own checks, and that nothing is refused with sign-in off
- [x] 1.5 Require `X-XANA-Request: 1` on every non-GET/HEAD/OPTIONS request with sign-in on, the sign-out included; the sign-in's start and return are GET navigations and need no header; verify with API tests (403 `forbidden` without it, nothing changed; `/api/auth/login` and `/api/auth/callback` not refused for a missing header)
- [x] 1.6 Make the broker, history, ontology, health, KMS, explorer, IFRIC and agent token sources read the requesting operator's token; verify with tests where two operators read through the explorer and each request reaches a fake broker with its own token, and a reader's change is refused while an administrator is signed in elsewhere (also for a KMS deploy)
- [x] 1.7 Record per round of an operator's run the session that started it (start, clarify, confirm, reopen) and use its token while valid, none after; verify with run tests: B's clarification carries B's token, a round after A's sign-out carries no token and shows the source unavailable
- [x] 1.8 Session status and data rights are the requesting operator's; health access is checked with the requesting operator's token only, and lists no machine-events entry; verify with tests of two operators asking within the cache time
- [x] 1.9 Keep passwords, tokens, codes, `state`, error descriptions and session ids out of logs and response bodies; extend the existing full-session test with two operators, the cookie value and the access log (decision 15, task 13.1)

## 2. Background work on the service identity (backend)

- [x] 2.1 Remove the operator fallback from triggered runs and the machine watch; without a service client and with sign-in on, the machine watch is `not_configured` with the reason, events still start runs without a token; verify with machine-event tests for each case and that an operator's sign-in or sign-out changes nothing
- [x] 2.2 Run the live-updates subscription on the service identity (create when it has a token, renew on its renewal, delete only on shutdown, `not_configured` without it); verify with live-update tests including sign-out leaving the subscription in place
- [x] 2.3 Gate `/api/ngsi/ws` by session and read role, and close a socket when its session ends; verify with stream tests: no role is refused naming the roles, A's sign-out closes only A's stream
- [x] 2.4 Health: `machine_events` `not_configured` without a service client under sign-in; verify with health tests

## 3. Frontend

- [x] 3.1 Send credentials and `X-XANA-Request: 1` from the backend HTTP source; verify with the source tests
- [x] 3.2 On any 401 from a session route, show the sign-in screen and return to the requested screen after signing in; sign-out ends only this browser's session; verify with component tests of the session gate
- [x] 3.3 Drop the machine-events row from "Your access" on the System screen, keeping it in the dependency health; verify with the System screen test

## 4. Local environment, chart and documents

- [x] 4.1 Development realm (`backend/keycloak/realm-iff.json`): a second operator with Factory-Reader only, and the `xana-events` service account with `scorpio` Factory-Reader; verify by signing in as both against the compose `auth` profile and seeing live updates arrive with nobody signed in
- [x] 4.2 Chart: activate the `keycloak-client-secret-xana` lookup, default `KEYCLOAK_SERVICE_CLIENT_ID=xana` when the Secret is found, `NOTES` when it isn't; verify with `helmfile -e default template` with `KUBECONFIG=/dev/null`, and with a rendered lookup present and absent
- [x] 4.3 Update `architecture.md` (Sign-in paragraph, machine events identity, API table, live updates) and the backend and helm READMEs (sessions, the header, restarts, how a script signs in, the service client); verify by review against the delta specs

## 5. End-to-end verification

- [x] 5.1 Playwright e2e against the real Keycloak of the compose `auth` profile: two browser contexts sign in as the administrator and the reader at once, each sees its own user and rights, the reader's edit is refused while the administrator's succeeds, the reader's sign-out leaves the administrator signed in; verify the spec passes in `frontend/e2e/backend/`
- [x] 5.2 Against the real Keycloak and broker: a request without a cookie gets 401, a cross-origin form post without the header gets 403, a backend restart sends both browsers to the sign-in screen; record what was run in the pull request
- [ ] 5.3 Check every scenario of the delta specs against the implementation and report the result per scenario in the pull request
- [x] 5.4 `openspec validate gh-36-operator-sessions --strict` and `openspec validate --all --strict` pass

## 6. The service client subscribes (found on k3d: `xana` with `Factory-Reader` only was refused a subscription with 403)

- [x] 6.1 Name what the service client needs where a refusal of the context broker is reported: the live-updates subscription's 401/403 reason and the machine watch's 401/403 state say `Factory-Reader` and `Subscriber`, or `Factory-Admin`, on the platform's client; an MQTT refusal still names the read role, which is what the MQTT broker checks; the health hint for `machine_events` says the same; verify with live-update, machine-event and health tests
- [x] 6.2 Development realm (`backend/keycloak/realm-iff.json`): the client role `Subscriber` on `scorpio`, held by the `xana-events` service account next to `Factory-Reader`; verify the realm file parses and the service account holds both
- [x] 6.3 Documents: the backend README (the identity, the development realm, live updates on the platform), the helm README (machine events, live updates) and `helm/environment/default.yaml` (`keycloakServiceClientId`, `KEYCLOAK_SERVICE_CLIENT_SECRET`) say the service client needs `Factory-Reader` and `Subscriber`; verify by review against the delta specs

## 7. Limits on a session's life (decision 8)

- [x] 7.1 Settings `SESSION_IDLE_TIMEOUT_S` (28800) and `SESSION_MAX_LIFESPAN_S` (86400), positive, idle not above the maximum, else the backend doesn't start naming the setting; verify with config tests for the defaults, 0, a negative value and idle above the maximum
- [x] 7.2 The session store ends a session at either limit, lazily when its cookie is resolved and in the background (the refresh sleeps at most until the next limit and no longer refreshes past it), as a sign-out does; requests that need a session and the WebSocket handshake count as activity, the status and the refresh don't; it remembers which limit ended the last 200 sessions; verify with unit tests on the store's fake clock: idle expiry, absolute expiry with constant activity, a request resets the idle time, status polling doesn't, the background refresh stops and the provider is told, other sessions go on
- [x] 7.3 The API: the next request with an ended session's cookie is refused with 401, `details.reason` `session_idle` or `session_expired`, and clears the cookie; the status says the limits of a valid session and the reason for an ended one; the live stream closes with 4401 when a limit ends its session; verify with API and stream tests
- [x] 7.4 The UI's sign-in screen says why the session ended, from a refused request's reason or the status; verify with vitest tests of the session gate
- [x] 7.5 Chart and documents: `sessionIdleTimeoutS` and `sessionMaxLifespanS` in the default environment and the chart's values, the backend and helm READMEs, `architecture.md`, `.env.example` and compose; verify with `python helm/test/check_values.py helm` and `python helm/test/check_render.py helm/charts/xana-pdt` with `KUBECONFIG=/dev/null`
- [x] 7.6 `openspec validate gh-36-operator-sessions --strict` and `openspec validate --all --strict` pass

## 8. Sign-in at the identity provider (decision 9)

- [x] 8.1 Settings `KEYCLOAK_OPERATOR_CLIENT_ID` (`xana-operator`), `KEYCLOAK_OPERATOR_CLIENT_SECRET`, `PUBLIC_URL` and `KEYCLOAK_PUBLIC_URL`, with the checks of *Sign-in settings*; verify with config tests for each scenario, written first, and that `Settings` never prints the secret
- [x] 8.2 `GET /api/auth/login`: the pending sign-in (state, nonce, PKCE verifier, checked `return_to`, the browser's current session, the time) encrypted and authenticated with Fernet under a key made at start, in the cookie `__Secure-xana_signin` (https) or `xana_signin` (http), 10 minutes, nothing kept in memory; the redirect with `scope=openid` and `S256` and no `return_to`; verify with unit tests against a fake identity provider, written first: the redirect's parameters, the challenge from the verifier, the cookie's name and attributes for https and http `PUBLIC_URL`, its value holding nothing in clear, every scenario of *Return to the requested screen* (percent-encoded `//` and `\`, double encoding, tab, newline, carriage return, longer than 1024), memory not growing over 100000 starts, sign-in off
- [x] 8.3 `GET /api/auth/callback`: decode the cookie (age from the token, key of this process), compare `state` in constant time, then `error`, then a missing `code`, then the exchange (at most 8 at once, else `unavailable`) with verifier and secret at `KEYCLOAK_URL`; verify the tokens (task 10.2); remember completed pending sign-ins until they expire (at most 1000); the session as every sign-in (hooks, caps, limits, cookie, the earlier session ended), the `return_to` checked again, and the redirects to `return_to` or `/?signin_error=<kind>` incl. `busy`; verify with tests for every scenario of *Sign-in*, *The return from the identity provider*, *The callback's parameters*, *Sign-in errors*, *Pending sign-ins* and *The sign-in cookie* (altered cookie, cookie from another process, error and code together, no code, replay after success and after failure, 9 concurrent exchanges), and that no code, verifier, token or secret is in a response, redirect or log line
- [x] 8.4 Refresh and the provider-side sign-out on the operator client; `POST /api/auth/logout` answers the end-session address with `Cache-Control: no-store`; remove the password sign-in (`POST /api/auth/connect`) and its refusals; verify with tests for *Sign-out* and the route table
- [x] 8.5 Frontend: the sign-in screen's *Sign in* button to `/api/auth/login?return_to=…`, the messages for `signin_error` (`busy` included), a session ended by its limits and a sign-out; sign-out goes to the end-session address with `location.replace` and keeps it nowhere; the mock signs in without leaving the UI; remove the username and password form; verify with vitest tests of the sign-in screen, the session gate and the data sources, written first, and the mock end-to-end tests
- [x] 8.6 Development realm: the confidential client `xana-operator` (standard flow, PKCE S256, no direct access grants, no `offline_access`, the platform client's claim mappers, the local redirect addresses), compose and `.env.example`; the real-Keycloak tests and the backend end-to-end tests sign in through Keycloak's page; verify by running them against the compose `auth` profile where possible
- [x] 8.7 Chart: `keycloakOperatorClientId`, the lookup of `keycloak-client-secret-xana-operator`, `publicUrl` derived from the Ingress, `keycloakPublicUrl`, the render checks of *The operator client in the chart*, `envs/iff-cluster.sh`; verify with `check_render.py`, `check_values.py` and `helmfile -e default template` with `KUBECONFIG=/dev/null`
- [x] 8.8 Documents: backend and helm READMEs (the flow, the client, the addresses to register, scripts, the upgrade), `architecture.md`; verify by review against the delta specs
- [x] 8.9 Verify on k3d with the DigitalTwin client `xana-operator`: sign-in on Keycloak's page, a temporary password set there, sign-out ending Keycloak's session, a session refused after Keycloak's maximum
- [x] 8.10 `openspec validate gh-36-operator-sessions --strict` and `openspec validate --all --strict` pass

## 9. A missing role is not a missing session

- [x] 9.1 Refuse a signed-in operator without the KMS area's role (deploy, undeploy, upload, removal, verify, import) as `unauthorized` with 403, keeping 401 for no session; verify with KMS API tests and the operator-token tests
- [x] 9.2 `openspec validate gh-36-operator-sessions --strict` and `openspec validate --all --strict` pass

## 10. Verified tokens and HTTPS to the identity provider (decision 10)

- [ ] 10.1 Add `PyJWT[crypto]` (MIT) to `backend/pyproject.toml`, next to the existing `cryptography`; name it and its licence in the backend README's dependencies; verify the backend image builds and the licence scan accepts it
- [x] 10.2 Token verification: `alg` exactly `RS256` checked before any key lookup, the key by `kid` from the realm's published keys (RSA signing keys only), `exp`/`nbf`/`iat` with 30 seconds' leeway, `iss` from `KEYCLOAK_URL` or `KEYCLOAK_PUBLIC_URL`; the ID token's `typ`, `aud`, `azp` and `nonce`; an access token's `typ` and `azp`; for the operator's tokens at the sign-in and after every refresh, and for the service client's token; replace `token_claims` reading unverified claims; verify with unit tests, written first, using keys made in the test: every scenario of *Verified tokens* and *The ID token's checks* (bad signature, `none`, `HS256` with the public key as secret, `PS256`/`RS512`, unknown `kid`, expired, `iat`/`nbf` in the future, another issuer, audience or `azp`, an ID token as access token, a failing service token)
- [x] 10.3 The key cache on the backend's async HTTP client: fetch at first need, on an unknown `kid` at most once per 60 seconds, after an hour; a failed fetch keeps known keys; none known ends the sign-in on `unavailable`; verify with unit tests on a fake clock for every scenario of *The provider's keys*
- [x] 10.4 Settings: `KEYCLOAK_ALLOW_HTTP` (default false); `KEYCLOAK_URL` and `KEYCLOAK_PUBLIC_URL` must be https without it, else the backend doesn't start naming the setting; a start-up warning with it; a start-up warning when `PUBLIC_URL` is http under sign-in; certificates verified; verify with config tests for each scenario of *The identity provider over HTTPS* and *XANA's address over plain HTTP*, and a test that an unverifiable certificate ends the sign-in on `unavailable`
- [x] 10.5 Local environment and CI: the compose `auth` profile, `.env.example` and the CI services job set `KEYCLOAK_ALLOW_HTTP=true`; the real-Keycloak tests verify real tokens; verify by running them against the compose `auth` profile

## 11. Refresh outcomes (decision 14)

- [x] 11.1 The refresh: store the new access, refresh and ID tokens after verification; `invalid_grant`, 401, `invalid_client` or a failing token end the session at once; transport errors and 5xx retried every 12 seconds while the access token is valid, ending it at expiry; one refresh at a time per session; verify with unit tests on the store's fake clock for every scenario of *Session stays fresh* (rotation sending the new refresh token, a passing failure, `invalid_grant`, a failing token, failures until expiry, other sessions unaffected)
- [x] 11.2 Documents: the backend and helm READMEs say that a Keycloak-side sign-out reaches XANA within one access-token lifetime (300 seconds on the platform); open a follow-up issue for back-channel logout; verify by review

## 12. A role per route, no CORS, safe reads, the streams' origin (decisions 4 and 13)

- [x] 12.1 The route table as code: each route under `/api` and each WebSocket carries its class (open, session, read, write, admin, KMS) as in decision 13's table; a missing role answers 403 `unauthorized` naming the roles before the handler runs; verify with the route-table test, written first: it enumerates the app's HTTP and WebSocket routes and fails for a route without exactly one class or a GET/HEAD route of class write, admin or KMS, and, per class, a session without the role is refused and the handler isn't called; plus API tests for every scenario of *Each route's role*, *Reads need a read role*, *Changes need the write role* and *A reader diagnoses*
- [x] 12.2 Review every GET and HEAD route for effects and list the result in the pull request; the only one allowed is the KMS area recording an ended Job's outcome; verify with a test that two reads after a Job ended record it once, and nothing reaches the platform
- [x] 12.3 No CORS: verify with a test that the app installs no CORS middleware and that a preflight and a credentialed request from `https://evil.example` get no `Access-Control-Allow-*` header (*No cross-origin access*), and check the UI's nginx adds none
- [x] 12.4 The streams' origin: one check for `/api/ngsi/ws` and `/ws/run/{id}` before the handshake is accepted: with sign-in on `PUBLIC_URL`'s origin or `WS_ALLOWED_ORIGINS`, a missing `Origin` refused, `Host` not used; with sign-in off today's rule of the live stream for both; verify with stream tests for every scenario of *Origin of the streams*, *Pages from another origin* (run stream) and the live-updates origin scenarios
- [x] 12.5 Frontend: a 403 `unauthorized` shows the refusal and the roles where the request was made, never the sign-in screen; verify with vitest tests of *A missing role is not a missing session*

## 13. Access logs and the audit record (decisions 15 and 16)

- [x] 13.1 A filter on `uvicorn.access` drops the query of requests under `/api/auth/`; verify with a test that runs a sign-in through the app with uvicorn's access logger attached and finds no `code`, `state` or `error_description` in any access line
- [x] 13.2 The UI's nginx logs `/api/auth/` with `$uri`, without the query; verify by building the UI image and requesting `/api/auth/callback?code=x&state=y` through it, and checking its log
- [x] 13.3 The helm README says that the platform's Ingress controller may log the callback's query and how the controller's log format can leave it out, and why the code is of little use there; verify by review
- [x] 13.4 The audit line on logger `xana.audit` (`audit ` and one JSON object: time, event, sub, username, method, route template, run ID, status or outcome), at INFO whatever `LOG_LEVEL`; written by a middleware for every non-safe request under `/api` (refusals included), by the session store for sign-in, sign-out and session end, and by the run manager for each round's start and end (`service` for triggered rounds); verify with tests for every scenario of *Audit record*, including `LOG_LEVEL=WARNING` and a full session whose audit lines hold no token, code, cookie, session id, query, body or path parameter other than the run ID
- [x] 13.5 Documents: the backend README describes the audit line's fields and where it goes; verify by review

## 14. Plain HTTP in the chart (decision 17)

- [x] 14.1 Chart: `allowHttp` (default false) in the default environment, the chart's values, `check_values.py` and the README table; with sign-in on the render stops for an http `PUBLIC_URL` (given or derived), `keycloakUrl` or `keycloakPublicUrl` unless `allowHttp`, and passes `KEYCLOAK_ALLOW_HTTP=true` with it when Keycloak's address is http; verify with `check_render.py` cases for every scenario of *Plain HTTP only when allowed* and `helmfile -e default template` with `KUBECONFIG=/dev/null`
- [x] 14.2 Local k3d: the cluster's environment values set `allowHttp: true`; verify by deploying to k3d with sign-in on

## 15. Verification

- [x] 15.1 On k3d with the DigitalTwin clients: sign-in with verified tokens, a refused refresh after ending the session in Keycloak's admin console (XANA's session ends within 5 minutes), a reader refused a confirm and an alert action, a sibling-origin WebSocket refused, the audit lines in the backend's log, no code in the backend's or the UI proxy's access log; record what was run in the pull request
- [ ] 15.2 Check every scenario of the delta specs against the implementation and report the result per scenario in the pull request
- [x] 15.3 Every requirement of the change is at most 500 characters; `openspec validate gh-36-operator-sessions --strict` and `openspec validate --all --strict` pass

## 16. Sessions, their streams and the provider's session

- [x] 16.1 Both streams last as long as the operator's session and read role (`app/api/stream_session.py`): 4401 for an ended session, 4403 for a role that is gone. Verified: `tests/test_session_end.py` for sign-out, the idle limit, a refused refresh and a role taken away, with another operator's stream that goes on; they fail without it.
- [x] 16.2 One rule for ending a session at the provider: not while another live session shares its `sid`, except by a sign-out. Verified: `tests/test_session_end.py` (an orphan at its limit, a limit a request finds, an eviction) and `tests/test_sessions_real.py` against the real Keycloak.
- [x] 16.3 The tokens of one session name one user, and a request never uses another operator's company; the dataspace connection's background tasks run outside the request that started them. Verified: `tests/test_session_end.py`.

## Workflow follow-up

- Order: DigitalTwin `gh-1414-keycloak-xana-user-management` first (it creates the clients and roles), then this change, then `tenant-user-management`, on k3d and upstream alike.
- Follow-up issue: back-channel logout from the identity provider (decision 14), #193.
- Archive after merge with `/opsx:archive`.
