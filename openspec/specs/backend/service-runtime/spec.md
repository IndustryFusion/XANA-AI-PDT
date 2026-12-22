# backend/service-runtime Specification

## Purpose
Defines how the backend service is configured, which language model it uses, how it keeps secrets out of its output, and how it reports the health of its dependencies, including when some of them are not running.

## Requirements

### Requirement: Configuration from the environment
The backend SHALL read all of its configuration from environment variables, with a documented default for every non-secret setting, and SHALL refuse to start when a setting is invalid.

#### Scenario: Start with defaults
- **WHEN** the backend starts with only the documented required variables set
- **THEN** it starts and uses the documented defaults for every other setting

#### Scenario: Invalid setting
- **WHEN** the backend starts with a setting that cannot be used (for example a confidence threshold of `1.5` or an unknown language model provider)
- **THEN** it does not start, and its output names the variable and the reason

#### Scenario: Documented variables
- **WHEN** a contributor reads the backend's example environment file
- **THEN** every variable the backend reads is listed with its meaning and default, and secret variables have no real value

### Requirement: Secrets stay secret
The backend SHALL NOT include secret settings (passwords, API keys, tokens) in any response, log line or error message, including tokens carried in the addresses of subscriptions.

#### Scenario: Secret in a connection address
- **WHEN** a dependency whose configured address contains a password fails its health check
- **THEN** the reported detail and the log show the address with the password masked

#### Scenario: Configuration error
- **WHEN** the backend refuses to start because of an invalid secret setting
- **THEN** the message names the variable but not its value

#### Scenario: Token in a subscription address
- **WHEN** a subscription is created, renewed or fails, at any log level
- **THEN** the token appears in no log line, response or error message

#### Scenario: Library log line
- **WHEN** a library logs an address with a password or a bearer token
- **THEN** the log shows it masked

### Requirement: Language model selection
The backend SHALL create its language model from configuration. Local Ollama is the default. Anthropic and OpenAI are also selectable, as are OpenAI-compatible servers such as OpenVINO Model Server through a base address, and a scripted provider that gives fixed answers without any model. Changing provider SHALL require no code change.

#### Scenario: Default provider
- **WHEN** no provider is configured
- **THEN** the backend uses the configured model on the local Ollama server

#### Scenario: Switch provider
- **WHEN** the operator of the deployment sets the provider to `anthropic` with a model name and API key
- **THEN** the backend uses that provider after a restart

#### Scenario: Missing key for a cloud provider
- **WHEN** a cloud provider is selected without its API key
- **THEN** the backend does not start and names the missing variable

#### Scenario: OpenAI-compatible server
- **WHEN** the provider is `openai` with a base address and no API key
- **THEN** the backend starts and sends its model calls to that address

#### Scenario: Scripted provider
- **WHEN** the provider is set to `scripted`
- **THEN** the backend answers model requests with fixed, valid answers and makes no network request to any model provider

### Requirement: Dependency health
The backend SHALL report the health of each dependency: memory database, time-series store, NGSI-LD context broker and language model. Each report has a status (`ok`, `degraded`, `error`), its latency and a short detail. The overall status is `ok` when all dependencies are ok, `error` when all fail, and `degraded` otherwise.

#### Scenario: All dependencies reachable
- **WHEN** a client requests the health report and every dependency answers
- **THEN** every check is `ok` with its latency, and the overall status is `ok`

#### Scenario: Model list
- **WHEN** a client requests the health report
- **THEN** it lists the agent's model with its name, role and availability, and the language model check names the provider's display name when one is configured

#### Scenario: Model not available
- **WHEN** the model server cannot be reached, or does not have the configured model
- **THEN** the model is listed as not available, and the language model check says why

#### Scenario: One dependency down
- **WHEN** the context broker cannot be reached
- **THEN** its check is `error` with a detail saying it could not be reached, the other checks are unaffected, and the overall status is `degraded`

#### Scenario: Slow dependency
- **WHEN** a dependency does not answer within the configured check timeout
- **THEN** its check is `error` with a timeout detail, and the health report still answers within the timeout plus a small margin

#### Scenario: Cached and fresh report
- **WHEN** a client requests the health report twice within the cache period without asking for a fresh check
- **THEN** the second answer is the cached report with its original check time; asking for a fresh check runs the checks again

### Requirement: Starts without its dependencies
The backend SHALL start and serve its health report even when some or all of its dependencies are unreachable.

#### Scenario: Nothing reachable
- **WHEN** the backend starts while the memory database, time-series store, context broker and language model are all unreachable
- **THEN** it starts, and the health report shows every check as `error`

### Requirement: Local model settings
The backend SHALL send a local model the configured context size, SHALL give it the expected answer structure, SHALL accept an answer given as content or as a tool call, and SHALL turn reasoning off.

#### Scenario: Long prompt
- **WHEN** a prompt longer than the local model server's default context is sent
- **THEN** the model receives it in full, up to the configured context size

#### Scenario: Answer as a tool call
- **WHEN** a local model gives its structured answer as a tool call with empty content
- **THEN** the answer is used as if it had been given as content

### Requirement: Optional tracing
The backend SHALL trace model calls with their run when tracing is configured, and SHALL work unchanged when it is not configured or its package is not installed.

#### Scenario: Not configured
- **WHEN** no tracing keys are set
- **THEN** no tracing happens and no tracing package is needed

#### Scenario: Configured without the package
- **WHEN** tracing keys are set and the tracing package is not installed
- **THEN** the backend starts, logs a warning, and runs work without tracing

#### Scenario: Configured
- **WHEN** tracing is configured and a run's round executes
- **THEN** its model calls are traced with the run identifier, the machine and the round

### Requirement: Database TLS settings
The backend SHALL apply a configured TLS mode and root certificate to its database connections, without overriding what a database URL already states.

#### Scenario: TLS required
- **WHEN** `POSTGRES_SSLMODE=require` is set
- **THEN** connections to the memory database and the time-series store use that mode

#### Scenario: URL already states a mode
- **WHEN** a database URL already has an `sslmode`
- **THEN** the URL keeps it

### Requirement: Liveness route
The backend SHALL answer a liveness route whether or not its dependencies are reachable, without checking them.

#### Scenario: Dependencies down
- **WHEN** no dependency can be reached, and a client requests the liveness route
- **THEN** it answers success at once

### Requirement: Encryption key for the gateway
A backend with `GATEWAY_URL` SHALL have a valid `SETTINGS_ENCRYPTION_KEY`.

#### Scenario: Missing key
- **WHEN** the backend starts with `GATEWAY_URL` and no key
- **THEN** it stops with a message naming `SETTINGS_ENCRYPTION_KEY` and how to make one

#### Scenario: Invalid key
- **WHEN** the key is not a valid key
- **THEN** it stops with a message naming the variable, never its value

#### Scenario: No gateway
- **WHEN** the backend starts without `GATEWAY_URL`
- **THEN** it needs no key

#### Scenario: Secrets are masked
- **WHEN** the secret or the key would appear in a log
- **THEN** it is masked

### Requirement: Dataspace health
The health report SHALL include `gateway` and `connector` checks.

#### Scenario: Gateway up
- **WHEN** the gateway answers its health route and the token is accepted
- **THEN** both checks are `ok`, and the connector's detail says how far it could check

#### Scenario: Gateway down
- **WHEN** the gateway can't be reached
- **THEN** `gateway` is `error`

#### Scenario: Not connected
- **WHEN** the gateway is up and there is no valid token
- **THEN** `gateway` is `ok`, and `connector` is `degraded`, saying that the backend is not connected

#### Scenario: Adapter failing
- **WHEN** the gateway is up and an authenticated read answers `503`
- **THEN** `connector` is `error`

#### Scenario: Dataspace not configured
- **WHEN** no gateway is configured
- **THEN** both are `ok`, saying so, and the overall state is unchanged

### Requirement: Registry health
The health report SHALL include an `ifric` check, for which `401` and `403` are failures.

#### Scenario: Works
- **WHEN** the registry answers for the own company with the dataspace token
- **THEN** the check is `ok`

#### Scenario: Refused
- **WHEN** it answers `401` or `403`
- **THEN** the check is `error`, saying that the registry refused the token

#### Scenario: Down
- **WHEN** it can't be reached or fails
- **THEN** the check is `error`

#### Scenario: No token
- **WHEN** the backend isn't connected to the dataspace
- **THEN** the check is `degraded`, saying so

#### Scenario: Not configured
- **WHEN** `IFRIC_URL` is not set
- **THEN** the check is `ok`, saying so, and doesn't count towards the overall state

### Requirement: Machine events in the health report
The health report SHALL have a `machine_events` check, with the subscription's state in its detail.

#### Scenario: States
- **WHEN** the state is `active`, `waiting_for_identity`, `delivery_failing`, `no_delivery_in_tenant` or `failed`
- **THEN** the check is `ok`, `degraded`, `degraded`, `degraded` or `error`

#### Scenario: A service identity that fails
- **WHEN** the check is waiting for an identity, and the service identity failed
- **THEN** the detail says why, naming no secret

#### Scenario: Not configured
- **WHEN** the state is `not_configured`
- **THEN** the check is `ok`, says so, and doesn't count towards the overall result

#### Scenario: Sign-in on without a service client
- **WHEN** sign-in is on, the machine watch is configured, and no service client is
- **THEN** the check is `ok`, says that machine events need the service client, and doesn't count towards the overall result, whoever is signed in

### Requirement: The new secrets stay secret
`EVENT_WEBHOOK_SECRET`, `KEYCLOAK_SERVICE_CLIENT_SECRET` and the service identity's token SHALL be in no response, log or error message.

#### Scenario: Refused by the broker
- **WHEN** the broker's answer quotes the subscription
- **THEN** neither the log nor the health report holds the secret

#### Scenario: Settings incomplete
- **WHEN** `CALLBACK_BASE_URL` is set without `EVENT_WEBHOOK_SECRET`, or only one of the service client's two settings is set
- **THEN** the backend stops, with a message naming the variable, never a value

### Requirement: Every connection in the health report
The health report SHALL hold checks for `memory`, `timeseries`, `broker`, `llm`, `alerta`, `mqtt`, `pgrest`, `gateway`, `dataspace_connector`, `ifric`, `fuseki`, `machine_events` and `manuals`, each with its probe address, with any password masked, and a hint of what to look at.

#### Scenario: One service stops
- **WHEN** any one service stops
- **THEN** only its own check is `error`, the report still answers, and the rest of the app keeps working

#### Scenario: What depends on a stopped service
- **WHEN** the context broker stops
- **THEN** the `broker` check is `error`, and `machine_events`, which follows from it, is `degraded`

#### Scenario: Refused
- **WHEN** a service other than the context and MQTT brokers answers 401 or 403
- **THEN** its check is `error`, and says it was refused

#### Scenario: An empty ontology
- **WHEN** Fuseki answers, and the dataset holds nothing
- **THEN** the check is `degraded`, and says so

#### Scenario: MQTT with nobody signed in
- **WHEN** sign-in is on, nobody is signed in, and the MQTT broker can be reached
- **THEN** the MQTT check is `ok`: it checks only that the broker can be reached, whoever is signed in; who it accepts is access

#### Scenario: Refused MQTT credentials
- **WHEN** the MQTT broker refuses the operator's credentials
- **THEN** live updates are `refused` in access, and the MQTT check is unchanged

#### Scenario: No secret
- **WHEN** an address holds a password, in its query too under a name with password, token, key or secret, or a service needs a key
- **THEN** neither is in the report

### Requirement: Service settings
`GET /api/config` SHALL give the service addresses in use, read-only, and no route SHALL take the address of a service the backend calls.

#### Scenario: Read
- **WHEN** a client asks for the settings
- **THEN** each has a key, a label and the address in use, with any password masked, and is marked as not editable

#### Scenario: A change
- **WHEN** a client sends anything to `/api/config` with another method
- **THEN** it is refused, and nothing changes

### Requirement: Why the dataspace is not connected
When the backend is not connected to a configured dataspace, the `dataspace_connector` check SHALL say why the last attempt failed, and whether the backend is still trying, without addresses, tokens or secrets.

#### Scenario: Still trying
- **WHEN** connecting at startup failed because the dataspace can't be reached
- **THEN** `dataspace_connector` is `degraded`, and its detail gives the reason and says that the backend tries again

#### Scenario: Stopped trying
- **WHEN** connecting failed because the credential was rejected
- **THEN** `dataspace_connector` is `degraded`, and its detail says that the credential was rejected and that the backend does not try again by itself

#### Scenario: Connected afterwards
- **WHEN** a later attempt succeeds
- **THEN** the detail no longer names the earlier failure

### Requirement: Automatic archive setting
The backend SHALL read `AUTO_ARCHIVE_AFTER_S`, a whole number of seconds, 3600 by default, where `0` turns automatic archiving off.

#### Scenario: Default
- **WHEN** the setting is not given
- **THEN** finished runs are archived automatically after 3600 seconds

#### Scenario: Invalid value
- **WHEN** the value is negative or not a whole number
- **THEN** the backend stops at startup with a message naming `AUTO_ARCHIVE_AFTER_S`

### Requirement: Tracing address
The backend SHALL send traces to the address in `LANGFUSE_HOST` or `LANGFUSE_BASE_URL`, and SHALL send nothing when the tracing keys are not set.

#### Scenario: Address and keys
- **WHEN** the keys and an address are set, and a run's round calls the model
- **THEN** its traces reach that address (test with a stand-in server)

#### Scenario: Either name
- **WHEN** only `LANGFUSE_BASE_URL` is set, or only `LANGFUSE_HOST`
- **THEN** that address is used

#### Scenario: Two different addresses
- **WHEN** `LANGFUSE_HOST` and `LANGFUSE_BASE_URL` are set to different addresses
- **THEN** the backend stops at startup with a message naming both variables

#### Scenario: No keys
- **WHEN** an address is set and no keys
- **THEN** no trace is sent, and the stand-in server gets no request

### Requirement: The context broker's answer in its check
The read access to the context broker SHALL be asked with `Accept: application/ld+json`. When the broker refuses it, its detail SHALL give the status, whether a token was sent, and the start of the broker's answer (its `title` and `detail`, else its first 300 characters), with the token and configured secrets masked, and SHALL name the usual causes in order.

#### Scenario: A refusal with an answer
- **WHEN** the broker answers the operator's token with 401 and problem details
- **THEN** reading is `refused`, and the detail says the token was refused, with the status, whether a token was sent, and the answer's title and detail, and no secret

#### Scenario: Another failure
- **WHEN** the broker answers the read with another status
- **THEN** reading is `unknown`, with that status

#### Scenario: The hint
- **WHEN** reading is `refused`
- **THEN** its detail names `KEYCLOAK_URL` not the issuer the broker checks, and `NGSI_TENANT`

### Requirement: Availability apart from access
The health report's checks SHALL say whether each service is available, independent of the signed-in operator: the context broker by its health endpoint (`/q/health/ready`) asked without a token, or, where it has none, by whether it answers at all; the MQTT broker by whether it can be reached. A service the installation has not set up SHALL be `not_configured`. Only the checks of what is set up SHALL make up the overall health.

#### Scenario: An outage
- **WHEN** the context broker is not ready, or doesn't answer
- **THEN** its check is `error` and the overall health degraded, with or without the operator's roles

#### Scenario: A dataspace that is not configured
- **WHEN** the installation has no gateway address, no client for the connection, or no participant credential (neither in the deployment nor stored by an operator)
- **THEN** the gateway (without an address), connector and IFRIC checks are `not_configured`, saying what is missing, and not part of the overall health

#### Scenario: A configured dataspace that is down
- **WHEN** the dataspace is set up, and the gateway can't be reached or the connection isn't made
- **THEN** its checks are `error` or `degraded`, and the overall health degraded

#### Scenario: Without a health endpoint
- **WHEN** the broker has no `/q/health/ready` and answers a request without a token with 200, 401 or 403
- **THEN** its check is `ok`

### Requirement: The operator's access in the health report
The health report SHALL list apart, as `access`, what the operator who asks for it may do -- read and change the factory's data in the context broker, and receive live updates -- each `ok`, `no_role`, `refused`, `not_signed_in` or `unknown`, with a detail, checked with that operator's token only. `access` SHALL never change the overall health.

#### Scenario: No read role
- **WHEN** the signed-in operator has neither Factory-Admin nor Factory-Reader, and the brokers are up
- **THEN** the broker and MQTT checks are `ok`, the overall health isn't degraded by them, reading and live updates are `no_role` naming the roles, and neither broker is asked with the operator's token

#### Scenario: A role the broker refuses
- **WHEN** the operator has a read role, and the broker answers their token with 401 or 403
- **THEN** reading is `refused`, its detail says it is likely a misconfiguration, with the status, whether a token was sent, the start of the broker's answer and the usual causes, without the token; the overall health is unchanged

#### Scenario: Write access
- **WHEN** the operator has Factory-Admin, or not
- **THEN** changing the data is `ok`, or `no_role` naming Factory-Admin, from the role alone, without a write to the broker

#### Scenario: The broker is down
- **WHEN** the context broker doesn't answer
- **THEN** reading is `unknown`

#### Scenario: Access restored
- **WHEN** reading was `refused`, and the broker then accepts the operator's token
- **THEN** the next report after the cache time shows reading `ok`

#### Scenario: Another operator
- **WHEN** another operator signs in
- **THEN** their access is checked anew, also within the report's cache time

#### Scenario: Two operators at once
- **WHEN** an administrator and an operator without a read role are signed in, and each asks for the health report within the cache time
- **THEN** the administrator's report shows reading and changing `ok`, the other's shows both `no_role`, and neither report shows the other operator's access

#### Scenario: Machine events refused to the operator
- **WHEN** the machine watch is configured, and the broker refuses its subscription
- **THEN** `access` lists no entry for machine events, as the subscription never uses an operator's identity, and the refusal shows only in the `machine_events` check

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

### Requirement: Documents settings
The backend SHALL read `RAG_GATEWAY_URL` (an http or https address; empty means no documents), `RAG_GATEWAY_API_KEY`, `RAG_GATEWAY_READ_KEY` and `RAG_GATEWAY_TIMEOUT_S` (default 30 seconds, an upload two minutes). It SHALL refuse to start with an address that isn't http or https, a key with a space, or a timeout that isn't positive.

#### Scenario: No gateway
- **WHEN** the backend starts without `RAG_GATEWAY_URL`
- **THEN** it starts, the documents routes answer 503, and rounds run without retrieval steps

#### Scenario: An invalid key
- **WHEN** `RAG_GATEWAY_API_KEY` contains a space
- **THEN** the backend does not start, and names the variable but not its value

### Requirement: The gateway's keys stay secret
`RAG_GATEWAY_API_KEY` and `RAG_GATEWAY_READ_KEY` SHALL be in no response, log line or error message.

#### Scenario: Logged
- **WHEN** a log line would hold either key
- **THEN** the key is masked

#### Scenario: A failing gateway
- **WHEN** the gateway refuses the key or can't be reached
- **THEN** neither the documents routes' answers nor the `manuals` check hold a key or the gateway's address beyond its masked probe address

### Requirement: The documents check
The `manuals` check, labelled "Documents (RAG)", SHALL list the realm's documents through the gateway with the read key. It SHALL be `not_configured` without `RAG_GATEWAY_URL`, `error` with the reason when listing fails, `degraded` when the embedding or figure model isn't offered by its endpoint, naming it, and `ok` otherwise, saying how many documents are ready in which realm.

#### Scenario: Ready documents
- **WHEN** the realm `plant-a` has two ready documents and one being ingested
- **THEN** the check is `ok` with "2 documents ready in realm plant-a"

#### Scenario: Not configured
- **WHEN** `RAG_GATEWAY_URL` is empty
- **THEN** the check is `not_configured`, and the overall health is unchanged by it

#### Scenario: A model not pulled
- **WHEN** the embedding model's endpoint doesn't list it
- **THEN** the check is `degraded` and names the model with its role

#### Scenario: Recovery
- **WHEN** the gateway was down at the last check and answers at the next one
- **THEN** the check is `ok` again

### Requirement: The RAG tool's models in the health report
The health report's model list SHALL give, after the agent's model, the RAG tool's models as the documents check read them: the embedding model, the figure and description model, and the reranker when it is enabled, each with its role, provider and whether its endpoint lists it, which is unknown when the endpoint offers no list. Without a gateway, or when they can't be read, only the agent's model SHALL be listed.

#### Scenario: Listed apart
- **WHEN** the tool uses `bge-m3` for embeddings and `gemma4` for figures, without a reranker
- **THEN** the model list holds the agent's model, then `bge-m3` with the role `rag_embedding` and `gemma4` with the role `rag_vlm`

#### Scenario: No model list
- **WHEN** a model's endpoint offers no model list
- **THEN** that model's availability is null, and the check isn't degraded by it

#### Scenario: Without the tool
- **WHEN** `RAG_GATEWAY_URL` is empty
- **THEN** the model list holds only the agent's model
