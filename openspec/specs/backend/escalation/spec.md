# backend/escalation Specification

## Purpose
Sends an incident to the machine builder through the dataspace, with only the data that the sharing tier and capability access allow, and reports how its delivery went.

## Requirements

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

### Requirement: Data filtered to the tier
Before sending, the backend SHALL filter the data to `DATA_SHARING_POLICY` and to the capability access the dataspace reports, and SHALL add a `policy_check` step with the tier, what is sent and what is withheld and why.

#### Scenario: Minimal
- **WHEN** the tier is `minimal`
- **THEN** only the machine's entity data is sent

#### Scenario: Adjacent
- **WHEN** the tier is `adjacent` and access is allowed
- **THEN** the machine's entity data and related entities are sent, and no history

#### Scenario: Timeseries
- **WHEN** the tier is `timeseries` and access is allowed
- **THEN** entity data, related entities and history are sent

#### Scenario: What history holds
- **WHEN** history is sent, with or without related entities
- **THEN** it holds the machine's own stored values of the last 24 hours, numbers and text alike, and no signals of related entities such as its sensors

#### Scenario: Attributes asked for
- **WHEN** history is sent for a request that names attributes
- **THEN** it holds only those attributes

#### Scenario: Access not allowed
- **WHEN** the tier includes a capability whose access is `on-request`, `pending` or `denied`
- **THEN** its data is withheld, and the policy check names it with the reason

#### Scenario: The message holds no more
- **WHEN** the incident message is sent, at any tier
- **THEN** it holds no related entity or history

### Requirement: Escalation
`POST /api/agent/escalate/{id}` SHALL send the data with `POST /outbox/files`, the incident with `POST /outbox/messages` as a `request` in the same conversation, and move the run to `awaiting_machine_builder` with an `ESC-…` reference. Its `escalate` step SHALL hold the gateway's conversation ID, the request's message ID and the data message's ID.

#### Scenario: Sent
- **WHEN** the operator escalates a run where the preflight says it is possible
- **THEN** the builder's participant receives the files and the request in one conversation, and the run shows the reference, recipient, tier and data sent

#### Scenario: The gateway's IDs
- **WHEN** an escalation has been sent, also after a retry of the message
- **THEN** the `escalate` step's `conversation_id`, `message_id` and `files_message_id` are the IDs the gateway gave the conversation, the request and the files

#### Scenario: Not possible
- **WHEN** the preflight would say it is not possible
- **THEN** the request is refused, with the reason, and nothing is sent

#### Scenario: Files fail
- **WHEN** sending the files fails
- **THEN** the failure is shown as a step, the request names it, no message is sent, the status is unchanged, and clarifying, confirming and escalating again all work

#### Scenario: Message fails
- **WHEN** the files were accepted and sending the message fails
- **THEN** the failure is shown, and escalating again sends the message in the same conversation without sending the files again

#### Scenario: A source fails
- **WHEN** the data can't be read
- **THEN** nothing is sent, and the failure is shown

#### Scenario: At the same time
- **WHEN** two escalations of a run arrive together
- **THEN** one sends and the other is refused as `conflict`

#### Scenario: Other actions during a send
- **WHEN** an operator acts on the run while it is being sent
- **THEN** that is refused as `conflict`, and the stream goes on working

### Requirement: Delivery status
The backend SHALL poll the outbox status until it is final, and show it.

#### Scenario: Delivered
- **WHEN** the gateway reports `notified`
- **THEN** the message shows as `delivered`

#### Scenario: Still on its way
- **WHEN** the gateway reports `pending` or `registered`, or can't be asked
- **THEN** the message shows as `pending`, and is asked about again

#### Scenario: Failed
- **WHEN** the gateway reports `error` or `rejected`
- **THEN** the message shows as `failed` with the reason, and is not asked about again, and the run stays waiting

#### Scenario: Restart
- **WHEN** the backend restarts with a message not yet final
- **THEN** polling goes on

### Requirement: The related entities of a run
`GET /api/agent/related-entities/{id}` SHALL answer `entities`: the IDs of the entities linked to the run's machine, read now, at most 20, whose data a grant of related entities sends, or null when they can't be read. It SHALL send nothing and need the read role.

#### Scenario: Before deciding
- **WHEN** the machine builder requested related entities and the operator asks for them, then grants the request
- **THEN** nothing is sent by asking, and the IDs are those of the entities in the related-entities file the grant sends

#### Scenario: Unknown run
- **WHEN** the run doesn't exist
- **THEN** the answer is `not_found`
