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
- **WHEN** the chart is applied with `keycloakUrl` set, `allowHttp` `true`, `ingressHost` `xana.local` without a TLS Secret, and `keycloak-client-secret-xana-operator` in the platform namespace
- **THEN** the backend's Secret holds `KEYCLOAK_OPERATOR_CLIENT_SECRET`, its ConfigMap sets `KEYCLOAK_OPERATOR_CLIENT_ID=xana-operator` and `PUBLIC_URL=http://xana.local`, and the secret is in no ConfigMap

#### Scenario: Platform without the client
- **WHEN** the chart is applied with `keycloakUrl` set, and neither `keycloakOperatorClientSecret` is given nor the Secret found
- **THEN** the render stops with "KEYCLOAK_OPERATOR_CLIENT_SECRET is required when KEYCLOAK_URL is set"

#### Scenario: Sign-in off
- **WHEN** the chart is applied with `keycloakUrl` empty, on a platform with `keycloak-client-secret-xana-operator`
- **THEN** the apply succeeds, and neither the client's ID, its secret nor `PUBLIC_URL` is set

#### Scenario: Without a cluster
- **WHEN** `helmfile -e default template` runs with `KUBECONFIG=/dev/null`, sign-in on, and an `https` `keycloakUrl` and `publicUrl`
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

### Requirement: Plain HTTP only when allowed
With sign-in on, the render SHALL stop when `PUBLIC_URL` (given, or derived without a TLS Secret), `keycloakUrl` or `keycloakPublicUrl` is an `http` address, naming it and `allowHttp`, unless `allowHttp` is `true`. With `allowHttp`, the backend SHALL receive `KEYCLOAK_ALLOW_HTTP=true` when `keycloakUrl` or `keycloakPublicUrl` is `http`. `allowHttp` SHALL default to `false`.

#### Scenario: No TLS Secret
- **WHEN** the chart is applied with `keycloakUrl` `https://keycloak.example.org/auth`, `ingressHost` `xana.example.org`, no TLS Secret, no `publicUrl`, and `allowHttp` not set
- **THEN** the render stops, saying that `PUBLIC_URL` would be `http://xana.example.org` and naming `ingressTlsSecret`, `publicUrl` and `allowHttp`

#### Scenario: Keycloak over plain HTTP
- **WHEN** the chart is applied with `keycloakUrl` `http://keycloak-service.iff.svc.cluster.local:8080/auth`, an `https` `publicUrl`, and `allowHttp` not set
- **THEN** the render stops, naming `keycloakUrl` and `allowHttp`

#### Scenario: A local cluster
- **WHEN** the chart is applied with `allowHttp` `true`, `keycloakUrl` `http://keycloak.local/auth` and `ingressHost` `xana.local` without a TLS Secret
- **THEN** it renders, with `PUBLIC_URL=http://xana.local` and `KEYCLOAK_ALLOW_HTTP=true` in the backend's ConfigMap

#### Scenario: HTTPS everywhere
- **WHEN** the chart is applied with an `https` `keycloakUrl` and a TLS Secret for the Ingress
- **THEN** it renders without `KEYCLOAK_ALLOW_HTTP`, whatever `allowHttp` says

#### Scenario: Sign-in off
- **WHEN** the chart is applied with `keycloakUrl` empty and no TLS Secret
- **THEN** it renders, as before

### Requirement: The UI's proxy keeps sign-in codes out of its log
The UI's proxy SHALL log requests under `/api/auth/` with their path and without their query.

#### Scenario: The return from the identity provider
- **WHEN** a browser returns to `/api/auth/callback?code=…&state=…` through the UI's proxy
- **THEN** the proxy's access-log line names `/api/auth/callback` and the status, and holds neither the code nor the `state`
