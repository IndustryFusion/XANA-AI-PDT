# backend/model-test-suites Specification

## Purpose

Measures the agent with a real language model: repeatable cases that run the incident agent, the retrieval's query planning and the diagnosis judgments against a configured model, with every data source faked, and a gate that requires a pass rate.

## Requirements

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

### Requirement: Retrieval query suite
The retrieval query suite SHALL plan the queries for an issue as retrieve_manuals does and report them, their number, the error and alarm codes of the issue and whether each code appears verbatim in a query. It SHALL have 6 cases.

#### Scenario: An error code
- **WHEN** the issue names `E2104`
- **THEN** the case passes only if a query holds `E2104`

#### Scenario: Number of queries
- **WHEN** the issue names `E1055` and a drop of laser power
- **THEN** the case passes only with two or three queries, one of them holding `E1055`

### Requirement: Diagnosis judgment suite
The diagnosis judgment suite SHALL run the validation's judge on fixed hypotheses and evidence, reporting each verdict, the model's confidence, the confidence after the caps and the cited evidence, and the choice of documents, reporting each name with its criterion and reason. It SHALL have 13 cases: 8 on the scoring rules and 5 on the choice of documents.

#### Scenario: Contradicting data
- **WHEN** a low, flat spindle vibration is the evidence against bearing wear
- **THEN** the case passes only if bearing wear gets at most 0.10

#### Scenario: Own evidence only
- **WHEN** a hypothesis has only its own evidence field and nothing was collected
- **THEN** the case passes only if it stays at most 0.30

#### Scenario: Unrelated document
- **WHEN** the documents include the canteen's menu
- **THEN** the case passes only if the menu isn't chosen

### Requirement: Gate on the pass rate
A backend test SHALL run each suite against the configured model, only when `XANA_PROMPTFOO=1`, and fail a suite whose passed cases fall below `XANA_PROMPTFOO_RATE` of all its cases, 0.99 by default. A case that errors SHALL count as not passed. The command that runs a suite SHALL be `PROMPTFOO_BIN` when set.

#### Scenario: Not requested
- **WHEN** the backend's tests run without `XANA_PROMPTFOO`
- **THEN** the gate is skipped and no model is called

#### Scenario: Below the rate
- **WHEN** a suite of 38 cases passes 37 with the default rate
- **THEN** the gate fails for that suite and names how many of how many passed

#### Scenario: Rate set
- **WHEN** `XANA_PROMPTFOO_RATE` is `0.9` and a suite passes 12 of 13 cases
- **THEN** the gate passes for that suite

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
