## MODIFIED Requirements

### Requirement: Run header
The run view SHALL show a run as one card. Its header line SHALL hold the incident number (`#43`, named "Incident #43") when assigned, the escalation reference once escalated, the machine's ID, the issue on one line, cut with its whole text as the tooltip, and the run status as a text label. Below it SHALL follow the machine's name and entity reference, who started the run, its start time and the run ID. A long machine ID SHALL break anywhere inside the header.

#### Scenario: Header of an escalated run
- **WHEN** an escalated run is shown
- **THEN** the header shows incident number, escalation reference, machine, issue and the status label

#### Scenario: A long issue
- **WHEN** the issue holds a long IRI, at a width of 1280 or 800 pixels
- **THEN** the header's issue stays on one line inside the header, with the whole issue as the tooltip, and the page doesn't scroll sideways

#### Scenario: A long machine ID
- **WHEN** the machine's ID is a long URN, at a width of 1500, 1000 or 480 pixels
- **THEN** the machine ID stays inside the header and doesn't run under the status badge

### Requirement: Escalation pre-flight
Before sending a support request, the UI SHALL show, in a dialog "Send a support request to the machine builder", who would receive the incident, which data would be sent and under which data-sharing tier, or why a support request is not possible, and ask for confirmation with "Send request". The dialog SHALL say that the request opens a normal conversation and that direct contact is a separate step in it.

#### Scenario: Escalation possible
- **WHEN** the operator chooses "Contact machine builder"
- **THEN** the dialog shows the recipient, the "Data sent with the request" and the tier, and the support request is sent only after "Send request"

#### Scenario: Escalation not possible
- **WHEN** a support request is not possible
- **THEN** the dialog says "A support request is not possible.", explains why, and offers no "Send request"

## ADDED Requirements

### Requirement: The support request in the run
The run view SHALL name the sending to the machine builder a support request: the step's label SHALL be "Support request" with the summary "Support request ESC-… sent to <recipient>", and the panel while waiting for the machine builder SHALL say "Support request ESC-… sent."

#### Scenario: After sending
- **WHEN** the operator has sent a support request
- **THEN** the step feed shows a "Support request" step with its reference and recipient, and the waiting panel says "Support request ESC-… sent."
