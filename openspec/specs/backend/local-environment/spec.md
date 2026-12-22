# backend/local-environment Specification

## Purpose
Lets a developer start the backend with its broker, databases, language model and sample machine data with one command, and connect the operator UI to it during development.

## Requirements

### Requirement: One-command local environment
A contributor SHALL be able to start the backend and all of its dependencies on a developer machine with one documented command, without access to a factory installation or a cloud service.

#### Scenario: First start
- **WHEN** a contributor runs the documented command on a machine with only a container runtime installed
- **THEN** the backend, the memory and time-series database, the context broker and the local language model server start. Once the language model has been downloaded, the health report shows every dependency as `ok`.

#### Scenario: Without a local model
- **WHEN** a contributor starts the local environment with the scripted language model provider
- **THEN** no language model is downloaded, every dependency is reported as `ok`, and the language model check says that its answers are scripted

#### Scenario: Stop and start again
- **WHEN** the contributor stops the environment and starts it again
- **THEN** the memory data, the sample data and the downloaded model are kept

### Requirement: Sample machine data
The local environment SHALL load sample machine data into the context broker and the time-series store. The data includes machines with related components and at least 24 hours of signal history per machine. The machine identifiers are the ones the UI's mock data uses.

#### Scenario: Data present after start
- **WHEN** the local environment has started
- **THEN** the context broker returns the sample machines with their related components, and the time-series store holds their signal history

#### Scenario: Loaded once
- **WHEN** the local environment starts again
- **THEN** the sample data is not duplicated, and changes made to it in the meantime are kept

#### Scenario: Recent history
- **WHEN** the sample data is loaded
- **THEN** the signal history ends at the time of loading, so "recent" queries return data

### Requirement: Frontend connects in development
The frontend development server SHALL forward API and run stream requests to the local backend, so the UI and the backend work together from one address.

#### Scenario: Forwarded requests
- **WHEN** the frontend development server and the local backend are running and the browser requests the backend's health report through the frontend's address
- **THEN** the request is answered by the backend

#### Scenario: Backend address configurable
- **WHEN** the backend runs at a different address and the documented setting names that address
- **THEN** the development server forwards to it

### Requirement: Optional identity provider
The local environment SHALL offer an identity provider on request, with a realm holding the platform's client, claim mappers and a test user. Without the request, it SHALL start without one.

#### Scenario: With the identity provider
- **WHEN** a contributor starts the local environment with its documented authentication profile and address
- **THEN** the UI asks for sign-in, and the test user can sign in

#### Scenario: Without it
- **WHEN** a contributor starts the local environment as usual
- **THEN** no identity provider starts, and the UI opens without sign-in

### Requirement: Optional history service
The local environment SHALL offer PostgREST on request, on the sample history, in the platform's table layout. Without the request, it SHALL start without one, and everything except the explorer's history and time-shift SHALL work.

#### Scenario: With the service
- **WHEN** a contributor starts the local environment with its documented history profile
- **THEN** history and time-shift work in the explorer

#### Scenario: Without it
- **WHEN** a contributor starts the local environment as usual
- **THEN** no PostgREST starts, and history and time-shift say the service is unavailable

#### Scenario: Existing data
- **WHEN** the environment starts with a database from before this change
- **THEN** the tables gain the missing columns, and the sample data stays

#### Scenario: Token accepted
- **WHEN** the history profile runs with the authentication profile
- **THEN** a signed-in operator's token is accepted, with no anonymous access needed

### Requirement: Optional MQTT broker
The local environment SHALL offer an MQTT broker on request, so that changes reach the explorer live. Without the request, it SHALL start without one.

#### Scenario: With the broker
- **WHEN** a contributor starts the local environment with its documented live updates profile, and changes an entity
- **THEN** the change reaches an open explorer

#### Scenario: Without it
- **WHEN** a contributor starts the local environment as usual
- **THEN** no MQTT broker starts, and the explorer says live updates are unavailable

### Requirement: Optional ontology service
The local environment SHALL offer Fuseki on request, loaded with sample shapes and knowledge for the sample machines. Without the request, it SHALL start without one.

#### Scenario: With the service
- **WHEN** a contributor starts the local environment with its documented ontology profile
- **THEN** the value editor shows hints for the sample machines

#### Scenario: Without it
- **WHEN** a contributor starts the local environment as usual
- **THEN** no Fuseki starts, and the value editor works without hints

### Requirement: Optional alert manager
The local environment SHALL offer Alerta on request, with the platform's severities and sample alerts on the sample machines in the form the platform's rules produce. Without the request, it SHALL start without one.

#### Scenario: With the service
- **WHEN** a contributor starts the local environment with its documented alerts profile
- **THEN** the Alerts screen lists the sample alerts, and a run on such a machine shows its alert

#### Scenario: Without it
- **WHEN** a contributor starts the local environment as usual
- **THEN** no Alerta starts, the Alerts screen says it is unavailable, and runs still work

### Requirement: Optional registry stub
The local environment SHALL offer a stub of the registry's routes under a profile.

#### Scenario: Started with the profile
- **WHEN** the environment is started with the profile `ifric`
- **THEN** the routes the backend uses answer as the registry does, for the sample machines

#### Scenario: Without the profile
- **WHEN** the environment is started without it
- **THEN** no stub runs, and the backend reports the registry as not configured

### Requirement: Machine events locally
The local environment SHALL be able to run machine events with real services, and SHALL leave them off unless asked.

#### Scenario: On request
- **WHEN** `EVENT_WEBHOOK_SECRET` and `CALLBACK_BASE_URL` are set
- **THEN** a change on a sample machine starts a run

#### Scenario: Alerts
- **WHEN** the `alerts` profile runs with `XANA_EVENTS_URL` and the secret set
- **THEN** a new alert in Alerta reaches the backend

#### Scenario: A service client
- **WHEN** the `auth` profile runs
- **THEN** the realm has a client with a service account, for development only

#### Scenario: Off by default
- **WHEN** nothing is set
- **THEN** no subscription is made, and Alerta sends nothing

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

### Requirement: Local realm for user management
The local identity provider's realm SHALL hold the realm roles `Tenant-Admin` and `kms-admin`, the client roles `Factory-Admin` and `Factory-Reader` on `scorpio` and on `fuseki`, a confidential development client `xana-user-admin` whose service account holds only `realm-management` `manage-users`, as on the platform, and a test user who is a tenant superuser.

#### Scenario: Managing users locally
- **WHEN** a contributor starts the local environment with the authentication profile and the documented user management settings, and signs in as the tenant superuser test user
- **THEN** the Users area lists the realm's users, and a user created there can sign in after setting a new password

#### Scenario: No more rights than needed
- **WHEN** the realm's `xana-user-admin` service account is inspected
- **THEN** it holds exactly `manage-users` of `realm-management`, and not `view-realm`, `view-clients` or `realm-admin`

### Requirement: Optional dataspace stub
The local environment SHALL offer, under the profile `dataspace` and for tests only, a stub of the dataspace gateway and its identity provider. It SHALL keep one factory owner's side of its conversations by the protocol's validity and state rules (`protocol.md` of the dataspace repository), refuse what they refuse, let a test deliver the machine builder's messages, and list what the backend sent.

#### Scenario: A support request over the stub
- **WHEN** the backend uses the stub with its documented client and secret and sends a support request
- **THEN** the stub opens an `OPEN` conversation, a message the test delivers in reply arrives in the backend's inbox, and the conversation lists no outstanding request

#### Scenario: Wrong secret
- **WHEN** a client asks for a token with another secret
- **THEN** the stub refuses with `401`

#### Scenario: The machine builder escalated
- **WHEN** the test delivers the machine builder's `escalate`
- **THEN** the factory owner's `close` and `deescalate` are refused with `409` and the reason `not_escalator`, its `inform` is accepted, and the machine builder's `close` closes the conversation

#### Scenario: Validity and state rules
- **WHEN** the backend sends a `close` without an outcome, a `cancel` without `in_reply_to`, a `deescalate` in an `OPEN` conversation, or a `close` as `escalated` before an `escalate`
- **THEN** the first two are refused with `422`, and the others with `409`

#### Scenario: Closed
- **WHEN** a conversation is closed and the backend sends an `inform`
- **THEN** it is refused with `409` and the reason `conversation_closed`, and a `reopen` is accepted

#### Scenario: Nothing to answer
- **WHEN** the test delivers a machine builder's message before the backend has sent anything
- **THEN** the stub refuses with `409`

#### Scenario: Without the profile
- **WHEN** the environment is started without the profile
- **THEN** no stub runs

### Requirement: The stub keeps the access decided
The dataspace stub SHALL keep the access the backend approves or denies for a capability and report it in the machine builder's access until the backend resets it, `on-request` before any decision for related entities and history.

#### Scenario: Approved, then reset
- **WHEN** the backend approves `twin:adjacents` for the machine builder, and later resets it
- **THEN** the access reads `approved` after the approval, and `on-request` again after the reset
