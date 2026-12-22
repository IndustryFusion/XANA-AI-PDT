## ADDED Requirements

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
