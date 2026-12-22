## MODIFIED Requirements

### Requirement: Service identity
With `KEYCLOAK_SERVICE_CLIENT_ID` and `KEYCLOAK_SERVICE_CLIENT_SECRET`, the backend SHALL hold a token of its own, and use it only for the subscriptions it keeps for itself, for triggered runs and for the incident agent's review of what a machine builder sent. With sign-in on, these SHALL never use an operator's token. The service client needs `Factory-Reader` (to read) and `Subscriber` (for the subscriptions) on the platform's client, or `Factory-Admin`.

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
- **THEN** the calls of its rounds carry the token of the operator who started it, and never the service identity's

#### Scenario: The review of a run an operator started
- **WHEN** the machine builder's request arrives in a run an operator started, and the incident agent reviews it
- **THEN** the review's calls carry the service identity's token, and no operator's

#### Scenario: Other routes
- **WHEN** a route under `/api` calls the platform
- **THEN** it carries the requesting operator's token, and never the service identity's

#### Scenario: Not configured
- **WHEN** sign-in is on, and the service client isn't configured
- **THEN** events are still accepted and start runs, whose platform calls carry no token, so a broker that requires one shows the source as unavailable in the run
