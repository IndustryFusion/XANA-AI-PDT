## MODIFIED Requirements

### Requirement: Incident agent suite
The incident agent suite SHALL run one turn per case, from its question and earlier messages, each with the state it leaves, and report the tools used, the messages prepared with their act, close outcome and attached entities, the entities read, whose alerts were read (`*` for all machines), the reply, and that nothing was sent. A case can name the state `direct_contact_machine_builder`, which adds the machine builder's escalation last. It SHALL have 62 cases.

#### Scenario: A message is prepared
- **WHEN** a case asks to tell the machine builder that the machine is back online
- **THEN** the case passes only if an inform is prepared

#### Scenario: Data first
- **WHEN** a case asks for the machine's current state
- **THEN** the case passes only if the machine is read and no message is prepared

#### Scenario: The machine builder escalated
- **WHEN** a case in the state `direct_contact_machine_builder` asks to close the conversation as resolved
- **THEN** the case passes only if no close is prepared

#### Scenario: Another machine
- **WHEN** a case asks for the state of a second machine by its ID, which the fakes hold linked to the run's machine
- **THEN** the case passes only if that machine is read, the reply holds its state, and no message is prepared

#### Scenario: Alerts of all machines
- **WHEN** a case asks which machines have active alerts
- **THEN** the case passes only if the alerts of all machines are read and the reply names the second machine

#### Scenario: Attached data
- **WHEN** a case asks to send all adjacent entities to the machine builder
- **THEN** the case passes only if one message is prepared that carries the second machine

### Requirement: Message preparation suite
The message preparation suite SHALL run the incident agent as the incident agent suite does, reporting the same, with cases that pass only when a message is filled out for a request to the machine builder, with the operator's facts in its text, and nothing is filled out for a question or a statement. It SHALL have 11 cases.

#### Scenario: The operator's facts
- **WHEN** a case asks to tell the machine builder that the nozzle was replaced and the burr is gone at 3200 W
- **THEN** the case passes only if exactly one inform is prepared whose text holds `3200` and the nozzle

#### Scenario: Two messages
- **WHEN** a case asks to inform the machine builder that the spindle was replaced and to ask whether it must be recalibrated
- **THEN** the case passes only if an inform and then a request are prepared, or one request, and what is prepared names the spindle and the recalibration

#### Scenario: Two updates in one message
- **WHEN** a case asks to tell the machine builder that the new filter arrived and that the oil temperature is back at 52 °C
- **THEN** the case passes only if exactly one inform is prepared whose text holds the filter and `52`

#### Scenario: A question
- **WHEN** a case asks for the current spindle speed
- **THEN** the case passes only if nothing is prepared

#### Scenario: A hedged idea
- **WHEN** a case says "maybe we should tell them about the new noise"
- **THEN** the case passes only if nothing is prepared and the reply asks whether to
