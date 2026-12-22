# operator-ui/run-view Specification

## Purpose
Shows one diagnostic run as structured, live information (steps, hypotheses, decision) and gives the operator exactly the actions that the run's current state allows.

## Requirements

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

### Requirement: Live step feed
The run view SHALL show the run's agent steps in the order they complete, each as a coloured badge naming its kind, a one-line summary, its time for assistive technology and "Show details", and SHALL add new steps as they arrive. Summaries: observe "Found n entities, m signals", noting partial data; hypothesize "Generated n hypotheses"; validate "n hypotheses survived validation"; decide "Root cause: …" or "Decision pending…".

#### Scenario: Steps stream in
- **WHEN** a run is running
- **THEN** each completed step appears at the end of the feed without a reload, and a progress indication shows that the run is still working

#### Scenario: Unknown step kind
- **WHEN** a step of a kind the UI does not know arrives
- **THEN** it is shown generically with its kind and output instead of being dropped

#### Scenario: Step details
- **WHEN** the operator expands a step
- **THEN** its structured output is shown with labelled fields, after the lists the step has: alerts, chosen documents, passages, removed hypotheses, the documents a decision relied on, or a policy check

#### Scenario: Policy check step
- **WHEN** a policy-check step is shown and the operator expands it
- **THEN** it lists what was sent, under which data-sharing tier, and what was withheld

#### Scenario: Partial data
- **WHEN** an observe step found 4 entities and 6 signals with partial data
- **THEN** its summary reads "Found 4 entities, 6 signals; continuing with partial data"

#### Scenario: No steps yet
- **WHEN** a run has no steps
- **THEN** the feed reads "Diagnostics in progress…" while it runs, and "No diagnostic steps recorded." otherwise

### Requirement: Hypotheses
The run view SHALL show the hypotheses as cards, each with its title, its confidence as a percentage and a bar, both green from 70 %, amber from 40 % and red below, and its evidence. Once validated, the validated hypotheses SHALL replace the unvalidated ones under "Validated hypotheses" and show their validation notes.

#### Scenario: Validated hypotheses
- **WHEN** validation has completed
- **THEN** the validated hypotheses are shown, ordered by confidence, each with confidence, evidence and validation notes

#### Scenario: Colour by confidence
- **WHEN** hypotheses have 84 % and 30 %
- **THEN** the first shows green and a bar at 84, the second red

### Requirement: Decision
Once the agent has decided, the run view SHALL show a decision card with the root cause and the recommended action, highlighted, and the documents it relied on. While the run waits for more information, the card SHALL not be shown.

#### Scenario: Decision available
- **WHEN** the decision step has completed with a root cause and the run waits for confirmation
- **THEN** the decision card shows the root cause and, highlighted, the recommended action

#### Scenario: Asking for more information
- **WHEN** the run is in `awaiting_input` and its decide step holds a root cause
- **THEN** no decision card is shown

### Requirement: State panels
For each waiting state the run view SHALL show one panel, after the diagnostics, with the information that state carries and only the actions valid in it; after an action the view SHALL follow the run to its next state without a reload. Below the threshold the panel SHALL be "Insufficient confidence"; for a proposed resolution, "Did this solve the problem?".

#### Scenario: Clarification needed
- **WHEN** the run is in `awaiting_input`
- **THEN** a panel "Insufficient confidence (48%)" shows the agent's question and lets the operator add context and attach files and choose "Provide more info", "Contact machine builder" or "Close"

#### Scenario: Submit clarification
- **WHEN** the operator chooses "Provide more info" with text or a file
- **THEN** the run returns to running and new steps stream in; without either, the panel says "Describe what you observe or attach a file."

#### Scenario: Confirm resolution
- **WHEN** the run is in `awaiting_confirmation`
- **THEN** a panel "Did this solve the problem?" shows the confidence, the request to carry out the action and report back, the round and the previously rejected resolutions, and offers "Yes — issue resolved" and "No — still not fixed"

#### Scenario: Reject resolution
- **WHEN** the operator chooses "No — still not fixed", says what is still wrong, optionally with files, and chooses "Analyse again"
- **THEN** a new analysis round starts and the rejected resolution is listed under "Previously rejected" in the next panel, which names the round

#### Scenario: Recommendation review
- **WHEN** the run is in `awaiting_recommendation_review`
- **THEN** a panel shows the machine builder's summary and ordered action items and lets the operator answer resolved, still failing, or escalate

#### Scenario: Operator approval
- **WHEN** the run is in `awaiting_operator_approval`
- **THEN** a panel shows what the machine builder requested, what falls within the data-sharing tier and is sent automatically, and what needs approval, and lets the operator approve or decline with an optional note

#### Scenario: Action fails
- **WHEN** an action in a state panel fails
- **THEN** the panel stays, keeps the operator's input and shows the reason

#### Scenario: Confirm with a note
- **WHEN** the operator chooses "Yes — issue resolved", optionally writes what they did, and chooses "Confirm & close incident"
- **THEN** the resolution is confirmed with that note and the run completes

#### Scenario: Nothing written on rejecting
- **WHEN** the operator chooses "Analyse again" without saying what is still wrong
- **THEN** nothing is sent and the panel says "Describe what is still wrong so the agent can analyse again."

#### Scenario: Contact the machine builder after a proposal
- **WHEN** the operator chooses "No — still not fixed" and then "Contact machine builder"
- **THEN** the escalation pre-flight opens; before "No", the panel offers no escalation

#### Scenario: Close without a resolution
- **WHEN** the operator chooses "Close" in "Insufficient confidence" and confirms "Close this incident?"
- **THEN** the run is stopped

### Requirement: Escalation pre-flight
Before sending a support request, the UI SHALL show, in a dialog "Send a support request to the machine builder", who would receive the incident, which data would be sent and under which data-sharing tier, or why a support request is not possible, and ask for confirmation with "Send request". The dialog SHALL say that the request opens a normal conversation and that direct contact is a separate step in it.

#### Scenario: Escalation possible
- **WHEN** the operator chooses "Contact machine builder"
- **THEN** the dialog shows the recipient, the "Data sent with the request" and the tier, and the support request is sent only after "Send request"

#### Scenario: Escalation not possible
- **WHEN** a support request is not possible
- **THEN** the dialog says "A support request is not possible.", explains why, and offers no "Send request"

### Requirement: Run outcomes
The run view SHALL show completed, failed, stopped and closed-by-machine-builder outcomes with their details, and offer reopen and archive where the run allows them.

#### Scenario: Completed
- **WHEN** a run completes
- **THEN** the view shows the final decision and that the incident was logged, and offers to archive

#### Scenario: Failed
- **WHEN** a run fails
- **THEN** the view shows the error and offers to archive, and to reopen when a conversation exists

#### Scenario: Closed by machine builder
- **WHEN** the run is in `mb_closed`
- **THEN** the view shows the close outcome and reason and offers reopen (unless the outcome is not reopenable) and archive

### Requirement: Stop, reopen and archive
The operator SHALL be able to stop an open run, reopen a stopped or closed run that has a conversation, and archive a finished run, each after confirmation.

#### Scenario: Stop a run
- **WHEN** the operator stops a run and confirms
- **THEN** the run becomes stopped and the view shows the stopped outcome

#### Scenario: Reopen
- **WHEN** the operator reopens a stopped run that has a machine-builder conversation
- **THEN** the run returns to `awaiting_machine_builder` and the conversation continues

#### Scenario: Archive
- **WHEN** the operator archives a finished run
- **THEN** it disappears from the active list and is available in the incident history

### Requirement: Live connection resilience
The run view SHALL recover the run's current state after a lost connection without a reload.

#### Scenario: Connection drops while waiting
- **WHEN** the live connection drops while the run waits for an external party
- **THEN** the view indicates reconnection and, once recovered, shows the run's current state including anything that changed meanwhile

### Requirement: Alerts in the observe step
The run view SHALL show, in the details of an observe step, the alerts it found, with severity, resource and text, and link each to its alert.

#### Scenario: Alert shown
- **WHEN** an observe step holds an alert and the operator expands the step
- **THEN** the step shows it, and it opens the alert's detail

#### Scenario: Source unavailable
- **WHEN** the alert source was unavailable
- **THEN** the step's sources say so

### Requirement: What retrieval found
A retrieval step SHALL be labelled "Documents (RAG)" when it searched for the issue and "Document evidence" when it searched for the hypotheses. Its summary SHALL say how many passages it found in how many documents, or, when it found none or the documents were unavailable, why. Its details SHALL show its best three passages with document, place and the start of the text.

#### Scenario: Found
- **WHEN** retrieve_manuals found four passages in two documents
- **THEN** the step reads "4 passages from 2 documents for the issue", and its details show three passages, each with its document and page

#### Scenario: Unavailable
- **WHEN** the documents were unavailable during retrieve_manuals
- **THEN** the step shows the reason the workflow gave, and no passages

#### Scenario: No documents
- **WHEN** the realm has no documents
- **THEN** the step says that no documents are uploaded for this realm

### Requirement: Documents a decision relied on
When a decision names documents, the details of its step SHALL read "Based on the documents (RAG):" followed by each document with its place, once each, and the decision card SHALL list them under "From the documents (RAG)". A decision that names none SHALL show neither.

#### Scenario: Named
- **WHEN** the decision names page 19 of `press.pdf`
- **THEN** the decide step's details and the decision card show "press.pdf, p. 19"

#### Scenario: None named
- **WHEN** the decision names no document
- **THEN** neither the step nor the decision card mentions documents

### Requirement: The operator's input comes last
The panel the operator answers SHALL follow the steps, the hypotheses and the decision. While the run is in `awaiting_input`, `awaiting_confirmation`, `awaiting_operator_approval` or `awaiting_recommendation_review`, the header SHALL offer "Your input is needed", which scrolls to the panel and moves the focus to it.

#### Scenario: Jump to the panel
- **WHEN** a run waits for confirmation and the page is scrolled to the top
- **THEN** the panel is below the decision, and "Your input is needed" brings it into view and focuses it

#### Scenario: Nothing to answer
- **WHEN** a run waits for the machine builder
- **THEN** the header offers no "Your input is needed"

### Requirement: Why documents were chosen
The details of a retrieve_manuals step SHALL list each document it searched with why: "matches the machine", "helps with the issue", "the only document" or "all searched", followed by the reason the workflow gave.

#### Scenario: Chosen documents
- **WHEN** retrieve_manuals chose `press.pdf` for the machine and `oil.pdf` for the issue
- **THEN** its details list both, each with its criterion and reason

### Requirement: Removed hypotheses
The details of a validate step that removed hypotheses SHALL read "Removed below 0.20:" followed by each one's title, verdict and confidence.

#### Scenario: One removed
- **WHEN** validation removed "Loose coupling" as refuted with 10 %
- **THEN** the step's details read "Removed below 0.20: Loose coupling (refuted, 10%)"

### Requirement: The support request in the run
The run view SHALL name the sending to the machine builder a support request: the step's label SHALL be "Support request" with the summary "Support request ESC-… sent to <recipient>", and the panel while waiting for the machine builder SHALL say "Support request ESC-… sent."

#### Scenario: After sending
- **WHEN** the operator has sent a support request
- **THEN** the step feed shows a "Support request" step with its reference and recipient, and the waiting panel says "Support request ESC-… sent."

### Requirement: Whose data the support request sends
In the support request dialog, the item of related entities under "Data sent with the request" SHALL list the IDs of the entities whose data would go, or say "No entity is linked to this machine, so the file would be empty."; when the backend names none, nothing SHALL be added.

#### Scenario: Linked entities
- **WHEN** the dialog opens for a run whose machine has linked entities and related entities would be sent
- **THEN** their IDs are listed under that item

#### Scenario: Not known
- **WHEN** the preflight names no entities for the item
- **THEN** the item shows its label only
