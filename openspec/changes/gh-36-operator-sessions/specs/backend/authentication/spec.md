# Spec Delta

## MODIFIED Requirements

### Requirement: Sign-in
An operator SHALL sign in at the identity provider's own sign-in page, through the OpenID Connect authorization code flow with PKCE (`S256`), on the dedicated confidential client `KEYCLOAK_OPERATOR_CLIENT_ID` (default `xana-operator`); the backend SHALL NOT take a username or password itself. A completed sign-in SHALL start a session for that operator only, as a session cookie in their browser, and SHALL NOT change any other operator's session.

#### Scenario: Valid credentials
- **WHEN** the operator signs in at the provider and the provider sends the browser back with a code and the right `state`
- **THEN** the backend exchanges the code with the PKCE verifier and the client secret at the provider's token endpoint, the session is valid, the answer sets the session cookie and redirects to the screen that was requested, and the session shows the user, factory and company from the token

#### Scenario: As every sign-in
- **WHEN** a sign-in completes
- **THEN** the steps after sign-in run, the limit on sessions holds, and the limits on the session's life count from it

#### Scenario: Wrong credentials
- **WHEN** the operator enters wrong credentials on the provider's page
- **THEN** the provider's page refuses them and counts the attempt for its brute-force protection, the browser stays there, and XANA starts no session and sees no password

#### Scenario: First sign-in with a temporary password
- **WHEN** a user whose password is temporary (required action `UPDATE_PASSWORD`) signs in
- **THEN** the provider's page asks for a new password first, and after it is set the user lands signed in in XANA, on the screen that was requested; XANA never sees either password

#### Scenario: Provider unreachable
- **WHEN** the identity provider cannot be reached for the exchange of the code
- **THEN** no session starts, and the browser is redirected to `/?signin_error=unavailable`

#### Scenario: Factory setting
- **WHEN** the token has no factory claim and a factory is configured
- **THEN** the session shows the configured factory

#### Scenario: A second operator signs in
- **WHEN** operator A is signed in, and operator B signs in from another browser
- **THEN** both sessions are valid, A's browser still shows A, and B's shows B

#### Scenario: Signing in again in the same browser
- **WHEN** a browser that holds a session starts a sign-in and completes it, as the same or another operator
- **THEN** its earlier session ends, at the backend and at the provider, and only the new one is valid

### Requirement: Session stays fresh
The backend SHALL refresh each session's token, at the operator client, 60 seconds before it expires, as long as the session is within its limits (see "Limits on a session's life"); a session past a limit SHALL NOT be refreshed again. After 5 failed refreshes in a row, that session SHALL end; other sessions SHALL NOT be affected.

#### Scenario: Beyond the token's life
- **WHEN** the operator stays signed in for longer than a token lasts
- **THEN** the token is replaced and the session stays valid

#### Scenario: A passing failure
- **WHEN** a refresh fails, and a later try succeeds
- **THEN** the session stays valid

#### Scenario: The provider's session ended
- **WHEN** the provider no longer grants a refresh, because its single sign-on session ended (its idle or longest time, or an administrator ended it)
- **THEN** the refreshes fail, and after 5 in a row that session ends, as for any failed refresh

#### Scenario: Repeated failures
- **WHEN** 5 refreshes in a row of one session fail
- **THEN** that session is no longer valid and no token of it is used, while the sessions of other operators stay valid

### Requirement: Sign-out
An operator SHALL be able to sign out, which ends their own session at the backend and at the identity provider, and clears the session cookie. The answer SHALL give the provider's end-session address for the browser to go to, so that the provider's single sign-on session ends in the browser too. Other operators' sessions SHALL NOT be affected.

#### Scenario: Sign out
- **WHEN** the operator signs out
- **THEN** their session is no longer valid, the cookie is cleared, the provider has been told to end it, and the answer gives the end-session address with the session's ID token as `id_token_hint`, `post_logout_redirect_uri` `<PUBLIC_URL>/` and the operator client's ID

#### Scenario: The provider's session ends too
- **WHEN** the browser goes to the end-session address it was given, and then starts a sign-in
- **THEN** the provider asks for the username and password again, and does not sign the operator straight back in

#### Scenario: Provider unreachable at sign-out
- **WHEN** the provider cannot be reached during sign-out
- **THEN** the session still ends at the backend

#### Scenario: Others stay signed in
- **WHEN** operators A and B are signed in, and A signs out
- **THEN** B's session is still valid, and B's requests still carry B's token

#### Scenario: A cookie after sign-out
- **WHEN** a request presents the cookie of a session that was signed out
- **THEN** it is refused as `unauthorized` with status 401

### Requirement: Token for platform services
Requests to the context broker, the history store and the ontology store made for a request under `/api` SHALL carry the token of the operator who made that request. A run an operator starts or continues SHALL carry that operator's token for the round their request starts, while their session is valid, and no token after it ends. Without sign-in, they SHALL carry no token.

#### Scenario: Broker that requires a token
- **WHEN** an operator is signed in, and a run they started reads from a broker that requires a token
- **THEN** the broker accepts the requests

#### Scenario: Two operators
- **WHEN** operators A and B are signed in, and each reads an entity in the Data Explorer
- **THEN** A's request reaches the broker with A's token, and B's with B's

#### Scenario: Nobody signed in
- **WHEN** the session of the operator who started a round has ended, by sign-out, failed refreshes or a restart, and the round reads from a broker that requires a token
- **THEN** the round's further calls carry no token, and the run shows that the source is unavailable, as for any unavailable source

#### Scenario: Another operator continues a run
- **WHEN** operator B answers a clarification on a run operator A started
- **THEN** the round that B's answer starts carries B's token

### Requirement: Session after a restart
A session SHALL NOT survive a backend restart. Tokens and sessions SHALL be held only in memory.

#### Scenario: Restart
- **WHEN** the backend restarts while operators are signed in
- **THEN** their cookies are no longer accepted, requests are refused with 401, and each session is valid again only after that operator signs in again

### Requirement: Credentials stay secret
Passwords, tokens, authorization codes, PKCE verifiers, the operator client's secret and session identifiers SHALL NOT appear in logs or API responses, other than the session cookie set at the end of the sign-in and the session's ID token as `id_token_hint` in the end-session address of the sign-out's answer, which the browser hands to the provider.

#### Scenario: Full session
- **WHEN** an operator signs in, the token is refreshed and the operator signs out
- **THEN** no response body, redirect address or log line contains a token, the code, the verifier, the client's secret or the session identifier, except the ID token in the sign-out's end-session address

### Requirement: Rights on the factory's data
The session status SHALL say whether the operator who asks may read the factory's data (Factory-Admin or Factory-Reader) and change it (Factory-Admin), from the roles on the platform's client and in the realm, as the context broker checks them, and SHALL name the roles that may. Without a valid session it SHALL say neither.

#### Scenario: Reader
- **WHEN** the operator has Factory-Reader on the platform's client or in the realm
- **THEN** the status says they may read and may not change the data

#### Scenario: Administrator
- **WHEN** the operator has Factory-Admin on the platform's client or in the realm
- **THEN** the status says they may read and change the data

#### Scenario: No platform role
- **WHEN** the operator has only other roles, Factory-Writer or a role on another client
- **THEN** the status says they may neither read nor change the data

#### Scenario: Each operator sees their own rights
- **WHEN** an administrator and a reader are signed in from two browsers, and each asks for the session status
- **THEN** the administrator's says read and change, and the reader's says read only

## ADDED Requirements

### Requirement: Starting the sign-in
Starting the sign-in (`GET /api/auth/login`) SHALL redirect the browser to the identity provider's authorization endpoint with a fresh `state`, `nonce` and PKCE challenge, the redirect address `<PUBLIC_URL>/api/auth/callback` and the scope `openid` only, never `offline_access`.

#### Scenario: The redirect to the identity provider
- **WHEN** a browser starts the sign-in
- **THEN** it is redirected (302) to the provider's authorization endpoint of the configured realm with `response_type=code`, the operator client's ID, the redirect address `<PUBLIC_URL>/api/auth/callback`, `scope=openid`, a `state`, a `nonce`, a `code_challenge` and `code_challenge_method=S256`, and gets a short-lived sign-in cookie; the challenge is the base64url SHA-256 of a verifier that never leaves the backend

#### Scenario: No offline access
- **WHEN** a browser starts the sign-in
- **THEN** the requested scope is `openid` and nothing else, so the refresh token is bound to the provider's single sign-on session, and the provider's own idle and longest session times apply to it

### Requirement: The return from the identity provider
The backend SHALL accept a return (`GET /api/auth/callback`) only for a sign-in this browser started: the sign-in cookie SHALL name a pending sign-in, at most 10 minutes old, whose `state` equals the returned one. Each pending sign-in SHALL be used at most once, whatever the outcome. Otherwise no code SHALL be exchanged and no session SHALL start.

#### Scenario: State does not match
- **WHEN** the browser returns with a `state` other than the one of its pending sign-in
- **THEN** no code is exchanged, no session starts, and the browser is redirected to `/?signin_error=state`

#### Scenario: No pending sign-in
- **WHEN** a browser returns without the sign-in cookie, or with one that names no pending sign-in
- **THEN** no code is exchanged, and the browser is redirected to `/?signin_error=state`

#### Scenario: Expired
- **WHEN** the browser returns more than 10 minutes after starting the sign-in
- **THEN** no code is exchanged, and the browser is redirected to `/?signin_error=state`

#### Scenario: Used twice
- **WHEN** a return with the right `state` is replayed after the sign-in it completed, or after it failed
- **THEN** the second return is refused with `/?signin_error=state`, and no second session starts

### Requirement: The ID token's checks
The ID token from the exchange SHALL carry the pending sign-in's `nonce`, the provider as its issuer (`KEYCLOAK_URL` or `KEYCLOAK_PUBLIC_URL`, followed by `/realms/<realm>`), and the operator client in its audience, and as `azp` when the audience names several. Otherwise no session SHALL start.

#### Scenario: Nonce does not match
- **WHEN** the ID token from the exchange carries another `nonce`, another issuer, or an audience without the operator client
- **THEN** no session starts, and the browser is redirected to `/?signin_error=failed`

### Requirement: Sign-in errors
A failed sign-in SHALL redirect the browser to `/?signin_error=<kind>`: `denied` when the provider answered `access_denied`, `state` for no, an unknown, an expired, a used or a different `state`, `unavailable` when the provider could not be reached or failed, and `failed` for any other refusal or a token that doesn't match. The provider's own error description SHALL NOT be shown or passed on, and a session the browser held SHALL stay.

#### Scenario: Access denied
- **WHEN** the provider sends the browser back with `error=access_denied`
- **THEN** no session starts, and the browser is redirected to `/?signin_error=denied`, without the provider's description

#### Scenario: The exchange is refused
- **WHEN** the provider refuses the exchange of the code, for example a code already used or a wrong client secret
- **THEN** no session starts, and the browser is redirected to `/?signin_error=failed`

#### Scenario: The earlier session stays on failure
- **WHEN** a browser that holds a session starts a sign-in that fails
- **THEN** its earlier session stays valid

### Requirement: Return to the requested screen
Starting the sign-in SHALL take an optional `return_to`, the screen to open after it, and SHALL accept only a path of XANA's own origin: one starting with a single `/`, without a backslash, a scheme, a host or control characters. Anything else SHALL be ignored, and the sign-in SHALL end on `/`.

#### Scenario: A screen of XANA
- **WHEN** the sign-in starts with `return_to=/explorer?type=Machine`
- **THEN** after the sign-in the browser is redirected to `/explorer?type=Machine`

#### Scenario: Another site
- **WHEN** the sign-in starts with `return_to` `https://evil.example/`, `//evil.example/` or `/\evil.example`
- **THEN** after the sign-in the browser is redirected to `/`

### Requirement: Sign-in settings
The backend SHALL read the operator client's ID `KEYCLOAK_OPERATOR_CLIENT_ID` (default `xana-operator`) and secret `KEYCLOAK_OPERATOR_CLIENT_SECRET`, and XANA's address as browsers reach it, `PUBLIC_URL`; with sign-in on, the secret and `PUBLIC_URL` SHALL be required, or the backend SHALL NOT start, naming the setting and no secret. `KEYCLOAK_CLIENT_ID` (default `scorpio`) SHALL stay the platform's client whose roles are read; no operator signs in through it.

#### Scenario: Sign-in without the client's secret
- **WHEN** `KEYCLOAK_URL` is set and `KEYCLOAK_OPERATOR_CLIENT_SECRET` is not
- **THEN** the backend does not start, saying "KEYCLOAK_OPERATOR_CLIENT_SECRET is required when KEYCLOAK_URL is set"

#### Scenario: Sign-in without XANA's address
- **WHEN** `KEYCLOAK_URL` is set and `PUBLIC_URL` is not
- **THEN** the backend does not start, saying "PUBLIC_URL is required when KEYCLOAK_URL is set"

#### Scenario: Never shown
- **WHEN** operators sign in and out, and the backend logs at debug level
- **THEN** the client's secret is in no response, log line or error message

### Requirement: Addresses as browsers reach them
`KEYCLOAK_PUBLIC_URL`, the identity provider as browsers reach it, SHALL default to `KEYCLOAK_URL` and SHALL be set only with it. The browser SHALL be sent to the provider under `KEYCLOAK_PUBLIC_URL`, and the backend SHALL call it under `KEYCLOAK_URL`. `PUBLIC_URL` and `KEYCLOAK_PUBLIC_URL` SHALL be `http` or `https` addresses without a query or fragment, or the backend SHALL NOT start, naming the setting.

#### Scenario: Not a web address
- **WHEN** `PUBLIC_URL` or `KEYCLOAK_PUBLIC_URL` is `javascript:alert(1)`, or has a query
- **THEN** the backend does not start, naming that setting

#### Scenario: The provider as browsers reach it
- **WHEN** `KEYCLOAK_URL` is `http://keycloak:8080`, an address only the backend reaches, and `KEYCLOAK_PUBLIC_URL` is `http://localhost:8081`
- **THEN** the browser is sent to `http://localhost:8081/realms/<realm>/protocol/openid-connect/auth`, and the backend exchanges the code at `http://keycloak:8080/realms/<realm>/protocol/openid-connect/token`

### Requirement: The sign-in cookie
The sign-in cookie SHALL be HttpOnly, SameSite=Lax (so that the browser sends it on the return from the provider's site), limited to the path `/api/auth`, Secure when `PUBLIC_URL` is an `https` address, valid for at most 10 minutes, and hold only a random identifier of at least 128 bits; the `state`, `nonce` and verifier SHALL stay in the backend's memory. The return SHALL clear it, whatever its outcome.

#### Scenario: Cookie attributes
- **WHEN** a browser starts the sign-in, with `PUBLIC_URL` an `https` address
- **THEN** the sign-in cookie is HttpOnly, SameSite=Lax, Secure, has the path `/api/auth` and a lifetime of 10 minutes, and its value is neither the `state`, the `nonce` nor the verifier

#### Scenario: Cleared on the return
- **WHEN** the browser returns from the provider, successfully or not
- **THEN** the answer clears the sign-in cookie

### Requirement: Pending sign-ins
At most 1000 sign-ins SHALL be pending at once; starting one more SHALL drop the oldest pending one.

#### Scenario: Too many pending sign-ins
- **WHEN** 1000 sign-ins are pending, and another browser starts one
- **THEN** the oldest pending sign-in is dropped, its return is refused with `/?signin_error=state`, and the new one completes

### Requirement: Session cookie
The session cookie SHALL be HttpOnly and SameSite=Strict, valid for the whole site path, hold only a random identifier of at least 128 bits, and be marked Secure when the UI is served over HTTPS. It SHALL carry no token, name or role.

#### Scenario: Cookie attributes
- **WHEN** an operator signs in through the UI over HTTPS
- **THEN** the cookie is HttpOnly, SameSite=Strict and Secure, and its value is not the token

#### Scenario: Plain HTTP
- **WHEN** an operator signs in through the UI over plain HTTP, as in the local environment
- **THEN** the cookie is HttpOnly and SameSite=Strict, without Secure, and sign-in works

### Requirement: The API requires a session
With sign-in on, every route under `/api` and the run stream `/ws/run/{id}` SHALL require a valid session, except the auth configuration, the start of the sign-in, the return from the identity provider and the session status. A request without one SHALL be refused as `unauthorized` with 401 before it does anything. The webhooks under `/events`, the deployer's routes under `/internal/kms` and `/healthz` SHALL keep their own checks.

#### Scenario: No cookie
- **WHEN** sign-in is on, and a request to any other route under `/api` has no session cookie
- **THEN** it is answered 401 `unauthorized`, and nothing is read from or written to the platform

#### Scenario: An expired session
- **WHEN** a request presents the cookie of a session that ended after failed refreshes
- **THEN** it is answered 401 `unauthorized`

#### Scenario: Streams
- **WHEN** a WebSocket to `/api/ngsi/ws` or `/ws/run/{id}` is opened without a valid session
- **THEN** it is refused, and no message is sent on it

#### Scenario: Open routes
- **WHEN** a client without a session asks for the auth configuration or the session status, starts a sign-in or returns from the identity provider
- **THEN** it is answered as before, and the status says no session is valid

#### Scenario: Webhooks
- **WHEN** a machine event arrives at `/events/ngsi` with the configured secret and no session cookie
- **THEN** it is accepted as before

#### Scenario: Sign-in off
- **WHEN** sign-in is off
- **THEN** every route works without a session, as before

### Requirement: The UI's request header on changes
With sign-in on, every request that is not GET, HEAD or OPTIONS, the sign-out included, SHALL carry the request header `X-XANA-Request: 1`. The sign-in, a browser navigation, is protected by its `state` bound to the sign-in cookie instead. A request without it SHALL be refused as `forbidden` with 403 before it does anything.

#### Scenario: A form posted from another site
- **WHEN** a request that changes something arrives with a valid session cookie and without the header
- **THEN** it is refused with 403, and nothing changes

#### Scenario: The UI
- **WHEN** the UI changes something for a signed-in operator
- **THEN** the request carries the header and is accepted

### Requirement: Role checks of the requesting operator
Every role check of a request - reading and changing the factory's data, KMS deploy and import, and the session status - SHALL use the roles in the token of the operator who made the request, never another operator's.

#### Scenario: A reader while an administrator is signed in
- **WHEN** an administrator is signed in in one browser, and a reader in another tries to change an attribute
- **THEN** the reader's change is refused as `unauthorized`, naming the write role, and nothing reaches the broker

#### Scenario: KMS deploy
- **WHEN** an operator with `kms-admin` and one without are signed in, and the one without starts a deploy
- **THEN** it is refused, and no Job is created

### Requirement: Limits on sessions
The backend SHALL hold at most 200 sessions at once. When a sign-in would exceed this, the session used least recently SHALL end, at the backend and at the provider.

#### Scenario: Too many sessions
- **WHEN** 200 sessions exist, and another operator signs in
- **THEN** the sign-in succeeds, the least recently used session ends, and its next request is refused with 401

### Requirement: Limits on a session's life
With sign-in on, the backend SHALL end an operator's session after `SESSION_IDLE_TIMEOUT_S` seconds without activity (default 28800, 8 hours) and `SESSION_MAX_LIFESPAN_S` seconds after its sign-in (default 86400, 24 hours), whatever the identity provider would still grant, and SHALL do so when the limit is reached, whether or not a request arrives.

#### Scenario: Idle
- **WHEN** an operator makes no request for longer than `SESSION_IDLE_TIMEOUT_S`
- **THEN** their session is no longer valid

#### Scenario: Absolute limit
- **WHEN** `SESSION_MAX_LIFESPAN_S` has passed since an operator signed in, even if they made requests all the time
- **THEN** their session is no longer valid

#### Scenario: Others are not affected
- **WHEN** operator A's session reaches a limit while operator B keeps working
- **THEN** B's session stays valid

### Requirement: Activity
Activity SHALL be a request carrying the session that needs one, and the opening of a WebSocket with it. The session status SHALL NOT count as activity, nor SHALL the session's own token refresh.

#### Scenario: Activity keeps it
- **WHEN** an operator makes a request before `SESSION_IDLE_TIMEOUT_S` has passed since their last one
- **THEN** the session stays valid, and the idle time counts again from that request

#### Scenario: The status does not count
- **WHEN** an open browser asks only for the session status, every minute, for longer than `SESSION_IDLE_TIMEOUT_S`
- **THEN** the session ends after `SESSION_IDLE_TIMEOUT_S` without activity, and the status then says it is not valid, with the reason `session_idle`

#### Scenario: The refresh does not count
- **WHEN** a session is idle for longer than `SESSION_IDLE_TIMEOUT_S` while its token is due for refresh
- **THEN** the token is not refreshed again, and the session ends without a request arriving

### Requirement: A session ended by its limits
A session that reaches a limit SHALL end as a sign-out does: no further refresh, no token of it used, the provider told to end it, its live stream closed as for an ended session. The next request carrying its cookie SHALL be refused as `unauthorized` with status 401, with the reason `session_idle` or `session_expired`, and SHALL clear the cookie.

#### Scenario: The next request
- **WHEN** an operator's session ended after `SESSION_IDLE_TIMEOUT_S` without activity, and their browser sends a request with its cookie
- **THEN** the request is refused with 401, the reason `session_idle`, and the cookie cleared, and the provider has been told to end the session

#### Scenario: After the absolute limit
- **WHEN** an operator's session ended `SESSION_MAX_LIFESPAN_S` after sign-in, and their browser sends a request with its cookie
- **THEN** the request is refused with 401, the reason `session_expired`, and the cookie cleared

#### Scenario: The live stream closes
- **WHEN** an operator's session reaches a limit while their live stream is open
- **THEN** the stream is closed as for an ended session, and other operators' streams go on

### Requirement: The status tells the limits
The session status SHALL say, for a valid session, in how many seconds each limit is reached, and, asked with the cookie of a session a limit ended, which limit ended it.

#### Scenario: Valid session
- **WHEN** a signed-in operator asks for the session status
- **THEN** it says in how many seconds the idle limit and the absolute limit are reached

#### Scenario: Ended session
- **WHEN** the browser of a session that ended without activity asks for the session status
- **THEN** it says the session is not valid, with the reason `session_idle`

### Requirement: Session limit settings
`SESSION_IDLE_TIMEOUT_S` and `SESSION_MAX_LIFESPAN_S` SHALL be whole numbers of seconds greater than 0, and the idle limit SHALL NOT exceed the absolute limit. Otherwise the backend SHALL NOT start, and SHALL say which setting is wrong, without showing any secret.

#### Scenario: Defaults
- **WHEN** neither setting is given
- **THEN** sessions end after 8 hours without activity and 24 hours after sign-in

#### Scenario: Zero or negative
- **WHEN** either setting is 0 or negative
- **THEN** the backend does not start, and the message names that setting

#### Scenario: Idle longer than the absolute limit
- **WHEN** `SESSION_IDLE_TIMEOUT_S` is greater than `SESSION_MAX_LIFESPAN_S`
- **THEN** the backend does not start, and the message names both settings
