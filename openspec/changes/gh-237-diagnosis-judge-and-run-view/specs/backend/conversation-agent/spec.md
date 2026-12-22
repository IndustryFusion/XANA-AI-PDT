## MODIFIED Requirements

### Requirement: Tools
The agent SHALL read through its data tools, limited to the run's machine and the entities observed in it, and through the ontology's read functions. A tool call that repeats an earlier call of the same turn with the same arguments SHALL not run again; the earlier result stands.

#### Scenario: An entity outside the run
- **WHEN** the model asks for an entity not observed in the run
- **THEN** the tool answers with an error as data, and it isn't read

#### Scenario: A query that calls out
- **WHEN** the model writes an ontology query with `SERVICE`, in any form
- **THEN** the tool answers with an error as data, and Fuseki calls nothing

#### Scenario: A source fails
- **WHEN** a source fails
- **THEN** the tool answers with an error as data, and the turn goes on

#### Scenario: Unknown tool, too many calls
- **WHEN** the model names an unknown tool, or goes on past 6 calls
- **THEN** the turn ends with a reply and nothing else happens

#### Scenario: The same call again
- **WHEN** the model calls a tool with the same arguments as an earlier call in the turn
- **THEN** the tool doesn't run again, no further suggestion is added, and the model is told to use the earlier result

## ADDED Requirements

### Requirement: Acting on the operator's requests
The agent SHALL be told to prepare a message at once when the operator asks to tell, ask, escalate, de-escalate, close or send something, with the operator's facts verbatim and one message per request; to ask first when the operator only states something; to read the data before answering about it; what each close outcome means; and to use the diagnosis only when asked what XANA diagnosed.

#### Scenario: A request for a message
- **WHEN** the operator writes "tell the MB the machine is back online"
- **THEN** the turn prepares an inform (model test case)

#### Scenario: A statement only
- **WHEN** the operator writes "maybe we should let the machine builder know about the vibration reading?"
- **THEN** the turn prepares no message (model test case)

#### Scenario: Giving up
- **WHEN** the operator writes "I'm giving up, please close this as withdrawn"
- **THEN** the close is prepared with the outcome `not_resolved` (model test case)
