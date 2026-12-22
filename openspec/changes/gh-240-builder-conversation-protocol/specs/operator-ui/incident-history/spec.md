## MODIFIED Requirements

### Requirement: Long issues in the history
An issue in the list of past incidents SHALL break a long word or IRI anywhere, show at most four lines, and give its whole text as the tooltip. The fields of an incident's detail SHALL break long words, so that they stay inside the detail. A long machine ID in the detail's header SHALL break anywhere inside it.

#### Scenario: An issue with a long IRI
- **WHEN** a past incident's issue holds a long IRI
- **THEN** the issue stays inside its card in the list, with its whole text as the tooltip

#### Scenario: A long value in the detail
- **WHEN** an incident's root cause holds a long IRI
- **THEN** the detail shows it broken inside the detail, without sideways scrolling

#### Scenario: A long machine ID in the detail
- **WHEN** a past incident's machine ID is a long URN, at a width of 1500, 1000 or 480 pixels
- **THEN** the machine ID stays inside the detail's header and doesn't run under a badge

## ADDED Requirements

### Requirement: Messages of a past incident
The detail of an escalated incident SHALL show the bar "Messages with <machine builder>" with "Inbox", "Outbox" and "History", which open the incident's messages as in a run, with the support request first among the sent ones. It SHALL count no new messages.

#### Scenario: The sent messages of a past incident
- **WHEN** the operator opens an escalated incident and chooses "Outbox"
- **THEN** a dialog lists the support request and the operator's messages to the machine builder

#### Scenario: Never escalated
- **WHEN** the incident was never escalated
- **THEN** no messages bar is shown
