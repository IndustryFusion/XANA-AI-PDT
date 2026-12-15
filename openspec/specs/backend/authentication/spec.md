# backend/authentication Specification

## Purpose
Defines how an operator signs in through the identity provider, how the backend keeps the session, and how its token reaches platform services.

## Requirements

### Requirement: Sign-in is optional
Sign-in SHALL be on only when an identity provider address is configured. When it is off, the backend SHALL work as it does without one, and SHALL report that sign-in is not required.

#### Scenario: Not configured
- **WHEN** no identity provider address is configured
- **THEN** the auth configuration reports sign-in as not enabled, and a sign-in request is refused as `conflict`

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
- **THEN** its earlier session ends, and only the new one is valid
- **AND** the earlier one also ends at the provider, unless both belong to the provider's one session in that browser

#### Scenario: The new sign-in outlives the one it replaces
- **WHEN** an operator signs in again in the same browser and the provider answers from its session there, without its page
- **THEN** the new session's tokens can still be refreshed

### Requirement: Session stays fresh
The backend SHALL refresh each session's token at the operator client 60 seconds before it expires, while the session is within its limits, and SHALL keep the new access, refresh and ID tokens. A refusal by the provider SHALL end that session at once. A failure to reach the provider SHALL be retried every 12 seconds while the current access token is valid, and SHALL end the session when it expires. Other sessions SHALL NOT be affected.

#### Scenario: Beyond the token's life
- **WHEN** the operator stays signed in for longer than a token lasts
- **THEN** the token is replaced and the session stays valid

#### Scenario: The refresh token rotates
- **WHEN** a refresh answers with a new refresh token
- **THEN** the next refresh sends the new one, and the old one is never sent again

#### Scenario: A passing failure
- **WHEN** a refresh can't reach the provider, and a try 12 seconds later succeeds before the access token expires
- **THEN** the session stays valid, and requests meanwhile carry the access token that is still valid

#### Scenario: The provider's session ended
- **WHEN** the provider answers a refresh with `invalid_grant`, because its single sign-on session ended, the user was disabled or an administrator ended the session
- **THEN** that session ends at once, without another try, and its next request is refused with 401

#### Scenario: A refreshed token that fails its checks
- **WHEN** a refresh answers with a token whose signature or claims fail the checks of *Verified tokens*
- **THEN** that session ends at once, and the token is never used

#### Scenario: Repeated failures
- **WHEN** every refresh of one session fails to reach the provider until its access token expires
- **THEN** that session is no longer valid and no token of it is used, while the sessions of other operators stay valid

#### Scenario: A sign-out elsewhere
- **WHEN** an administrator ends the operator's session in the identity provider
- **THEN** XANA's session ends at the next refresh, at most one access-token lifetime later

### Requirement: Sign-out
An operator SHALL be able to sign out, which ends their own session at the backend and at the identity provider, and clears the session cookie. The answer SHALL give the provider's end-session address for the browser to go to, so that the provider's single sign-on session ends in the browser too, and SHALL NOT be stored by any cache. Other operators' sessions SHALL NOT be affected.

#### Scenario: Sign out
- **WHEN** the operator signs out
- **THEN** their session is no longer valid, the cookie is cleared, the provider has been told to end it, and the answer, marked `Cache-Control: no-store`, gives the end-session address with the session's ID token as `id_token_hint`, `post_logout_redirect_uri` `<PUBLIC_URL>/` and the operator client's ID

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
Passwords, tokens, authorization codes, the return's `state` and error description, PKCE verifiers, the operator client's secret and session identifiers SHALL NOT appear in logs, the access log included, or in API responses, other than in the cookies the backend sets and the session's ID token as `id_token_hint` in the end-session address of the sign-out's answer, which the browser hands to the provider.

#### Scenario: Full session
- **WHEN** an operator signs in, the token is refreshed and the operator signs out
- **THEN** no response body, redirect address, log line or access-log line contains a token, the code, the `state`, the verifier, the client's secret or the session identifier, except the ID token in the sign-out's end-session address

#### Scenario: The return in the access log
- **WHEN** the browser returns from the provider with `code`, `state`, `error` or `error_description`
- **THEN** the backend's access-log line for it holds the method, the path `/api/auth/callback` and the status, and no part of the query

### Requirement: Starting what depends on sign-in
The backend SHALL offer a way for other parts to start work after a sign-in, and a failure there SHALL NOT stop the sign-in.

#### Scenario: A dependent part fails
- **WHEN** a part started after sign-in fails
- **THEN** the sign-in still succeeds, and the failure is logged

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

### Requirement: Starting the sign-in
Starting the sign-in (`GET /api/auth/login`) SHALL redirect the browser to the identity provider's authorization endpoint with a fresh `state`, `nonce` and PKCE challenge, the redirect address `<PUBLIC_URL>/api/auth/callback` and the scope `openid` only, never `offline_access`.

#### Scenario: The redirect to the identity provider
- **WHEN** a browser starts the sign-in
- **THEN** it is redirected (302) to the provider's authorization endpoint of the configured realm with `response_type=code`, the operator client's ID, the redirect address `<PUBLIC_URL>/api/auth/callback`, `scope=openid`, a `state`, a `nonce`, a `code_challenge` and `code_challenge_method=S256`, and gets a short-lived sign-in cookie; the challenge is the base64url SHA-256 of a verifier that never leaves the backend

#### Scenario: No offline access
- **WHEN** a browser starts the sign-in
- **THEN** the requested scope is `openid` and nothing else, so the refresh token is bound to the provider's single sign-on session, and the provider's own idle and longest session times apply to it

### Requirement: The return from the identity provider
The backend SHALL accept a return (`GET /api/auth/callback`) only for a sign-in this browser started: its sign-in cookie SHALL decode, with the backend's key, to a pending sign-in at most 10 minutes old whose `state` equals the returned one, compared in constant time. A pending sign-in that completed SHALL NOT complete again. Otherwise no code SHALL be exchanged and no session SHALL start.

#### Scenario: State does not match
- **WHEN** the browser returns with a `state` other than the one of its pending sign-in
- **THEN** no code is exchanged, no session starts, and the browser is redirected to `/?signin_error=state`

#### Scenario: No pending sign-in
- **WHEN** a browser returns without the sign-in cookie, or with one that doesn't decode with the backend's key, such as one with a changed character or one made by someone else
- **THEN** no code is exchanged, and the browser is redirected to `/?signin_error=state`

#### Scenario: Expired
- **WHEN** the browser returns more than 10 minutes after starting the sign-in
- **THEN** no code is exchanged, and the browser is redirected to `/?signin_error=state`

#### Scenario: Started before a restart
- **WHEN** the backend restarted between the start of a sign-in and its return
- **THEN** no code is exchanged, and the browser is redirected to `/?signin_error=state`

#### Scenario: Used twice
- **WHEN** a return with the right `state` and sign-in cookie is replayed after the sign-in it completed
- **THEN** the replay is refused with `/?signin_error=state` without a call to the provider, and no second session starts

#### Scenario: Replayed after a failure
- **WHEN** a return whose exchange failed is replayed with the same cookie, `state` and code
- **THEN** the provider refuses the used code, the browser is redirected to `/?signin_error=failed`, and no session starts

### Requirement: The ID token's checks
Beyond *Verified tokens*, the ID token SHALL carry `typ` `ID` and the operator client in its audience and as `azp`, and, from the sign-in's exchange, the pending sign-in's `nonce`. An access token SHALL carry `typ` `Bearer` and, as `azp`, the client that obtained it. A token that doesn't SHALL NOT be used, and no session SHALL start from it.

#### Scenario: Nonce does not match
- **WHEN** the ID token from the exchange carries another `nonce`
- **THEN** no session starts, and the browser is redirected to `/?signin_error=failed`

#### Scenario: Another audience or party
- **WHEN** the ID token's audience lacks the operator client, or its `azp` is another client
- **THEN** no session starts, and the browser is redirected to `/?signin_error=failed`

#### Scenario: An ID token as access token
- **WHEN** the exchange answers, as access token, a token with `typ` `ID`
- **THEN** no session starts, and the browser is redirected to `/?signin_error=failed`

### Requirement: Verified tokens
Every token whose claims the backend reads (the operator's ID and access tokens, the service client's token) SHALL be verified first: signed with `RS256` by a key the identity provider publishes for the realm, chosen by `kid`; any other algorithm, `none` and `HS*` included, SHALL be refused. `exp`, `nbf` and `iat` SHALL hold with at most 30 seconds' leeway, and `iss` SHALL be `KEYCLOAK_URL` or `KEYCLOAK_PUBLIC_URL` followed by `/realms/<realm>`.

#### Scenario: Bad signature
- **WHEN** the exchange answers tokens whose signature doesn't match the published key their `kid` names
- **THEN** no session starts, and the browser is redirected to `/?signin_error=failed`

#### Scenario: No algorithm
- **WHEN** a token's header says `alg` `none`, and it has no signature
- **THEN** it is refused, and no session starts

#### Scenario: A symmetric algorithm
- **WHEN** a token says `alg` `HS256` and is signed with the published public key as the secret
- **THEN** it is refused before any key is used, and no session starts

#### Scenario: Another algorithm
- **WHEN** a token is validly signed by a published key with `PS256` or `RS512` instead of `RS256`
- **THEN** it is refused, and no session starts

#### Scenario: Unknown key
- **WHEN** a token names a `kid` the provider doesn't publish
- **THEN** the backend fetches the published keys once more, and refuses the token when the `kid` is still unknown

#### Scenario: Expired
- **WHEN** a token's `exp` is more than 30 seconds in the past
- **THEN** it is refused, and no session starts

#### Scenario: Issued in the future
- **WHEN** a token's `iat` or `nbf` is more than 30 seconds in the future
- **THEN** it is refused, and no session starts

#### Scenario: Another issuer
- **WHEN** a token's `iss` names another realm or another address than `KEYCLOAK_URL` and `KEYCLOAK_PUBLIC_URL`
- **THEN** it is refused, and no session starts; the log names the issuer it got

#### Scenario: The service client's token
- **WHEN** a token obtained for the service client fails these checks
- **THEN** it is not used, and the service identity counts as having no token

### Requirement: The provider's keys
The backend SHALL fetch the realm's published keys (`<KEYCLOAK_URL>/realms/<realm>/protocol/openid-connect/certs`) when it first needs them, again when a token names an unknown `kid` but at most once per 60 seconds, and when its keys are older than an hour. A failed fetch SHALL keep the keys already known. Without any key, the sign-in SHALL end on `unavailable`.

#### Scenario: Key rotation
- **WHEN** the provider starts signing with a new key, and a token with its `kid` arrives
- **THEN** the keys are fetched again, and the token is accepted

#### Scenario: Many unknown keys
- **WHEN** many tokens with unknown `kid`s arrive within 60 seconds
- **THEN** the keys are fetched at most once in those 60 seconds, and the tokens are refused

#### Scenario: A removed key
- **WHEN** the provider no longer publishes a key, and an hour has passed since the keys were fetched
- **THEN** a token signed with the removed key is refused

#### Scenario: Keys unreachable
- **WHEN** the keys can't be fetched and none are known, and a browser returns from the provider
- **THEN** no session starts, and the browser is redirected to `/?signin_error=unavailable`

#### Scenario: Keys unreachable later
- **WHEN** a fetch of the keys fails while keys are known
- **THEN** tokens signed with the known keys are still accepted

### Requirement: The callback's parameters
The return SHALL check the sign-in cookie and `state` first. An `error` parameter SHALL then end the sign-in without an exchange, also when a `code` came with it. A return without a `code` SHALL end the sign-in as `failed` without an exchange.

#### Scenario: Error and code together
- **WHEN** the browser returns with the right `state`, `error=access_denied` and a `code`
- **THEN** no code is exchanged, no session starts, and the browser is redirected to `/?signin_error=denied`

#### Scenario: No code
- **WHEN** the browser returns with the right `state` and neither `code` nor `error`
- **THEN** nothing is exchanged, no session starts, and the browser is redirected to `/?signin_error=failed`

#### Scenario: Error with another state
- **WHEN** the browser returns with `error=access_denied` and a `state` other than its pending sign-in's
- **THEN** the browser is redirected to `/?signin_error=state`

### Requirement: Sign-in errors
A failed sign-in SHALL redirect the browser to `/?signin_error=<kind>`: `denied` when the provider answered `access_denied`, `state` for a missing, unknown, expired, used or different pending sign-in, `unavailable` when the provider or its keys could not be reached or too many exchanges run at once, `busy` when the limit on sessions refused it, and `failed` otherwise. The provider's error description SHALL NOT be shown or passed on, and a session the browser held SHALL stay.

#### Scenario: Access denied
- **WHEN** the provider sends the browser back with `error=access_denied`
- **THEN** no session starts, and the browser is redirected to `/?signin_error=denied`, without the provider's description

#### Scenario: Another error
- **WHEN** the provider sends the browser back with `error=server_error` and an `error_description`
- **THEN** no session starts, and the browser is redirected to `/?signin_error=failed`, without the description

#### Scenario: The exchange is refused
- **WHEN** the provider refuses the exchange of the code, for example a code already used or a wrong client secret
- **THEN** no session starts, and the browser is redirected to `/?signin_error=failed`

#### Scenario: The earlier session stays on failure
- **WHEN** a browser that holds a session starts a sign-in that fails
- **THEN** its earlier session stays valid

### Requirement: Return to the requested screen
Starting the sign-in SHALL take an optional `return_to`, kept only in the pending sign-in and never sent to the provider. At the start, and again after the pending sign-in is decoded at the return, it SHALL be accepted only as a path of XANA's own origin: at most 1024 characters, starting with a single `/`, without a backslash, a control character, a scheme or a host, both as given and fully percent-decoded. Anything else SHALL end the sign-in on `/`.

#### Scenario: A screen of XANA
- **WHEN** the sign-in starts with `return_to=/explorer?type=Machine`
- **THEN** after the sign-in the browser is redirected to `/explorer?type=Machine`

#### Scenario: Another site
- **WHEN** the sign-in starts with `return_to` `https://evil.example/`, `//evil.example/` or `/\evil.example`
- **THEN** after the sign-in the browser is redirected to `/`

#### Scenario: Percent-encoded slashes and backslashes
- **WHEN** the sign-in starts with `return_to` `%2F%2Fevil.example`, `/%2F%2Fevil.example`, `/%252F%252Fevil.example` or `/%5Cevil.example`
- **THEN** after the sign-in the browser is redirected to `/`

#### Scenario: Tab and newline
- **WHEN** the sign-in starts with `return_to` `/%09/evil.example`, `/%0A/evil.example` or `/%0D/evil.example`, which a browser would read as `//evil.example`
- **THEN** after the sign-in the browser is redirected to `/`

#### Scenario: Not sent to the provider
- **WHEN** the sign-in starts with `return_to=/incidents`
- **THEN** the redirect to the provider holds neither `/incidents` nor anything derived from it, and the `state` is random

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
- **WHEN** `KEYCLOAK_ALLOW_HTTP` is `true`, `KEYCLOAK_URL` is `http://keycloak:8080`, an address only the backend reaches, and `KEYCLOAK_PUBLIC_URL` is `http://localhost:8081`
- **THEN** the browser is sent to `http://localhost:8081/realms/<realm>/protocol/openid-connect/auth`, and the backend exchanges the code at `http://keycloak:8080/realms/<realm>/protocol/openid-connect/token`

### Requirement: The sign-in cookie
The sign-in cookie SHALL hold the pending sign-in (`state`, `nonce`, PKCE verifier, `return_to`, the browser's session, the time), encrypted and authenticated with a key the backend makes at start and keeps only in memory. It SHALL be HttpOnly, SameSite=Lax, limited to the path `/api/auth` and valid for 10 minutes; when `PUBLIC_URL` is `https`, Secure and named `__Secure-xana_signin`, else `xana_signin`. The return SHALL clear it.

#### Scenario: Cookie attributes
- **WHEN** a browser starts the sign-in, with `PUBLIC_URL` an `https` address
- **THEN** the cookie is `__Secure-xana_signin`, HttpOnly, SameSite=Lax, Secure, with the path `/api/auth` and a lifetime of 10 minutes

#### Scenario: Plain HTTP locally
- **WHEN** a browser starts the sign-in, with `PUBLIC_URL` an `http` address and the request forwarded as `https`
- **THEN** the cookie is `xana_signin`, without Secure, as `PUBLIC_URL` decides and not the forwarded scheme

#### Scenario: Nothing readable
- **WHEN** the sign-in cookie's value is read
- **THEN** neither the `state`, the `nonce`, the verifier, the `return_to` nor a session identifier is in it in clear

#### Scenario: Cleared on the return
- **WHEN** the browser returns from the provider, successfully or not
- **THEN** the answer clears the sign-in cookie

### Requirement: Pending sign-ins
Starting a sign-in SHALL keep nothing in the backend's memory. At most 8 exchanges of a code SHALL run at once; a return beyond that SHALL end on `unavailable` without calling the provider.

#### Scenario: Many sign-ins started
- **WHEN** one client starts 100000 sign-ins, and an operator then signs in
- **THEN** the backend's memory doesn't grow with them, and the operator's sign-in completes

#### Scenario: Many returns with made-up codes
- **WHEN** a client sends many returns at once, each with a valid sign-in cookie and `state` and a made-up code
- **THEN** at most 8 exchanges reach the provider at a time, the others end on `/?signin_error=unavailable`, and existing sessions stay valid

### Requirement: Session cookie
The session cookie SHALL hold only an identifier of 256 bits from a cryptographically secure random source, and no token, name or role. It SHALL be HttpOnly, SameSite=Strict, for the path `/`; when `PUBLIC_URL` is `https`, Secure and named `__Host-xana_session`, without a Domain, else named `xana_session`. A forwarded scheme SHALL NOT change this, and a cookie under the other name SHALL NOT count as a session.

#### Scenario: Cookie attributes
- **WHEN** an operator signs in, with `PUBLIC_URL` an `https` address
- **THEN** the cookie is `__Host-xana_session`, HttpOnly, SameSite=Strict, Secure, with the path `/` and no Domain, and its value is not the token

#### Scenario: Plain HTTP
- **WHEN** an operator signs in, with `PUBLIC_URL` an `http` address, as in the local environment
- **THEN** the cookie is `xana_session`, HttpOnly and SameSite=Strict, without Secure, and sign-in works

#### Scenario: A forwarded scheme
- **WHEN** `PUBLIC_URL` is an `https` address, and the sign-in's return arrives with `X-Forwarded-Proto: http` or none
- **THEN** the cookie is still `__Host-xana_session` and Secure

#### Scenario: The other name
- **WHEN** `PUBLIC_URL` is an `https` address, and a request carries a valid session's identifier as `xana_session`
- **THEN** it is refused with 401, as without a session

#### Scenario: Unguessable
- **WHEN** many sessions are started
- **THEN** each identifier is 256 bits from the operating system's secure random source, and none repeats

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
With sign-in on, every request that is not GET, HEAD or OPTIONS, the sign-out included, SHALL carry the request header `X-XANA-Request: 1`; a request without it SHALL be refused as `forbidden` with 403 before it does anything. The sign-in's start and return are GET navigations without the header, protected by the `state` bound to the sign-in cookie instead.

#### Scenario: A form posted from another site
- **WHEN** a request that changes something arrives with a valid session cookie and without the header
- **THEN** it is refused with 403, and nothing changes

#### Scenario: The UI
- **WHEN** the UI changes something for a signed-in operator
- **THEN** the request carries the header and is accepted

#### Scenario: The sign-in needs no header
- **WHEN** a browser navigates to `/api/auth/login` and later returns to `/api/auth/callback`, without the header
- **THEN** neither is refused for the missing header

### Requirement: Role checks of the requesting operator
Every role check of a request - reading and changing the factory's data, KMS deploy and import, and the session status - SHALL use the roles in the token of the operator who made the request, never another operator's.

#### Scenario: A reader while an administrator is signed in
- **WHEN** an administrator is signed in in one browser, and a reader in another tries to change an attribute
- **THEN** the reader's change is refused as `unauthorized`, naming the write role, and nothing reaches the broker

#### Scenario: KMS deploy
- **WHEN** an operator with `kms-admin` and one without are signed in, and the one without starts a deploy
- **THEN** it is refused, and no Job is created

### Requirement: Limits on sessions
The backend SHALL hold at most 5 sessions per subject and 200 in all. A subject's sixth sign-in SHALL end that subject's least recently used session. A sign-in that would add a session while 200 exist SHALL be refused as `busy`, and no other subject's session SHALL end for it.

#### Scenario: The same person a sixth time
- **WHEN** an operator holds 5 sessions, and signs in from a sixth browser
- **THEN** the sign-in succeeds, that operator's least recently used session ends, and no other operator's session changes

#### Scenario: All sessions taken
- **WHEN** 200 sessions exist, and an operator without a session signs in
- **THEN** no session starts, the browser is redirected to `/?signin_error=busy`, the tokens are not kept, and all 200 sessions stay valid

#### Scenario: All taken, signing in again
- **WHEN** 200 sessions exist, and a browser that holds one of them signs in again
- **THEN** the sign-in succeeds, replacing that browser's earlier session

#### Scenario: Accounts without roles
- **WHEN** accounts without any role sign in until 200 sessions exist
- **THEN** each account holds at most 5 of them, and the sessions of operators signed in earlier stay valid

### Requirement: Ending a session at the provider
A session that ends otherwise than by a sign-out, by a limit, a replacement or an eviction, SHALL end at the provider too, unless another live session of the backend belongs to the same session of the provider (the same `sid`), as the sessions of one browser do. A sign-out SHALL always end the provider's session.

#### Scenario: Two tabs sign in at once
- **WHEN** two tabs of one browser complete a sign-in each, and the session left without a page reaches its idle limit
- **THEN** it ends at the backend only, and the session in use can still be refreshed

#### Scenario: The last one
- **WHEN** the last session that belongs to a session of the provider reaches a limit
- **THEN** it ends at the provider too

### Requirement: One user per session
The ID token and the access token of a sign-in, and every refreshed token of a session, SHALL name the same user (`sub`).

#### Scenario: A sign-in whose tokens name two users
- **WHEN** the provider's answer to a sign-in holds an ID token and an access token with different `sub`
- **THEN** no session starts, and the browser is sent back with `signin_error=failed`

#### Scenario: A refresh for another user
- **WHEN** a refresh answers a token whose `sub` isn't the session's
- **THEN** the session ends, and the token isn't used

### Requirement: The operator's own company
Within a request, the backend SHALL use the requesting operator's company or none, never another operator's.

#### Scenario: An operator without a company connects the dataspace
- **WHEN** operator A, who has a company, is signed in, and operator B, who has none, connects the dataspace
- **THEN** the connection uses the configured `GATEWAY_CLIENT_ID`, not A's company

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

### Requirement: The identity provider over HTTPS
`KEYCLOAK_URL` and `KEYCLOAK_PUBLIC_URL` SHALL be `https` addresses, or the backend SHALL NOT start, naming the setting, unless `KEYCLOAK_ALLOW_HTTP` is `true`, a flag meant only for local environments. The provider's certificate SHALL be verified on every call.

#### Scenario: Plain HTTP without the flag
- **WHEN** `KEYCLOAK_URL` is `http://keycloak:8080`, and `KEYCLOAK_ALLOW_HTTP` is not set
- **THEN** the backend does not start, saying that `KEYCLOAK_URL` must be an `https` address unless `KEYCLOAK_ALLOW_HTTP` is `true`

#### Scenario: The browser's address over plain HTTP
- **WHEN** `KEYCLOAK_URL` is an `https` address, `KEYCLOAK_PUBLIC_URL` an `http` one, and `KEYCLOAK_ALLOW_HTTP` is not set
- **THEN** the backend does not start, naming `KEYCLOAK_PUBLIC_URL`

#### Scenario: Plain HTTP with the flag
- **WHEN** `KEYCLOAK_URL` is `http://keycloak:8080`, and `KEYCLOAK_ALLOW_HTTP` is `true`
- **THEN** the backend starts, and warns that the client secret and tokens cross the network unencrypted

#### Scenario: A certificate that doesn't verify
- **WHEN** the provider at an `https` `KEYCLOAK_URL` presents a certificate that doesn't verify, and a browser returns from the sign-in
- **THEN** nothing is sent to it, no session starts, and the browser is redirected to `/?signin_error=unavailable`

### Requirement: XANA's address over plain HTTP
The backend SHALL warn at every start when sign-in is on and `PUBLIC_URL` is an `http` address, saying that the session cookie and the sign-in code cross the network unencrypted.

#### Scenario: Plain HTTP
- **WHEN** the backend starts with sign-in on and `PUBLIC_URL` `http://localhost:5173`
- **THEN** it starts, and its log warns that the session cookie and the sign-in code are not encrypted on their way

#### Scenario: HTTPS
- **WHEN** the backend starts with sign-in on and `PUBLIC_URL` `https://xana.example.org`
- **THEN** it gives no such warning

### Requirement: Each route's role
With sign-in on, every route under `/api` and every WebSocket SHALL have one declared class: open, session, read (Factory-Admin or Factory-Reader), write (Factory-Admin), admin (Factory-Admin on the platform's client), the KMS area's roles or superuser (the realm role of `TENANT_ADMIN_ROLE`). A signed-in operator without the class's role SHALL be refused as `unauthorized` with 403, naming the roles that may, before the route does anything.

#### Scenario: A route without a class
- **WHEN** a route under `/api` or `/ws` is added without a class
- **THEN** the route-table test fails

#### Scenario: Missing role
- **WHEN** a signed-in operator without the role of a route's class calls it
- **THEN** it is answered 403 `unauthorized`, naming the roles that may, nothing is read or changed, and the operator stays signed in

#### Scenario: Sign-in off
- **WHEN** sign-in is off
- **THEN** no route checks a role, as before

### Requirement: Reads need a read role
With sign-in on, reading the factory's data, runs and their stream, incidents, alerts, the dataspace connection, the registry, stream processing, the service settings and the health report SHALL need Factory-Admin or Factory-Reader, also where XANA reads with its own credentials or the service identity's.

#### Scenario: A run started by a machine event
- **WHEN** an operator without a Factory role asks for a run that a machine event started with the service identity
- **THEN** it is refused with 403, and nothing of the run is answered

#### Scenario: The run stream
- **WHEN** an operator without a Factory role opens `/ws/run/{id}`
- **THEN** it is refused, naming the roles, and no event of the run is sent

#### Scenario: Alerts
- **WHEN** an operator without a Factory role asks for the alerts
- **THEN** it is refused with 403, and the alert manager is not called

#### Scenario: A reader
- **WHEN** an operator with Factory-Reader asks for runs, incidents, alerts or the health report
- **THEN** they are answered

### Requirement: Changes need the write role
With sign-in on, confirming a resolution, stopping, archiving, reopening or escalating a run, sending to a machine builder, approving a data request, answering a recommendation, recording a close, acting on an alert, connecting or disconnecting the dataspace, and requesting, deciding or setting a capability or its policy SHALL need Factory-Admin.

#### Scenario: A reader confirms a resolution
- **WHEN** an operator with Factory-Reader only confirms the resolution of a run
- **THEN** it is refused with 403, naming Factory-Admin, and the run and the incident records are unchanged

#### Scenario: A reader closes an alert
- **WHEN** an operator with Factory-Reader only closes an alert
- **THEN** it is refused with 403, and the alert manager is not called

#### Scenario: A reader disconnects the dataspace
- **WHEN** an operator with Factory-Reader only disconnects the dataspace connection
- **THEN** it is refused with 403, and the connection stays

#### Scenario: An administrator
- **WHEN** an operator with Factory-Admin confirms a resolution or closes an alert
- **THEN** it is accepted as before

### Requirement: A reader diagnoses
With sign-in on, an operator with Factory-Reader SHALL be able to start a run, answer its clarification, ask the incident agent, fetch new messages of its conversation, and start a run from an incident.

#### Scenario: A reader starts a run
- **WHEN** an operator with Factory-Reader only starts a run and answers its clarification
- **THEN** both are accepted, and the rounds carry that operator's token

### Requirement: Reads change nothing
A GET or HEAD request SHALL NOT change the platform, a third party or XANA's own records, except that reading the KMS area records the outcome of a deployer Job that has already ended. Every GET and HEAD route SHALL be of the class open, session or read, those of the Users area of the class superuser.

#### Scenario: A GET declared as a change
- **WHEN** a GET or HEAD route is declared with the class write, admin or KMS, or outside the Users area with superuser
- **THEN** the route-table test fails

#### Scenario: The ended Job
- **WHEN** the KMS area is read twice after a deployer Job ended
- **THEN** the Job's outcome is recorded once, the same whoever reads, and nothing reaches the platform

### Requirement: No cross-origin access
The backend SHALL answer no request, a CORS preflight included, with a header that allows another origin or credentials (`Access-Control-Allow-Origin`, `Access-Control-Allow-Credentials`, `Access-Control-Allow-Headers`), whatever the request's `Origin`.

#### Scenario: A preflight from another origin
- **WHEN** a page of another origin sends a preflight for a POST with the header `X-XANA-Request`
- **THEN** the answer holds no `Access-Control-Allow-*` header, so the browser never sends the request

#### Scenario: A credentialed request from another origin
- **WHEN** a request with `Origin: https://evil.example` and a session cookie reaches a read route
- **THEN** the answer holds neither `Access-Control-Allow-Origin` nor `Access-Control-Allow-Credentials`

### Requirement: Origin of the streams
With sign-in on, a WebSocket handshake to `/api/ngsi/ws` or `/ws/run/{id}` SHALL be accepted only when its `Origin` is exactly `PUBLIC_URL`'s origin or one listed in `WS_ALLOWED_ORIGINS`. A handshake without `Origin`, or from another origin, SHALL be refused before it is accepted, also with a valid session cookie; the `Host` header SHALL NOT decide.

#### Scenario: The UI's page
- **WHEN** the UI, served at `PUBLIC_URL`, opens either stream for a signed-in operator with a read role
- **THEN** it is accepted

#### Scenario: A sibling site
- **WHEN** a page of `https://other.example.org` opens `/ws/run/{id}` on `https://xana.example.org`, and the browser sends the session cookie
- **THEN** the handshake is refused, and no event is sent

#### Scenario: No origin
- **WHEN** a client opens either stream with a valid session cookie and without `Origin`
- **THEN** the handshake is refused

#### Scenario: A forged host
- **WHEN** a handshake's `Origin` is `https://evil.example` and its `Host` header is `evil.example`
- **THEN** it is refused

#### Scenario: A listed origin
- **WHEN** `WS_ALLOWED_ORIGINS` lists `https://screen.example.org`, and a page there opens the live stream for a signed-in reader
- **THEN** it is accepted

### Requirement: Audit record
Each request under `/api` with a method other than GET, HEAD or OPTIONS, each sign-in, sign-out and session end, and each start and end of a run round SHALL write one audit line: time, event, `sub` and username, method and route template, the run ID when there is one, and the status or outcome. It SHALL hold no token, code, cookie, session identifier, query or body, and SHALL be written whatever the log level.

#### Scenario: A refused change
- **WHEN** a reader's request to confirm the resolution of run R is refused
- **THEN** one audit line names the reader's `sub` and username, `POST`, `/api/agent/confirm-resolution/{run_id}`, R and 403

#### Scenario: A round
- **WHEN** operator A answers the clarification of run R, and the round ends
- **THEN** audit lines record the round's start and end with A's `sub` and username, R and the round's outcome

#### Scenario: A triggered round
- **WHEN** a machine event starts a run
- **THEN** its round's audit lines name the service identity as `service`, and no operator

#### Scenario: Sign-in and sign-out
- **WHEN** an operator signs in, a sign-in fails as `state`, and the operator signs out
- **THEN** audit lines record each, with the failure's kind, and none holds a code, `state` value or cookie

#### Scenario: Quiet logs
- **WHEN** `LOG_LEVEL` is `WARNING`, and an operator changes an attribute
- **THEN** the audit line is still written

#### Scenario: Nothing secret
- **WHEN** an operator signs in, changes data, runs a diagnosis and signs out
- **THEN** no audit line holds a token, code, cookie, session identifier, query string, request body, or a path parameter's value other than the run ID

### Requirement: Right to manage users
The session status SHALL say whether the signed-in operator may manage users, which needs the realm role named by `TENANT_ADMIN_ROLE` (default `Tenant-Admin`), and SHALL name that role. The role SHALL give no right on the factory's data by itself. Without a signed-in operator it SHALL say no.

#### Scenario: Tenant superuser
- **WHEN** the operator holds the realm role `Tenant-Admin`
- **THEN** the status says they may manage users, and names the realm role `Tenant-Admin`

#### Scenario: The role on a client
- **WHEN** the operator holds a client role named `Tenant-Admin` but not the realm role
- **THEN** the status says they may not manage users

#### Scenario: No data rights from it
- **WHEN** the operator holds only `Tenant-Admin`
- **THEN** the status says they may manage users, and may neither read nor change the factory's data
