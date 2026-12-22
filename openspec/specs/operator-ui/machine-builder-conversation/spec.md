# operator-ui/machine-builder-conversation Specification

## Purpose
Supports the structured exchange between the factory operator and the machine builder after an incident is escalated through the dataspace, while keeping data sharing visible and under the operator's control.

## Requirements

### Requirement: Conversation view after escalation
Once a run is escalated, the run view SHALL offer two views as tabs, "AI Diagnostics" and "Incident Agent", the latter holding the conversation with the machine builder, and SHALL switch to the conversation when escalation starts. The unread count SHALL be the machine builder's messages this browser hasn't shown, kept per conversation across reloads; showing the conversation or the messages dialog SHALL mark them as read.

#### Scenario: Escalation opens the conversation
- **WHEN** a run is escalated
- **THEN** the "Incident Agent" tab with the conversation is shown, and the "AI Diagnostics" tab remains available

#### Scenario: Unread messages
- **WHEN** the machine builder sends a message while the "AI Diagnostics" tab is shown
- **THEN** the "Incident Agent" tab shows the number of unread messages

#### Scenario: Read stays read
- **WHEN** the operator has read a new message in the messages dialog and reloads the run
- **THEN** the message is no longer counted as new

### Requirement: Message thread
The conversation SHALL show agent, operator and machine-builder messages in time order with sender, time, kind of act, and for messages sent by the operator their delivery status. It SHALL begin with the support request: the issue, its reference, the recipient, the tier and the data sent with it.

#### Scenario: Thread with delivery status
- **WHEN** the conversation is shown
- **THEN** every message shows its sender, time and act, and every outgoing message shows whether it is pending, delivered or failed

#### Scenario: Empty thread
- **WHEN** no message has been exchanged after the support request
- **THEN** the thread shows the support request from "You" with the issue, its reference, the recipient, the tier and the data sent, and no empty-thread note

#### Scenario: The support request first
- **WHEN** the conversation has messages and policy checks
- **THEN** the support request comes before them

### Requirement: Structured acts
The operator SHALL be able to send structured acts (inform, request, grant or deny a pending request, request direct contact, end direct contact, close with an outcome, withdraw a request), offered only when valid in the conversation's current state. Withdraw a request SHALL be offered only while the operator has a request without a reply that wasn't withdrawn, and SHALL let the operator choose which.

#### Scenario: Acts depend on state
- **WHEN** the conversation is open
- **THEN** "Inform", "Request", "Request direct contact" and "Close with outcome" are offered, "Withdraw a request" only while the operator has an open request, and grant or deny only while a request is pending

#### Scenario: Withdraw a request
- **WHEN** the operator chooses "Withdraw a request", picks one of their open requests under "Request to withdraw" (the latest is preselected) and sends
- **THEN** a `cancel` naming that request is sent, the run keeps waiting for the machine builder, and "Withdraw a request" is no longer offered when no request is open

#### Scenario: Close with outcome
- **WHEN** the operator closes the conversation and chooses an outcome
- **THEN** the conversation shows it as closed with that outcome and the run becomes stopped

#### Scenario: Direct contact requested by the machine builder
- **WHEN** the machine builder asks for direct contact
- **THEN** the conversation shows this state and does not offer close or end direct contact to the operator; it offers inform, request, and withdraw a request while one is open

#### Scenario: Close as escalated
- **WHEN** direct contact was requested by the operator and the operator closes with outcome escalated
- **THEN** the run is stopped and is not reopenable

### Requirement: Suggested actions
The conversation SHALL show suggested next acts proposed by the incident agent, which the operator can use as a starting point. The latest suggestions SHALL be shown only until the machine builder writes after them.

#### Scenario: Use a suggestion
- **WHEN** the operator chooses a suggested action
- **THEN** the corresponding act is prepared with the suggested text for review before sending

#### Scenario: The machine builder wrote since
- **WHEN** the machine builder sends a message after the agent's latest suggestions
- **THEN** those suggestions are no longer shown

#### Scenario: The operator wrote since
- **WHEN** the operator sends a message after the agent's latest suggestions
- **THEN** the suggestions are still shown

### Requirement: Questions to the incident agent
The operator SHALL be able to ask the incident agent free-text questions about the conversation and see the answers in the thread, marked as agent messages. When the agent's answer says to show the received or sent messages, the messages dialog SHALL open on the inbox or the outbox.

#### Scenario: Ask the agent
- **WHEN** the operator sends a question to the incident agent
- **THEN** the question and the agent's answer appear in the thread, and nothing is sent to the machine builder

#### Scenario: Show what was sent
- **WHEN** the operator asks the incident agent "Show me what we sent" and the agent opens the sent messages
- **THEN** the messages dialog opens with the "Outbox" tab selected

### Requirement: Policy-gated data requests
When the machine builder requests data, the conversation SHALL show whether the request is within the configured data-sharing tier, and every request SHALL wait for the operator's decision.

#### Scenario: Request within the tier
- **WHEN** the machine builder requests data within the tier
- **THEN** the run moves to `awaiting_operator_approval`, the request shows as within the tier, and nothing is sent until the operator approves

#### Scenario: Request beyond the tier
- **WHEN** the machine builder requests data beyond the tier
- **THEN** the run moves to `awaiting_operator_approval` and nothing beyond the tier is sent until the operator approves

### Requirement: Conversation status check
The operator SHALL be able to check whether the machine builder has closed the conversation, and record a close manually when it was communicated outside the application.

#### Scenario: Check status
- **WHEN** the operator checks the conversation status and the machine builder has closed it
- **THEN** the run moves to `mb_closed` with the outcome and reason

#### Scenario: Record a close
- **WHEN** the operator records a close with outcome and reason and confirms
- **THEN** the run moves to `mb_closed` and the thread notes that the close was recorded by the operator

#### Scenario: Outcomes of a recorded close
- **WHEN** the operator opens the form to record the machine builder's close
- **THEN** it offers resolved, withdrawn, rejected, failed, timed out, escalated and superseded

### Requirement: Close outcomes offered
The close form SHALL offer the protocol's outcomes resolved, withdrawn, rejected, failed, timed out and escalated, each with a short explanation, in an open conversation and in one the operator escalated, and SHALL show what happened when an escalated close stops part way. A stored `not_resolved` SHALL be shown as "Failed".

#### Scenario: Outcomes in an open conversation
- **WHEN** the operator chooses to close an open conversation
- **THEN** "Resolved: the issue is fixed", "Withdrawn: we give up or no longer need help", "Rejected: the proposed solution is not accepted", "Failed: the machine builder cannot fix it", "Timed out: no answer in time" and "Escalated: continued elsewhere" are offered

#### Scenario: Close as escalated from open
- **WHEN** the operator closes an open conversation as escalated and confirms
- **THEN** the thread shows the `escalate` and then the `close`, and the run is stopped and not reopenable

#### Scenario: Escalate refused
- **WHEN** the `escalate` of an escalated close is refused or not delivered
- **THEN** the form stays with the reason, and the thread shows the `escalate`'s delivery

#### Scenario: An earlier outcome
- **WHEN** a closed conversation's outcome is `not_resolved`, as earlier versions stored it
- **THEN** its outcome is shown as "Failed"

### Requirement: The builder's current access when approving
The approval panel for a data request SHALL show what the machine builder may access at this factory, read from the gateway when the panel opens and on request.

#### Scenario: Current access
- **WHEN** the operator opens the approval panel, on a real gateway
- **THEN** each capability the builder may access here is shown with its status as the gateway has it at that moment

#### Scenario: Changed meanwhile
- **WHEN** the builder's access changes at the gateway while the panel is open, and the operator refreshes it
- **THEN** the panel shows the new status

#### Scenario: Read fails
- **WHEN** the access can't be read
- **THEN** the panel says so, and approving and denying still work

### Requirement: Messages with the machine builder
An escalated run SHALL show, above its tabs and in every state, a bar "Messages with <machine builder>" with "Inbox" and "Outbox" and their counts, and "History". Each SHALL open a dialog with tabs for the received messages, the sent ones with the support request first, and all of them. The agent's questions and answers SHALL not be listed, and nothing SHALL be sent from the dialog.

#### Scenario: From the diagnostics tab
- **WHEN** the "AI Diagnostics" tab is shown and the operator chooses "Outbox"
- **THEN** the dialog lists the support request and the operator's messages with their delivery status, and the "Inbox" tab lists only the machine builder's messages

#### Scenario: After the run stopped
- **WHEN** the run was stopped and the operator chooses "History"
- **THEN** the dialog lists the support request and every message of both sides

#### Scenario: New messages
- **WHEN** the machine builder's message hasn't been shown in this browser
- **THEN** "Inbox" shows "1 new", the message is marked "New" in the dialog until the dialog closes, and the count goes once it was opened

#### Scenario: Answered
- **WHEN** a message of the machine builder replies to one of the operator's
- **THEN** the operator's message is marked "Answered" in the dialog

#### Scenario: A narrow window
- **WHEN** the window is 480 pixels wide and the dialog is open
- **THEN** the dialog stays inside the window; on a wide window it is wider than 700 pixels

### Requirement: The dataspace's IDs of the messages
The messages dialog SHALL show the conversation's ID and each message's ID as the gateway gave them, for the support request the request's and the data message's, as selectable text with a "Copy" button, so that both sides can compare what was sent. A close the operator recorded SHALL show no ID.

#### Scenario: Copy the conversation ID
- **WHEN** the operator chooses "Copy" beside the conversation ID
- **THEN** the conversation ID is on the clipboard, and a notice says it was copied

#### Scenario: The support request's IDs
- **WHEN** the dialog shows the support request
- **THEN** it shows its "Message ID" and its "Data message ID"; when the step holds no request ID, the one of the run's delivery list is shown

#### Scenario: A recorded close
- **WHEN** the dialog shows a close the operator recorded
- **THEN** no message ID is shown for it

### Requirement: Attaching entity data
For an inform or a request, the composer SHALL say "Sends this text only." and offer "Attach entity data…", which opens "Entity data sent with it": a checkbox for this machine and for each entity linked to it, none chosen, saying that the operator confirms the data before it goes. With one chosen, the button SHALL read "Send with the data"; once sent, the composer SHALL send text only again.

#### Scenario: Attach and send
- **WHEN** the operator writes an inform, chooses "Attach entity data…", checks this machine, chooses "Send with the data" and "Send" in the confirmation
- **THEN** the inform goes with the machine's data, and the composer says "Sends this text only." again

#### Scenario: Nothing chosen first
- **WHEN** the list opens
- **THEN** no checkbox is checked

#### Scenario: Not listed
- **WHEN** the linked entities can't be read
- **THEN** the list says "The linked entities could not be listed." and still offers this machine

#### Scenario: By keyboard
- **WHEN** the operator tabs from the message field
- **THEN** "Attach entity data…" is focused, and then "Send"

### Requirement: Confirming entity data
"Send with the data" SHALL send nothing yet: it SHALL open the dialog "Send this data to <machine builder>?" listing the machine builder, the data and its capability, the tier, the entities and the files. When an approval is needed, it SHALL say the approval holds for this send only and offer "Also allow <machine builder> this data for later requests", unchecked, explaining what keeping it means. "Send" SHALL send with the confirmation; "Cancel" or Escape nothing.

#### Scenario: The dialog
- **WHEN** the operator chooses "Send with the data" and an approval is needed
- **THEN** a dialog named "Send this data to <machine builder>?" lists the machine builder, the entities, `entities.json` and the tier, with the carry-over checkbox unchecked and its explanation

#### Scenario: Send
- **WHEN** the operator checks the carry-over and chooses "Send"
- **THEN** the message goes with the preview's digest and the carry-over, and the composer sends text only again

#### Scenario: Cancel
- **WHEN** the operator chooses "Cancel"
- **THEN** nothing more is sent, and the message and the chosen entities stay in the composer

#### Scenario: Refused
- **WHEN** the tier excludes the data or the machine builder is denied it
- **THEN** no dialog opens and the composer shows the reason

#### Scenario: By keyboard
- **WHEN** the dialog opens from the keyboard
- **THEN** focus is in the dialog, Escape closes it with focus back on "Send with the data", and "Send" works by keyboard

### Requirement: What a suggestion carries
A suggested inform or request SHALL show "With the data of" and the IDs of the entities whose data goes with it, or "Text only, no entity data". Using it SHALL choose those entities in the composer and open their list.

#### Scenario: A suggestion with data
- **WHEN** the incident agent suggests an inform carrying a linked entity and the operator uses it
- **THEN** the suggestion showed "With the data of" and the entity's ID, and the composer shows the list with that entity checked

#### Scenario: A suggestion without data
- **WHEN** the incident agent suggests an inform without entities
- **THEN** it shows "Text only, no entity data"

### Requirement: Data sent in the conversation
Data that went out in the conversation, by a grant or with a message, SHALL show in the thread and in the outbox as "Data sent" from "You", with its decision, what was sent and its files, the entities, its delivery, "Download what was sent" for the copy kept or the reason none was kept, and in the messages dialog its message ID. A message sent with data SHALL say "With the data of N entities, sent just before this message."

#### Scenario: In the outbox
- **WHEN** the operator sent an inform with one entity's data and opens the outbox
- **THEN** it lists "Data sent" naming that entity, and the inform with "With the data of 1 entity"

#### Scenario: Download
- **WHEN** the thread shows data that went out with a kept copy
- **THEN** "Download what was sent" links to that copy's address, and the dialog shows its message ID

#### Scenario: No copy kept
- **WHEN** the thread shows data that went out whose copy was too large to keep
- **THEN** it shows the reason and the files sent, and no "Download what was sent"

### Requirement: Whose data an approval sends
For a request of related entities, the approval panel SHALL list under "Requested" the IDs of the entities whose data would go, read when it opens, or say "No entity is linked to this machine, so the file would be empty."; when they can't be read, it SHALL say "The linked entities could not be listed. You can still decide." and approving and denying SHALL still work.

#### Scenario: Named before deciding
- **WHEN** the machine builder requests related entities
- **THEN** the approval panel lists the IDs of the linked entities, and after approving the thread shows them as sent

#### Scenario: None linked
- **WHEN** no entity is linked to the machine
- **THEN** the panel says that the file would be empty
