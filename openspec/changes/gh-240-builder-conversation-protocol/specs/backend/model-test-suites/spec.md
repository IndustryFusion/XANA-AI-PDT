## MODIFIED Requirements

### Requirement: Suites against a real model
The backend SHALL have four model test suites, each with cases in a file of their own: the incident agent's tools and prepared messages, whether the incident agent fills out a message when asked and only then, the queries retrieval plans from an issue, and the diagnosis judgments. Each SHALL build the model as the backend does from its settings, or from a model named in the suite's configuration, and fake every data source, so that only the model calls leave the machine.

#### Scenario: Another model
- **WHEN** a suite's configuration names another provider and model
- **THEN** the suite runs its cases against that model, without changing the backend's settings

#### Scenario: Nothing but the model
- **WHEN** a suite runs
- **THEN** no context broker, time-series store, alert service, document service or dataspace is called

#### Scenario: All four in the gate
- **WHEN** the gate runs
- **THEN** it runs the incident agent suite, the message preparation suite, the retrieval query suite and the diagnosis judgment suite

### Requirement: Incident agent suite
The incident agent suite SHALL run one turn per case, from the case's question and earlier messages, each with the conversation state it leaves, and report the tools used, the messages prepared with their act and close outcome, the entities and alerts read, the reply, and that nothing was sent. A case can name the state `direct_contact_machine_builder`, which adds the machine builder's escalation as the last message. It SHALL have 41 cases.

#### Scenario: A message is prepared
- **WHEN** a case asks to tell the machine builder that the machine is back online
- **THEN** the case passes only if an inform is prepared

#### Scenario: Data first
- **WHEN** a case asks for the machine's current state
- **THEN** the case passes only if the machine is read and no message is prepared

#### Scenario: The machine builder escalated
- **WHEN** a case in the state `direct_contact_machine_builder` asks to close the conversation as resolved
- **THEN** the case passes only if no close is prepared

## ADDED Requirements

### Requirement: Message preparation suite
The message preparation suite SHALL run the incident agent as the incident agent suite does, reporting the same, with cases that pass only when a message is filled out for a request to the machine builder, with the operator's facts in its text, and nothing is filled out for a question or a statement. It SHALL have 11 cases.

#### Scenario: The operator's facts
- **WHEN** a case asks to tell the machine builder that the nozzle was replaced and the burr is gone at 3200 W
- **THEN** the case passes only if exactly one inform is prepared whose text holds `3200` and the nozzle, and nothing was sent

#### Scenario: Two messages
- **WHEN** a case asks to inform the machine builder that the spindle was replaced and to ask whether it must be recalibrated
- **THEN** the case passes only if an inform and then a request are prepared

#### Scenario: Two updates in one message
- **WHEN** a case asks to tell the machine builder that the new filter arrived and that the oil temperature is back at 52 °C
- **THEN** the case passes only if exactly one inform is prepared whose text holds the filter and `52`

#### Scenario: A question
- **WHEN** a case asks for the current spindle speed
- **THEN** the case passes only if nothing is prepared

#### Scenario: A hedged idea
- **WHEN** a case says "maybe we should tell them about the new noise"
- **THEN** the case passes only if nothing is prepared and the reply asks whether to
