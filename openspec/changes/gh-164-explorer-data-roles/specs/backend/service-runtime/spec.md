## ADDED Requirements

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
The health report SHALL list apart, as `access`, what the signed-in operator may do -- read and change the factory's data in the context broker, receive live updates from the MQTT broker, and, where the machine watch is configured, have machine events subscribed with their identity -- each `ok`, `no_role`, `refused`, `not_signed_in` or `unknown`, with a detail. `access` SHALL never change the overall health.

#### Scenario: No read role
- **WHEN** the signed-in operator has neither Factory-Admin nor Factory-Reader, and the brokers are up
- **THEN** the broker and MQTT checks are `ok`, the overall health isn't degraded by them, reading and live updates are `no_role` naming the roles, and neither broker is asked with the operator's token

#### Scenario: A role the broker refuses
- **WHEN** the operator has a read role, and the broker answers their token with 401 or 403
- **THEN** reading is `refused`, its detail says it is likely a misconfiguration, with the status, whether a token was sent, the start of the broker's answer and the usual causes, without the token; the overall health is unchanged

#### Scenario: Write access
- **WHEN** the operator has Factory-Admin, or not
- **THEN** changing the data is `ok`, or `no_role` naming Factory-Admin, from the role alone, without a write to the broker

#### Scenario: Machine events refused to the operator
- **WHEN** the broker refuses the machine watch's subscription made with the operator's identity (401 or 403)
- **THEN** the `machine_events` check is `unknown` and not part of the overall health, and machine events in access are `no_role` naming Factory-Admin, or `refused` if the operator has it

#### Scenario: The broker is down
- **WHEN** the context broker doesn't answer
- **THEN** reading is `unknown`

#### Scenario: Access restored
- **WHEN** reading was `refused` or the machine watch refused to the operator, and the broker then accepts the operator's token or the subscription
- **THEN** the next report after the cache time shows reading `ok` and the `machine_events` check `ok` and part of the overall health again

#### Scenario: Another operator
- **WHEN** another operator signs in
- **THEN** their access is checked anew, also within the report's cache time

## MODIFIED Requirements

### Requirement: Every connection in the health report
The health report SHALL hold checks for `memory`, `timeseries`, `broker`, `llm`, `alerta`, `mqtt`, `pgrest`, `gateway`, `dataspace_connector`, `ifric`, `fuseki` and `machine_events`, each with its probe address, with any password masked, and a hint of what to look at.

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
