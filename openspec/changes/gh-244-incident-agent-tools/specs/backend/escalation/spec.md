## MODIFIED Requirements

### Requirement: Escalation preflight
`GET /api/agent/escalate-preflight/{id}` SHALL report whether escalation is possible, from the run, the dataspace token, the machine builder and the capability access, with the recipient, tier and data that would be sent, and sending nothing. The item of related entities SHALL name the IDs of the entities linked to the machine, read now, and leave them out when they can't be read.

#### Scenario: Possible
- **WHEN** the run waits for input or confirmation, the backend is connected, the registry names the machine's builder, and it is a compatible peer
- **THEN** the answer is possible, naming the recipient, the tier, and each item of data with its capability

#### Scenario: Whose data
- **WHEN** related entities would be sent
- **THEN** their item names the IDs of the entities linked to the machine; an empty list when none is, no list when they can't be read

#### Scenario: Run state
- **WHEN** the run is in another state, or is already escalated
- **THEN** the answer is not possible, and the reason says so; for another state it names the run's status and says that a support request is possible while it waits for input or for a confirmation

#### Scenario: No dataspace or token
- **WHEN** no dataspace is configured, or the backend isn't connected, or the token has run out
- **THEN** the answer is not possible, and the reason tells these apart

#### Scenario: No builder
- **WHEN** the registry isn't configured, doesn't know the machine, refuses, or can't be reached
- **THEN** the answer is not possible, and the reason tells these apart

#### Scenario: Not a peer
- **WHEN** the builder is not among the compatible participants, or the gateway can't list them
- **THEN** the answer is not possible, and the reason tells these apart

#### Scenario: Nothing may be sent
- **WHEN** the builder's access to the machine's own data is denied, or access can't be read
- **THEN** the answer is not possible, and the reason says so

## ADDED Requirements

### Requirement: The related entities of a run
`GET /api/agent/related-entities/{id}` SHALL answer `entities`: the IDs of the entities linked to the run's machine, read now, at most 20, whose data a grant of related entities sends, or null when they can't be read. It SHALL send nothing and need the read role.

#### Scenario: Before deciding
- **WHEN** the machine builder requested related entities and the operator asks for them, then grants the request
- **THEN** nothing is sent by asking, and the IDs are those of the entities in the related-entities file the grant sends

#### Scenario: Unknown run
- **WHEN** the run doesn't exist
- **THEN** the answer is `not_found`
