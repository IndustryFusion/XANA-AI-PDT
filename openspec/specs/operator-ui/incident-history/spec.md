# operator-ui/incident-history Specification

## Purpose
Gives operators access to past incidents (what happened, what was decided, what was exchanged with the machine builder and how the agent reasoned) and lets them reopen an incident.

## Requirements

### Requirement: Incident list
The Incident history area SHALL list past incidents newest first with machine, issue, outcome and date, searchable by text and filterable by machine, outcome and date range.

#### Scenario: Browse history
- **WHEN** the operator opens the Incident history area
- **THEN** past incidents are listed newest first with machine, issue, outcome label and date

#### Scenario: Filter by machine from an entity reference
- **WHEN** the operator chooses "show incident history" on an entity reference
- **THEN** the list shows only that machine's incidents and names the active filter with a way to clear it

#### Scenario: No matches
- **WHEN** no incident matches the search and filters
- **THEN** an empty state says so and offers to clear the filters

### Requirement: Incident detail
Selecting an incident SHALL show its issue, root cause, decision, resolution, machine-builder reference, conversation transcript and full agent trace, and update the URL to that incident.

#### Scenario: Open detail
- **WHEN** the operator selects an incident
- **THEN** the detail shows issue, root cause, decision, resolution, machine-builder reference when escalated, and the URL identifies the incident

#### Scenario: Agent trace
- **WHEN** the operator expands a trace step
- **THEN** the step's inputs and outputs are shown as labelled, structured fields

#### Scenario: Not escalated
- **WHEN** the incident was never escalated
- **THEN** no conversation section is shown and the detail says the incident was resolved without the machine builder

### Requirement: Reopen from history
The operator SHALL be able to reopen a past incident, which starts a new run in the Active incidents area.

#### Scenario: Reopen an incident
- **WHEN** the operator reopens a past incident and confirms
- **THEN** a new run starts, the Active incidents area opens with that run selected, and its conversation continues when one existed

### Requirement: Machine builder per incident
Each past incident in the list SHALL name its machine's builder as the registry knows it. The list SHALL look up the builders of all its machines in one request, whatever the filters, and SHALL show no builder before its first answer, when it fails, or for a machine the registry knows no builder of.

#### Scenario: Builder known
- **WHEN** the registry names the builder of a listed incident's machine
- **THEN** the incident's row names that builder

#### Scenario: Builder unknown
- **WHEN** the registry knows no builder for a listed incident's machine, or can't be reached
- **THEN** the row shows no machine builder, and the list works as before

#### Scenario: Recovery
- **WHEN** the registry could not be reached, and answers when the list is opened again
- **THEN** the rows name the builders it knows

#### Scenario: One lookup
- **WHEN** the list shows several incidents
- **THEN** the builders of their machines are looked up in one request

#### Scenario: Filters changed
- **WHEN** the operator changes a filter of the list
- **THEN** the rows keep their builders, and the registry is not asked again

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

### Requirement: Messages of a past incident
The detail of an escalated incident SHALL show the bar "Messages with <machine builder>" with "Inbox", "Outbox" and "History", which open the incident's messages as in a run, with the support request first among the sent ones. It SHALL count no new messages.

#### Scenario: The sent messages of a past incident
- **WHEN** the operator opens an escalated incident and chooses "Outbox"
- **THEN** a dialog lists the support request and the operator's messages to the machine builder

#### Scenario: Never escalated
- **WHEN** the incident was never escalated
- **THEN** no messages bar is shown
