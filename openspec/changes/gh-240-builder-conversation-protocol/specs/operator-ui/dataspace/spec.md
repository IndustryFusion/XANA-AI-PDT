## ADDED Requirements

### Requirement: Copy a peer's name or ID
A peer's card in the list and the selected peer's heading SHALL open a menu "Actions for <peer>" with "Copy name" and "Copy ID" on a right click, Shift+F10 or the menu key. The selected peer's heading SHALL show its participant ID below its name as text that can be selected.

#### Scenario: Copy the ID from the card
- **WHEN** the operator right-clicks a peer's card and chooses "Copy ID"
- **THEN** the peer's participant ID is on the clipboard, and a notice says "Copied the participant ID"

#### Scenario: Copy the name from the heading
- **WHEN** the operator selects a peer, right-clicks its heading and chooses "Copy name"
- **THEN** the peer's name is on the clipboard

#### Scenario: Select the ID
- **WHEN** the operator double-clicks the selected peer's ID below its name
- **THEN** the whole ID is selected
