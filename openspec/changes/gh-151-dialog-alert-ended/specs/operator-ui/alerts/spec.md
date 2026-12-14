## ADDED Requirements

### Requirement: An action dialog whose alert ends
While an action dialog opened for the alert shown is open, a read that finds that alert ended SHALL NOT close the detail under the dialog. The dialog SHALL say that the alert has ended, with its new status or that it no longer exists, and SHALL offer only to close; the note typed so far SHALL stay visible. When the dialog is closed, the detail SHALL close as it would have, and keyboard focus that was in the dialog or the detail SHALL go to the alert list.

#### Scenario: The alert ends while its dialog is open
- **GIVEN** the operator opened *Acknowledge…* from the detail of an open alert and typed part of a note
- **WHEN** a read finds the alert closed
- **THEN** the dialog says that the alert has ended (closed), shows the note, and offers only Close, and no action is sent

#### Scenario: Focus after the dialog
- **WHEN** the operator closes that dialog
- **THEN** the detail closes, the list is shown with the filter kept, and keyboard focus is on the alert list

#### Scenario: A bulk dialog
- **WHEN** the alert shown ends while a bulk action dialog opened from the selection bar is open
- **THEN** that dialog stays usable as before, and the detail closes as when no dialog is open

#### Scenario: An action sent as the alert ends
- **WHEN** the operator sends the action from that dialog at the moment the alert ends, before a read showed it
- **THEN** the action fails, and its failure says that the alert had ended, with its new status, or had been deleted
