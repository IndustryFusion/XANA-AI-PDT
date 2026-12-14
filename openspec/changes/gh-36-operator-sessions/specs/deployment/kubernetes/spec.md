# Spec Delta

## ADDED Requirements

### Requirement: The platform's service client by default
The default environment SHALL read `KEYCLOAK_SERVICE_CLIENT_SECRET` from the Secret `keycloak-client-secret-xana` (key `CLIENT_SECRET`) in the platform namespace. With sign-in on (`keycloakUrl` set), when `keycloakServiceClientId` is empty and that Secret is found, the backend SHALL receive `KEYCLOAK_SERVICE_CLIENT_ID=xana`. Without it and without an ID, the backend SHALL receive neither, and deploying SHALL NOT stop. With sign-in off, a found Secret SHALL be left out.

#### Scenario: Platform with the client
- **WHEN** the chart is applied with `keycloakUrl` set, `keycloakServiceClientId` empty, and `keycloak-client-secret-xana` in the platform namespace
- **THEN** the backend's Secret holds `KEYCLOAK_SERVICE_CLIENT_SECRET`, its ConfigMap sets `KEYCLOAK_SERVICE_CLIENT_ID=xana`, and the secret is in no ConfigMap

#### Scenario: Platform without the client
- **WHEN** the chart is applied, `keycloakServiceClientId` is empty, and the Secret doesn't exist
- **THEN** the apply succeeds, neither variable is set, and `NOTES` says that machine events and live updates are off until the platform has the client

#### Scenario: Sign-in off on a platform with the client
- **WHEN** the chart is applied with `keycloakUrl` empty and `keycloak-client-secret-xana` in the platform namespace
- **THEN** the apply succeeds and neither variable is set

#### Scenario: Another client
- **WHEN** `keycloakServiceClientId` and its secret are given in the shell or the environment file
- **THEN** they win over the default and the lookup

#### Scenario: Without a cluster
- **WHEN** `helmfile -e default template` runs with `KUBECONFIG=/dev/null`
- **THEN** it renders, with no service client set

### Requirement: Session limits in the chart
The default environment SHALL set `SESSION_IDLE_TIMEOUT_S` (`sessionIdleTimeoutS`, 28800) and `SESSION_MAX_LIFESPAN_S` (`sessionMaxLifespanS`, 86400) for the backend, matching the platform realm's session limits, and an environment file SHALL be able to change them.

#### Scenario: Defaults
- **WHEN** `helmfile -e default template` runs without either key changed
- **THEN** the backend's ConfigMap sets `SESSION_IDLE_TIMEOUT_S=28800` and `SESSION_MAX_LIFESPAN_S=86400`

#### Scenario: Changed
- **WHEN** an environment file sets `sessionIdleTimeoutS: 3600`
- **THEN** the backend's ConfigMap sets `SESSION_IDLE_TIMEOUT_S=3600`

### Requirement: The operator client in the chart
The chart SHALL pass `KEYCLOAK_OPERATOR_CLIENT_ID` (`keycloakOperatorClientId`, default `xana-operator`) and `KEYCLOAK_OPERATOR_CLIENT_SECRET`, read when not given from the Secret `keycloak-client-secret-xana-operator` (key `CLIENT_SECRET`) in the platform namespace. With sign-in on, a render without the secret SHALL stop with the backend's message; with sign-in off, neither SHALL be passed.

#### Scenario: Platform with the client
- **WHEN** the chart is applied with `keycloakUrl` set, `ingressHost` `xana.local` without a TLS Secret, and `keycloak-client-secret-xana-operator` in the platform namespace
- **THEN** the backend's Secret holds `KEYCLOAK_OPERATOR_CLIENT_SECRET`, its ConfigMap sets `KEYCLOAK_OPERATOR_CLIENT_ID=xana-operator` and `PUBLIC_URL=http://xana.local`, and the secret is in no ConfigMap

#### Scenario: Platform without the client
- **WHEN** the chart is applied with `keycloakUrl` set, and neither `keycloakOperatorClientSecret` is given nor the Secret found
- **THEN** the render stops with "KEYCLOAK_OPERATOR_CLIENT_SECRET is required when KEYCLOAK_URL is set"

#### Scenario: Sign-in off
- **WHEN** the chart is applied with `keycloakUrl` empty, on a platform with `keycloak-client-secret-xana-operator`
- **THEN** the apply succeeds, and neither the client's ID, its secret nor `PUBLIC_URL` is set

#### Scenario: Without a cluster
- **WHEN** `helmfile -e default template` runs with `KUBECONFIG=/dev/null` and sign-in on
- **THEN** it renders, noting that the client's secret is read when deploying

### Requirement: XANA's address in the chart
`PUBLIC_URL` SHALL be `publicUrl` when it is set, and otherwise `https://<ingressHost>` with a TLS Secret and `http://<ingressHost>` without. `KEYCLOAK_PUBLIC_URL` SHALL be passed from `keycloakPublicUrl` when it is set. With sign-in on, a render without `PUBLIC_URL` SHALL stop with the backend's message; with sign-in off, `PUBLIC_URL` SHALL NOT be passed.

#### Scenario: With TLS
- **WHEN** the Ingress has a host `xana.example.org` and a TLS Secret
- **THEN** the ConfigMap sets `PUBLIC_URL=https://xana.example.org`

#### Scenario: Given
- **WHEN** `publicUrl` is `https://xana.example.org/`
- **THEN** the ConfigMap sets `PUBLIC_URL` to it, whatever the Ingress

#### Scenario: No address for XANA
- **WHEN** the chart is applied with `keycloakUrl` set, no `publicUrl` and no `ingressHost`
- **THEN** the render stops with "PUBLIC_URL is required when KEYCLOAK_URL is set"
