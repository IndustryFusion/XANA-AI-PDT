# operator-ui/visual-system Specification

## Purpose
Keeps the operator UI consistent, readable and accessible across all areas: themes, status presentation, keyboard operation, layout and the standard loading, empty and error states.

## Requirements

### Requirement: Dark and light themes
The UI SHALL offer a dark and a light theme and the system preference, SHALL be dark until the operator chooses, and SHALL keep the operator's choice, "system" included.

#### Scenario: System preference
- **WHEN** the operator has chosen "system"
- **THEN** the UI uses the theme matching the system colour-scheme preference, also after a reload

#### Scenario: Operator choice persists
- **WHEN** the operator chooses a theme
- **THEN** the UI switches immediately and keeps the choice after a reload

#### Scenario: No choice yet
- **WHEN** the operator has not chosen a theme
- **THEN** the UI is dark, whatever the system preference

### Requirement: Readable status
Every status the UI shows (run states, severities, connection and health states) SHALL be identified by a text label, not by colour alone.

#### Scenario: Status without colour
- **WHEN** a status badge is rendered
- **THEN** it contains a text label that names the status, and the label is exposed to assistive technology

### Requirement: Contrast
Text and essential graphics SHALL meet a contrast ratio of at least 4.5:1 for normal text and 3:1 for large text and graphics in both themes.

#### Scenario: Automated contrast check
- **WHEN** the accessibility checks run on each area in both themes
- **THEN** no contrast violations are reported

### Requirement: Keyboard operation
All interactive elements SHALL be reachable and operable by keyboard, in a logical order, with a visible focus indicator.

#### Scenario: Keyboard-only navigation
- **WHEN** the operator uses only the keyboard
- **THEN** they can sign in, move between all areas and operate every control, and the focused element is always visible

#### Scenario: Dialogs
- **WHEN** a dialog opens
- **THEN** focus moves into it, stays within it until it closes, Escape closes it unless an action is in progress, and focus returns to the control that opened it

### Requirement: Standard data states
Every view that shows data SHALL have a loading state, an empty state that says what is missing, and an error state that says what failed and offers a retry.

#### Scenario: Retry after error
- **WHEN** a view is in its error state and the operator chooses retry
- **THEN** the view loads again and shows the data if the area has recovered

### Requirement: Layout widths
The UI SHALL be designed for desktop screens and remain usable at narrower widths, switching multi-column layouts to a single column below 900 pixels.

#### Scenario: Narrow window
- **WHEN** the window is narrower than 900 pixels
- **THEN** multi-column areas show one column and no content is cut off horizontally

### Requirement: Structured presentation
The UI SHALL present agent output as structured elements (steps, hypotheses with confidence, decisions, actions) rather than as a chat transcript; free text SHALL appear only in conversations with the machine builder.

#### Scenario: Agent output outside conversations
- **WHEN** agent output is displayed outside the machine-builder conversation
- **THEN** it appears in typed elements with labelled fields, not as unstructured text messages

### Requirement: Compact scale
The UI SHALL use a base text size of 14 pixels, 13 pixels for dense rows such as attribute lines, 12 pixels for meta information, and a standard control height of 32 pixels, in every area and both themes. Text SHALL still scale with the browser's font-size setting.

#### Scenario: Base size
- **WHEN** any area is shown with the browser's default font size
- **THEN** body text is 14 pixels and standard inputs, selects and buttons are 32 pixels high

#### Scenario: Browser text size
- **WHEN** the operator raises the browser's default font size
- **THEN** text and controls grow with it and no content is cut off

#### Scenario: Contrast kept
- **WHEN** the accessibility checks run on each area in both themes at the compact scale
- **THEN** no contrast or target-size violations are reported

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
