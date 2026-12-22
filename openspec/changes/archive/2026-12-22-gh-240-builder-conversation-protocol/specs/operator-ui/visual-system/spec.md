## ADDED Requirements

### Requirement: Copying without the Clipboard API
Every copy action of the UI SHALL use the browser's Clipboard API where it works, and otherwise copy through a selected, hidden text field, giving the focus back to where it was, so that copying also works where the Clipboard API is missing, as on a platform served over plain HTTP. When neither works, the copy SHALL count as failed.

#### Scenario: With the Clipboard API
- **WHEN** the operator copies a value and the Clipboard API works
- **THEN** the value is written with it

#### Scenario: Plain HTTP
- **WHEN** the Clipboard API is missing and the operator copies a peer's ID
- **THEN** the ID is on the clipboard, the notice says it was copied, no hidden field is left in the page, and the focus is where it was

#### Scenario: Neither works
- **WHEN** neither the Clipboard API nor the copy through a selection works
- **THEN** the copy counts as failed, and the copy actions of the Dataspace page and the messages dialog say "Could not copy to the clipboard."
