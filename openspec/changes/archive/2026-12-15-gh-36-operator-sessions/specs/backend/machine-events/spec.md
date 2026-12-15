# Spec Delta

## MODIFIED Requirements

### Requirement: The subscription
The backend SHALL keep one subscription with the ID `urn:ngsi-ld:Subscription:XanaPDT:MachineWatch`, by default on type `Machine`, watching `status`, `errorCode`, `alarmLevel` and `faultCode`, delivered to `{CALLBACK_BASE_URL}/events/ngsi` with the secret, under `NGSI_CONTEXT_URL` or else the core context.

#### Scenario: Data with full IRIs
- **WHEN** `MACHINE_WATCH_TYPE` and `MACHINE_WATCH_ATTRIBUTES` name the platform's type and attributes, in short names or full IRIs
- **THEN** a change of a watched attribute on such data notifies, and is read by the last part of its name

#### Scenario: No identity yet
- **WHEN** sign-in is on, the service client is configured, and its token can't be had yet
- **THEN** no subscription is created, the state says so, and it is tried again

#### Scenario: No service client
- **WHEN** sign-in is on, and no service client is configured
- **THEN** no subscription is made, whoever signs in, and the state is `not_configured`, saying that machine events need the service client

#### Scenario: Operators sign in and out
- **WHEN** the subscription is active with the service identity, and operators sign in and out
- **THEN** the subscription and its identity are unchanged

#### Scenario: Identity becomes available
- **WHEN** the service identity's token becomes available
- **THEN** the subscription is created at the next try, and the state is `active`

#### Scenario: Sign-in off
- **WHEN** sign-in is off
- **THEN** the subscription is created without a token

#### Scenario: A restart
- **WHEN** the backend starts and the subscription exists
- **THEN** it is updated, not created again, so one exists, with the current address and secret

#### Scenario: Removed
- **WHEN** the subscription disappears from the broker
- **THEN** it is created again

#### Scenario: Refused
- **WHEN** the broker refuses, including with 401 or 403, reading the subscription by ID, listing subscriptions and updating it, or refuses creating it
- **THEN** the state is `failed`, says why without a secret, and it is tried again

#### Scenario: Refused for lack of a role
- **WHEN** the broker refuses the subscription with 401 or 403, as it refuses creating one to a service client with `Factory-Reader` only
- **THEN** the state is `failed`, and says that the service client needs `Factory-Reader` and `Subscriber`, or `Factory-Admin`, on the platform's client

#### Scenario: Not delivered
- **WHEN** the broker reports `notification.status` as `failed`
- **THEN** the state is `delivery_failing`

#### Scenario: Not configured
- **WHEN** `CALLBACK_BASE_URL` isn't set
- **THEN** no subscription is made, the state is `not_configured`, and the check says that one made earlier goes on delivering until deleted

#### Scenario: In a tenant
- **WHEN** `NGSI_TENANT` is set
- **THEN** the subscription is made, the backend starts, and the state says that the broker delivers nothing there unless the same context is subscribed in its default tenant

### Requirement: Service identity
With `KEYCLOAK_SERVICE_CLIENT_ID` and `KEYCLOAK_SERVICE_CLIENT_SECRET`, the backend SHALL hold a token of its own, and use it only for the subscriptions it keeps for itself and for triggered runs. With sign-in on, triggered runs SHALL never use an operator's token. The service client needs `Factory-Reader` and `Subscriber` on the platform's client (on the platform, the client `xana` holds both), or `Factory-Admin`: `Factory-Reader` to read, `Subscriber` to keep the subscriptions.

#### Scenario: Renewed
- **WHEN** the token is about to end, or a renewal failed
- **THEN** a new one is requested, for as long as it takes

#### Scenario: A triggered run with nobody signed in
- **WHEN** a triggered run reads the platform, and nobody is signed in
- **THEN** its calls carry the service identity's token

#### Scenario: A triggered run while an operator is signed in
- **WHEN** a triggered run reads the platform, and operators are signed in
- **THEN** its calls carry the service identity's token, never an operator's

#### Scenario: After a restart
- **WHEN** a triggered run's round runs again after a restart
- **THEN** its calls carry the same identity

#### Scenario: A run an operator started
- **WHEN** a run started through `POST /api/agent/run` reads the platform
- **THEN** its calls carry the token of the operator who started it, and never the service identity's

#### Scenario: Other routes
- **WHEN** a route under `/api` calls the platform
- **THEN** it carries the requesting operator's token, and never the service identity's

#### Scenario: Not configured
- **WHEN** sign-in is on, and the service client isn't configured
- **THEN** events are still accepted and start runs, whose platform calls carry no token, so a broker that requires one shows the source as unavailable in the run
