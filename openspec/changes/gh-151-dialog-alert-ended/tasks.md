## 1. Frontend

- [ ] 1.1 Pass the ended state of the alert shown to an action dialog opened for it, and keep the detail open while that dialog is open. Verified by a unit test: an open *Acknowledge…* dialog of the alert shown, a read that finds it closed: the dialog says so and offers only Close ("The alert ends while its dialog is open").
- [ ] 1.2 On closing that dialog, close the detail and move focus to the alert list. Verified by a unit test ("Focus after the dialog").
- [ ] 1.3 Leave bulk dialogs unchanged. Verified by a unit test: a bulk dialog stays usable when the alert shown ends ("A bulk dialog").
- [ ] 1.4 An end-to-end test in the browser for the first two scenarios.
