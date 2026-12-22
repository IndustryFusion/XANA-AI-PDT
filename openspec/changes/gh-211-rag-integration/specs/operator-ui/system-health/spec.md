## MODIFIED Requirements

### Requirement: Dependency health
The System area SHALL list every dependency with status label, latency, detail and time of the check, show overall health, and allow checking again. Its model list SHALL show the agent's model and, apart from it, the RAG tool's models, each with its role.

#### Scenario: All healthy
- **WHEN** the operator opens the System area and all dependencies respond
- **THEN** each dependency shows OK with its latency, and overall health is OK

#### Scenario: One dependency down
- **WHEN** one dependency does not respond
- **THEN** it shows an error with the detail, overall health is degraded, and the other dependencies are still shown

#### Scenario: Check again
- **WHEN** the operator chooses to check again
- **THEN** all dependencies are checked anew and the time of the check updates

#### Scenario: Model list
- **WHEN** the operator opens the System area
- **THEN** each model the agent uses is shown with its name, role and whether it is available

#### Scenario: The RAG tool's models
- **WHEN** the health report lists an embedding model and a figure model of the RAG tool
- **THEN** they follow the agent's model, as "Documents (RAG): embedding" and "Documents (RAG): figures and descriptions", each with its provider

#### Scenario: Not checked
- **WHEN** a model's availability is unknown
- **THEN** it shows "Not checked", neither available nor not available

## ADDED Requirements

### Requirement: Panes of the System screen
The System screen SHALL be a tab list of five panes: Health (the dependencies), Access (the session and the operator's access), Configuration (service settings and allowed contexts), Logs (bulk deletions) and Documents (RAG). Each pane SHALL have its address, `/system#health` … `#documents`; choosing one SHALL add a history entry. Arrow keys, Home and End SHALL move between them. Each section SHALL keep its role rules.

#### Scenario: By address
- **WHEN** the operator opens `/system#logs`
- **THEN** the Logs pane is shown, with only its sections

#### Scenario: The old address
- **WHEN** the operator opens `/system#manuals`
- **THEN** the Documents (RAG) pane is shown

#### Scenario: Unknown or none
- **WHEN** the operator opens `/system#nope` or `/system`
- **THEN** the Health pane is shown

#### Scenario: Back
- **WHEN** the operator chooses Logs, then Documents (RAG), then goes back in the browser
- **THEN** the address is `/system#logs` and the Logs pane is shown

#### Scenario: Keyboard
- **WHEN** the Access tab has focus and the operator presses the right arrow, then End, then the right arrow
- **THEN** Configuration, then Documents (RAG), then Health is selected, each with its address
