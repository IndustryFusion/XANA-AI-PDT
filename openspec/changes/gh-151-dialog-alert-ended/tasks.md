## 1. Frontend

- [x] 1.1 Pass the ended state of the alert shown to an action dialog opened for it (from the detail, or from the list's menu of that alert), and keep the detail open while that dialog is open. Verified by a unit test: an open *Acknowledge…* dialog of the alert shown with part of a note, a read that finds it closed: the dialog says so, keeps the note read-only, offers only Close, and nothing is sent ("The alert ends while its dialog is open"; fails on main).
- [x] 1.2 On closing that dialog, close the detail and move focus to the alert list. Verified by a unit test ("Focus after the dialog"; fails on main).
- [x] 1.3 Leave bulk dialogs unchanged. Verified by a unit test: a bulk dialog stays usable when the alert shown ends, and the detail closes ("A bulk dialog").
- [x] 1.4 A single action that fails because its alert ended at that moment says so: the dialog reads the alert again on a failure. Verified by a unit test ("An action sent as the alert ends"; fails on main).
- [x] 1.5 An end-to-end test in the browser for the first two scenarios (`e2e/alerts.spec.js`; fails on main).
