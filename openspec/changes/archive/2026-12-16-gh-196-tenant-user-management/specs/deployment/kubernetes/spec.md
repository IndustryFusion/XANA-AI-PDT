## ADDED Requirements

### Requirement: User management in the chart
The chart SHALL pass `keycloakUserAdminClientId`, `tenantAdminRole` and `keycloakFusekiClientId` as configuration, and `KEYCLOAK_USER_ADMIN_CLIENT_SECRET` as a secret, read when not given from the platform's Secret `keycloak-client-secret-xana-user-admin` (key `CLIENT_SECRET`) in `platformNamespace`, and SHALL stop the render when only one of the client's ID and secret is there.

#### Scenario: On a platform with the client
- **WHEN** `keycloakUserAdminClientId` is `xana-user-admin` and the platform has the Secret `keycloak-client-secret-xana-user-admin`
- **THEN** the backend's Secret holds `KEYCLOAK_USER_ADMIN_CLIENT_SECRET` from it, and its ConfigMap holds the ID, `TENANT_ADMIN_ROLE` and `KEYCLOAK_FUSEKI_CLIENT_ID`

#### Scenario: Only the ID
- **WHEN** the ID is set and no secret is given or found
- **THEN** the render stops with the backend's message "KEYCLOAK_USER_ADMIN_CLIENT_ID and KEYCLOAK_USER_ADMIN_CLIENT_SECRET must be set together"

#### Scenario: Off by default
- **WHEN** `keycloakUserAdminClientId` is empty
- **THEN** no user management client setting is passed, and nothing is looked up for it

#### Scenario: The cluster secrets helper
- **WHEN** `helm/envs/iff-cluster.sh` is sourced on a platform with that Secret
- **THEN** it exports `KEYCLOAK_USER_ADMIN_CLIENT_SECRET` from it
