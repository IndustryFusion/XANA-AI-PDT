# Tasks

Coverage of the changed backend and frontend code stays above 80 %; each group lands its own tests and documents.

## 1. Sessions per operator (backend)

- [ ] 1.1 Replace the one session with a session store: sign-in creates a session under a random 256-bit id, its own tokens and refresh task, at most 200 (least recently used ends), a second sign-in in the same browser ends the earlier one; verify with unit tests against a fake identity provider: two operators at once, refresh per session, 5 failed refreshes end only that session, the 201st sign-in ends the least recently used, re-sign-in in one browser
- [ ] 1.2 Set and clear the cookie `xana_session` (HttpOnly, SameSite=Strict, Path=/, Secure when the UI's proxy forwards HTTPS); verify with API tests of the cookie attributes over HTTP and forwarded HTTPS, and that sign-out clears it
- [ ] 1.3 Sign-out ends only the caller's session, at the backend and the provider; verify with a test that B keeps their session and token after A signs out, and that A's old cookie gets 401
- [ ] 1.4 Add the per-request operator (subject, username, realm and client roles, token) as one dependency on the `/api` routers and the WebSockets, refusing with 401 with sign-in on, except auth config, status and sign-in; document it in the backend README as the contract for later routes; verify with a route-table test that every `/api` and `/ws` route except the three is refused without a cookie, that `/events`, `/internal/kms` and `/healthz` keep their own checks, and that nothing is refused with sign-in off
- [ ] 1.5 Require `X-XANA-Request: 1` on every non-GET/HEAD/OPTIONS request with sign-in on, the sign-in included; verify with API tests (403 without it, nothing changed) and that the WebSockets still check the origin
- [ ] 1.6 Make the broker, history, ontology, health, KMS, explorer, IFRIC and agent token sources read the requesting operator's token; verify with tests where two operators read through the explorer and each request reaches a fake broker with its own token, and a reader's change is refused while an administrator is signed in elsewhere (also for a KMS deploy)
- [ ] 1.7 Record per round of an operator's run the session that started it (start, clarify, confirm, reopen) and use its token while valid, none after; verify with run tests: B's clarification carries B's token, a round after A's sign-out carries no token and shows the source unavailable
- [ ] 1.8 Session status and data rights are the requesting operator's; health access is checked with the requesting operator's token only, and lists no machine-events entry; verify with tests of two operators asking within the cache time
- [ ] 1.9 Keep passwords, tokens and session ids out of logs and response bodies; extend the existing full-session test with two operators and the cookie value

## 2. Background work on the service identity (backend)

- [ ] 2.1 Remove the operator fallback from triggered runs and the machine watch; without a service client and with sign-in on, the machine watch is `not_configured` with the reason, events still start runs without a token; verify with machine-event tests for each case and that an operator's sign-in or sign-out changes nothing
- [ ] 2.2 Run the live-updates subscription on the service identity (create when it has a token, renew on its renewal, delete only on shutdown, `not_configured` without it); verify with live-update tests including sign-out leaving the subscription in place
- [ ] 2.3 Gate `/api/ngsi/ws` by session and read role, and close a socket when its session ends; verify with stream tests: no role is refused naming the roles, A's sign-out closes only A's stream
- [ ] 2.4 Health: `machine_events` `not_configured` without a service client under sign-in; verify with health tests

## 3. Frontend

- [ ] 3.1 Send credentials and `X-XANA-Request: 1` from the backend HTTP source; verify with the source tests
- [ ] 3.2 On any 401 from a session route, show the sign-in screen and return to the requested screen after signing in; sign-out ends only this browser's session; verify with component tests of the session gate
- [ ] 3.3 Drop the machine-events row from "Your access" on the System screen, keeping it in the dependency health; verify with the System screen test

## 4. Local environment, chart and documents

- [ ] 4.1 Development realm (`backend/keycloak/realm-iff.json`): a second operator with Factory-Reader only, and the `xana-events` service account with `scorpio` Factory-Reader; verify by signing in as both against the compose `auth` profile and seeing live updates arrive with nobody signed in
- [ ] 4.2 Chart: activate the `keycloak-client-secret-xana` lookup, default `KEYCLOAK_SERVICE_CLIENT_ID=xana` when the Secret is found, `NOTES` when it isn't; verify with `helmfile -e default template` with `KUBECONFIG=/dev/null`, and with a rendered lookup present and absent
- [ ] 4.3 Update `architecture.md` (Sign-in paragraph, machine events identity, API table, live updates) and the backend and helm READMEs (sessions, the header, restarts, how a script signs in, the service client); verify by review against the delta specs

## 5. End-to-end verification

- [ ] 5.1 Playwright e2e against the real Keycloak of the compose `auth` profile: two browser contexts sign in as the administrator and the reader at once, each sees its own user and rights, the reader's edit is refused while the administrator's succeeds, the reader's sign-out leaves the administrator signed in; verify the spec passes in `frontend/e2e/backend/`
- [ ] 5.2 Against the real Keycloak and broker: a request without a cookie gets 401, a cross-origin form post without the header gets 403, a backend restart sends both browsers to the sign-in screen; record what was run in the pull request
- [ ] 5.3 Check every scenario of the delta specs against the implementation and report the result per scenario in the pull request
- [ ] 5.4 `openspec validate operator-sessions --strict` passes

## 6. The service client subscribes (found on k3d: `xana` with `Factory-Reader` only was refused a subscription with 403)

- [ ] 6.1 Name what the service client needs where a refusal of the context broker is reported: the live-updates subscription's 401/403 reason and the machine watch's 401/403 state say `Factory-Reader` and `Subscriber`, or `Factory-Admin`, on the platform's client; an MQTT refusal still names the read role, which is what the MQTT broker checks; the health hint for `machine_events` says the same; verify with live-update, machine-event and health tests
- [ ] 6.2 Development realm (`backend/keycloak/realm-iff.json`): the client role `Subscriber` on `scorpio`, held by the `xana-events` service account next to `Factory-Reader`; verify the realm file parses and the service account holds both
- [ ] 6.3 Documents: the backend README (the identity, the development realm, live updates on the platform), the helm README (machine events, live updates) and `helm/environment/default.yaml` (`keycloakServiceClientId`, `KEYCLOAK_SERVICE_CLIENT_SECRET`) say the service client needs `Factory-Reader` and `Subscriber`; verify by review against the delta specs

## 7. Limits on a session's life (decision 8)

- [ ] 7.1 Settings `SESSION_IDLE_TIMEOUT_S` (28800) and `SESSION_MAX_LIFESPAN_S` (86400), positive, idle not above the maximum, else the backend doesn't start naming the setting; verify with config tests for the defaults, 0, a negative value and idle above the maximum
- [ ] 7.2 The session store ends a session at either limit, lazily when its cookie is resolved and in the background (the refresh sleeps at most until the next limit and no longer refreshes past it), as a sign-out does; requests that need a session and the WebSocket handshake count as activity, the status and the refresh don't; it remembers which limit ended the last 200 sessions; verify with unit tests on the store's fake clock: idle expiry, absolute expiry with constant activity, a request resets the idle time, status polling doesn't, the background refresh stops and the provider is told, other sessions go on
- [ ] 7.3 The API: the next request with an ended session's cookie is refused with 401, `details.reason` `session_idle` or `session_expired`, and clears the cookie; the status says the limits of a valid session and the reason for an ended one; the live stream closes with 4401 when a limit ends its session; verify with API and stream tests
- [ ] 7.4 The UI's sign-in screen says why the session ended, from a refused request's reason or the status; verify with vitest tests of the session gate
- [ ] 7.5 Chart and documents: `sessionIdleTimeoutS` and `sessionMaxLifespanS` in the default environment and the chart's values, the backend and helm READMEs, `architecture.md`, `.env.example` and compose; verify with `python helm/test/check_values.py helm` and `python helm/test/check_render.py helm/charts/xana-pdt` with `KUBECONFIG=/dev/null`
- [ ] 7.6 `openspec validate operator-sessions --strict` passes

## 8. Sign-in at the identity provider (decision 9)

- [ ] 8.1 Settings `KEYCLOAK_OPERATOR_CLIENT_ID` (`xana-operator`), `KEYCLOAK_OPERATOR_CLIENT_SECRET`, `PUBLIC_URL` and `KEYCLOAK_PUBLIC_URL`, with the checks of *Sign-in settings*; verify with config tests for each scenario, written first, and that `Settings` never prints the secret
- [ ] 8.2 `GET /api/auth/login`: pending sign-in (state, nonce, PKCE verifier) in memory under the cookie `xana_signin`, at most 1000, 10 minutes, the redirect with `scope=openid` and `S256`, `return_to` limited to own paths, the browser's current session noted; verify with unit tests against a fake identity provider, written first: the redirect's parameters, the challenge from the verifier, the cookie's attributes over HTTP and HTTPS, `return_to` refused for other sites, sign-in off
- [ ] 8.3 `GET /api/auth/callback`: single use, age, state, the exchange with verifier and secret at `KEYCLOAK_URL`, the ID token's nonce, issuer and audience, the session as every sign-in (hooks, cap, limits, cookie, the earlier session ended), and the redirects to `return_to` or `/?signin_error=<kind>`; verify with tests for every scenario of *Sign-in*, *The return from the identity provider* and *The sign-in cookie*, and that no code, verifier, token or secret is in a response, redirect or log line
- [ ] 8.4 Refresh and the provider-side sign-out on the operator client; `POST /api/auth/logout` answers the end-session address; remove the password sign-in (`POST /api/auth/connect`) and its refusals; verify with tests for *Sign-out*, *Session stays fresh* and the route table
- [ ] 8.5 Frontend: the sign-in screen's *Sign in* button to `/api/auth/login?return_to=…`, the messages for `signin_error`, a session ended by its limits and a sign-out; sign-out goes to the end-session address; the mock signs in without leaving the UI; remove the username and password form; verify with vitest tests of the sign-in screen, the session gate and the data sources, written first, and the mock end-to-end tests
- [ ] 8.6 Development realm: the confidential client `xana-operator` (standard flow, PKCE S256, no direct access grants, no `offline_access`, the platform client's claim mappers, the local redirect addresses), compose and `.env.example`; the real-Keycloak tests and the backend end-to-end tests sign in through Keycloak's page; verify by running them against the compose `auth` profile where possible
- [ ] 8.7 Chart: `keycloakOperatorClientId`, the lookup of `keycloak-client-secret-xana-operator`, `publicUrl` derived from the Ingress, `keycloakPublicUrl`, the render checks of *The operator client in the chart*, `envs/iff-cluster.sh`; verify with `check_render.py`, `check_values.py` and `helmfile -e default template` with `KUBECONFIG=/dev/null`
- [ ] 8.8 Documents: backend and helm READMEs (the flow, the client, the addresses to register, scripts, the upgrade), `architecture.md`; verify by review against the delta specs
- [ ] 8.9 Verify on k3d with the DigitalTwin client `xana-operator`: sign-in on Keycloak's page, a temporary password set there, sign-out ending Keycloak's session, a session refused after Keycloak's maximum
- [ ] 8.10 `openspec validate operator-sessions --strict` passes

## 9. A missing role is not a missing session

- [ ] 9.1 Refuse a signed-in operator without the KMS area's role (deploy, undeploy, upload, removal, verify, import) as `unauthorized` with 403, keeping 401 for no session; verify with KMS API tests and the operator-token tests
- [ ] 9.2 `openspec validate operator-sessions --strict` passes

## Workflow follow-up

- Order: DigitalTwin `gh-1414-keycloak-xana-user-management` first (it creates the clients and roles), then `operator-sessions`, then `tenant-user-management`, on k3d and upstream alike; this change is the second.
- Rename the change to `gh-<issue>-operator-sessions` once the upstream issue exists, and set the `Issue:` line.
- Upstream after `gh-1414-keycloak-xana-user-management` (DigitalTwin) or together with it; `tenant-user-management` builds on this change.
- Archive after merge with `/opsx:archive`.
