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
