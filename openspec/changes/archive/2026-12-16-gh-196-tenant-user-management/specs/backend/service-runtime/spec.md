## ADDED Requirements

### Requirement: User management settings
The backend SHALL read `KEYCLOAK_USER_ADMIN_CLIENT_ID` and `KEYCLOAK_USER_ADMIN_CLIENT_SECRET`, set together and only with `KEYCLOAK_URL`, `TENANT_ADMIN_ROLE` (default `Tenant-Admin`) and `KEYCLOAK_FUSEKI_CLIENT_ID` (default `fuseki`), and SHALL refuse to start when the pair is incomplete. The secret and the admin client's token SHALL be in no response, log line or error message.

#### Scenario: Only the ID
- **WHEN** `KEYCLOAK_USER_ADMIN_CLIENT_ID` is set without its secret
- **THEN** the backend refuses to start with "KEYCLOAK_USER_ADMIN_CLIENT_ID and KEYCLOAK_USER_ADMIN_CLIENT_SECRET must be set together"

#### Scenario: Without an identity provider
- **WHEN** both are set and `KEYCLOAK_URL` is not
- **THEN** the backend refuses to start with "KEYCLOAK_URL is required when KEYCLOAK_USER_ADMIN_CLIENT_ID is set"

#### Scenario: Never shown
- **WHEN** users are listed, created and refused, and the backend logs at debug level
- **THEN** no response, log line or record contains the client's secret or a token of the admin client
