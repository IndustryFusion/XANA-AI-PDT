## MODIFIED Requirements

### Requirement: Backend data source coverage
The backend data source SHALL serve these operations from the backend:
- listing, starting, reading and streaming runs;
- clarifying, confirming or rejecting a resolution, stopping and archiving;
- the escalation preflight and reopening a run;
- listing, reading and reopening incidents;
- the health report;
- the session: its configuration, sign-in, state and sign-out.

Its results SHALL have the shapes the interface documents.

#### Scenario: Start an incident from the UI
- **WHEN** an operator starts a new incident for a sample machine on the backend data source
- **THEN** the run view shows the observe, hypothesize, validate and decide steps as the backend completes them, followed by the waiting state

#### Scenario: Confirm and find in history
- **WHEN** the operator confirms the resolution and archives the run
- **THEN** the run shows as completed, and then appears in incident history with its full trace

#### Scenario: Escalation not offered yet
- **WHEN** the operator opens the support request dialog of a run on the backend data source, with a backend that has no dataspace
- **THEN** the dialog says that a support request is not possible and gives the backend's reason

#### Scenario: Shapes checked
- **WHEN** the data-interface tests run against the backend data source with a recorded backend
- **THEN** every operation it serves returns the documented shape

### Requirement: The conversation from the backend
The backend data source SHALL serve `sendConversationAct`, `askAgent`, `refreshConversationStatus`, `recordMachineBuilderClose`, `approveDataRequest` and `replyToRecommendation` from the backend, and nothing of runs from the mock. `askAgent` SHALL answer the reply and `showMessages`, `inbox`, `outbox` or null, as the backend gives them.

#### Scenario: Slow answers
- **WHEN** the agent or a send takes longer than other requests may
- **THEN** the source goes on waiting for it

#### Scenario: A free-text request
- **WHEN** a message is a free-text request
- **THEN** grant and deny aren't offered for it

#### Scenario: The agent shows the messages
- **WHEN** the backend's answer to a question holds `show_messages` `outbox`
- **THEN** `askAgent` answers with `showMessages` `outbox`, and the run view opens the outbox
