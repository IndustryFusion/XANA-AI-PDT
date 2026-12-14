## Decision: the dialog says that the alert ended, and offers only to close

The issue asks for one of two ways.

- **Chosen: the dialog says so.** The ended state reaches the open dialog. The dialog replaces its action button with a notice, "Alert <id> has ended (closed)." or "Alert <id> no longer exists.", and offers only Close. The note stays in view, read-only, so the operator can copy it. Closing the dialog finishes what the read started: the detail closes and focus goes to the list.
- *Alternative: the detail waits until the dialog has closed.* The dialog would stay fully usable and could still send the action to an ended alert, which Alerta refuses or which makes no sense any more (acknowledging a closed alert). The operator would learn it only from a failure. Rejected: it hides the change instead of telling it.

## Focus

The dialog returns focus to its opener, which is gone with the detail. When the dialog closes after the alert ended, focus goes to the alert list, as when the detail closes without a dialog (#145).

## Bulk dialogs

A dialog from the selection bar acts on the checked alerts, which the detail's end doesn't change, so it keeps working as today.

No conflict with `architecture.md` or other specs.
