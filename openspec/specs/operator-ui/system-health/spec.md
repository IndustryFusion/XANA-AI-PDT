# operator-ui/system-health Specification

## Purpose
Shows operators and maintainers whether every service the diagnostic system depends on is reachable, and lets them review service settings and the session.

## Requirements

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

### Requirement: Service settings
The System area SHALL show the service addresses in use and let the operator change them, validating addresses before saving and showing which values come from the deployment and which were changed.

#### Scenario: Change an address
- **WHEN** the operator enters a valid address and saves
- **THEN** the setting is saved, marked as changed, and the next health check uses it

#### Scenario: Invalid address
- **WHEN** the operator enters an address that is not a valid URL
- **THEN** saving is refused and the field shows the problem

#### Scenario: Reset to deployment value
- **WHEN** the operator resets a changed setting
- **THEN** the deployment's value is used again

### Requirement: Session state
The System area SHALL show the identity provider, the signed-in user, the session state (active, refreshing, expired) and the time left on the token.

#### Scenario: Session shown
- **WHEN** the operator opens the System area while signed in
- **THEN** the identity provider, user and an active session state are shown

#### Scenario: Token countdown
- **WHEN** the operator opens the System area while signed in
- **THEN** the time left on the token is shown and counts down

### Requirement: Settings on a backend are read-only
On the backend source, the service settings SHALL show the addresses in use, and offer nothing to change.

#### Scenario: Shown
- **WHEN** the System area opens on a backend build
- **THEN** the addresses are listed, with no field or button to change them, and it says that they are set at deployment

#### Scenario: A save anyway
- **WHEN** `saveServiceSettings` is called on the backend source
- **THEN** it is refused as `conflict`, and nothing is sent to the backend

### Requirement: What a check looked at
The health table SHALL show each check's probe and hint, when it has them.

#### Scenario: A failing check
- **WHEN** a check has failed
- **THEN** the table shows where it looked, and what to look at

### Requirement: Allowed contexts
The System area SHALL list the contexts an imported entity may name, each with its source (NGSI-LD core, built in, deployment, added here) and, for a built-in one, its label, and SHALL let an operator who may change the list add a context and remove one added here, after confirming. Before a context is added, it SHALL say that the broker fetches it from inside the platform and that its owner decides what names mean, and SHALL name the risks the backend reports for that address.

#### Scenario: The list
- **WHEN** the operator opens the System area
- **THEN** the allowed contexts are listed with their source, a built-in one with its label such as "Built in: schema.org", and only those added here offer *Remove…*

#### Scenario: Without the role
- **WHEN** the signed-in operator may not change the list
- **THEN** the list is shown without *Allow…* and *Remove…*, and says which role may change it, such as "Only an operator with Factory-Admin on client scorpio can change this list."

#### Scenario: Adding warns first
- **WHEN** the operator enters `http://contexts.example.net/c.jsonld` and chooses *Allow…*
- **THEN** a dialog states what allowing a context means and that this one is plain http, and offers *Allow anyway*; confirming lists it as added here

#### Scenario: No further risk
- **WHEN** the address has no risk beyond its owner
- **THEN** the dialog states what allowing a context means, and offers *Allow*

#### Scenario: No URL
- **WHEN** the operator chooses *Allow…* without a URL
- **THEN** the field asks for the context's URL

#### Scenario: Removing
- **WHEN** the operator removes a context added here, and confirms
- **THEN** it is no longer listed, and the dialog has said that entities already in the broker stay

#### Scenario: Not editable
- **WHEN** the backend can't add contexts
- **THEN** the list is shown without a way to add, and says why, whether or not the operator has the role

### Requirement: Your access
The System screen SHALL show, apart from the dependency health, what the signed-in operator may do: each access with its status -- Allowed, No access (role missing) as neutral information, Access problem as a warning, Not signed in, Not checked -- and its detail. The operator's access SHALL never change the overall health shown.

#### Scenario: No read role
- **WHEN** the operator has no read role and the context broker is up
- **THEN** the overall health and the context broker are OK, and reading shows "No access (role missing)" naming the roles

#### Scenario: Access problem
- **WHEN** the broker refuses an operator whose role allows reading
- **THEN** reading shows "Access problem" as a warning, and the overall health is unchanged

#### Scenario: Outage
- **WHEN** the context broker is down
- **THEN** the overall health is degraded, with or without a role

### Requirement: Not configured
A dependency the installation has not set up, such as a dataspace without its settings, SHALL show "Not configured" as neutral information and SHALL not change the overall health; one set up and unreachable SHALL stay degraded.

#### Scenario: No dataspace
- **WHEN** no dataspace is configured
- **THEN** its checks show "Not configured", and the overall health is OK if everything else is

#### Scenario: Configured but down
- **WHEN** the dataspace is configured and its gateway can't be reached
- **THEN** the overall health is degraded

### Requirement: Bulk deletions
The System screen SHALL list the latest bulk deletions, newest first, each with who, when, each type's deleted and confirmed count, the total and the outcome, and SHALL say why the list is empty when the backend gives a reason.

#### Scenario: None yet
- **WHEN** nothing was deleted by type
- **THEN** the list says "No entities were deleted by type."

#### Scenario: Two deletions
- **WHEN** two deletions were made, the older with a count that changed
- **THEN** the newer comes first, and the older names its type as "Sensor: 13 of 12 (changed)"

#### Scenario: No record kept
- **WHEN** the backend says it keeps no record
- **THEN** the list shows its reason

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
