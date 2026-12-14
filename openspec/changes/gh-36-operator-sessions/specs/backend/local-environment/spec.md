# Spec Delta

## ADDED Requirements

### Requirement: The operator client locally
The local identity provider's realm SHALL hold a confidential development client `xana-operator` with the standard flow only, PKCE `S256` required, no direct access grants, no `offline_access`, the platform client's claim mappers, and redirect addresses for the local UI (`http://localhost:5173`), the backend end-to-end tests (`http://127.0.0.1:5175`) and the backend (`http://localhost:8000`).

#### Scenario: Signing in locally
- **WHEN** a contributor starts the local environment with the authentication profile and the documented settings, opens the UI and chooses *Sign in*
- **THEN** the local identity provider's sign-in page opens, and after signing in as a test user the UI opens signed in

#### Scenario: No password grant
- **WHEN** a client asks the local identity provider for a token of `xana-operator` with the password grant
- **THEN** it is refused

### Requirement: Plain HTTP to the local identity provider
The local environment's authentication profile SHALL set `KEYCLOAK_ALLOW_HTTP=true` for the backend, as its identity provider serves plain HTTP only; nothing else in the environment SHALL set it by default.

#### Scenario: The authentication profile
- **WHEN** a contributor starts the local environment with the authentication profile and the documented settings
- **THEN** the backend starts with the local identity provider's `http` address, and warns that this is for local use only

#### Scenario: Without the flag
- **WHEN** the backend is started against the local identity provider with `KEYCLOAK_ALLOW_HTTP` removed
- **THEN** it does not start, naming `KEYCLOAK_URL` and `KEYCLOAK_ALLOW_HTTP`

