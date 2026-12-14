Issue: #151

# Proposal

## Why

Since #145, an alert's detail closes when its alert ends while it is shown. If an action dialog for that alert is open at that moment, for example *Acknowledge…* opened from the detail with a note half typed, the detail closes under the dialog:

- The dialog stays open and still acts on the alert that has just ended. Submitting sends the action, and Alerta may refuse it (acknowledging a closed alert), reported as a failure the operator didn't expect.
- When the dialog closes, it returns focus to the button that opened it, which went with the detail, so keyboard focus falls to the page instead of to the alert list.

## What Changes

- While an action dialog opened for the alert shown is open, a read that finds the alert ended doesn't close the detail under it. Instead the dialog says that the alert has ended, with its new status (or that it was deleted), and offers only to close. The note typed so far stays visible, so nothing is lost silently.
- When that dialog is closed, the detail closes as it would have, and keyboard focus goes to the alert list when it was in the dialog or the detail.
- A bulk action dialog opened from the selection bar is not affected: it acts on the selection, not on the alert shown.

## Capabilities

### Modified Capabilities
- `operator-ui/alerts`: a new requirement on an action dialog whose alert ends while it is open.

## Out of Scope

- Alerts that end while a bulk action runs (reported per alert, as today).
- The data explorer's dialogs.

## Impact

`architecture.md`: none of its sections is affected. Code: the alerts feature of the frontend (`Alerts.jsx`, `AlertDetail.jsx`, `AlertActionDialog.jsx`).
