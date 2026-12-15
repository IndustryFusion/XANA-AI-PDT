# Spec Delta

## MODIFIED Requirements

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
