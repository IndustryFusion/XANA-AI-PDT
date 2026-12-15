# operator-ui/app-shell Specification

## Purpose
Gives operators one consistent frame around every screen of the operator UI: signing in, moving between areas, seeing who and which factory they act for, and noticing dataspace connection problems.

## Requirements

### Requirement: Sign-in when authentication is enabled
When the data source reports that authentication is enabled and this browser has no valid session, the UI SHALL show a sign-in screen instead of the application, naming the identity provider it signs in to, with one *Sign in* button that takes the browser to the identity provider's sign-in page, carrying the requested screen as `return_to`. The UI SHALL NOT ask for a username or password itself, and SHALL say why the screen is shown when there is a reason.

#### Scenario: No session
- **WHEN** authentication is enabled and no session exists
- **THEN** the sign-in screen is shown with a *Sign in* button, without username or password fields, and without application navigation

#### Scenario: Sign in
- **WHEN** the operator on `/explorer?type=Machine` chooses *Sign in*
- **THEN** the browser goes to `/api/auth/login?return_to=%2Fexplorer%3Ftype%3DMachine`

#### Scenario: Successful sign-in
- **WHEN** the operator has signed in at the identity provider
- **THEN** the application opens on the screen that was requested

#### Scenario: Failed sign-in
- **WHEN** the browser lands on XANA with `signin_error` `denied`, `state`, `unavailable`, `busy` or `failed`
- **THEN** the sign-in screen says, respectively, "The identity provider did not sign you in. Sign in again, or ask your administrator for access.", "The sign-in took too long or was started in another window. Sign in again.", "The identity provider could not be reached. Try again in a moment.", "XANA is at its limit of signed-in sessions. Try again later, or ask your administrator." or "The sign-in could not be completed. Sign in again; if it keeps failing, ask your administrator.", and the `signin_error` is removed from the address

#### Scenario: Authentication disabled
- **WHEN** the data source reports that authentication is disabled
- **THEN** the application opens without a sign-in screen

#### Scenario: Another browser
- **WHEN** an operator is signed in in one browser, and the UI is opened in another browser
- **THEN** the other browser shows the sign-in screen, and nothing of the first operator's session

#### Scenario: Without a backend
- **WHEN** the UI runs on the mock data source with authentication enabled, and the operator chooses *Sign in*
- **THEN** the mock signs the operator in without leaving the UI, as the identity provider would

### Requirement: Session expiry
The UI SHALL re-check the session periodically and return to the sign-in screen when the session is no longer valid, and also as soon as any request of the UI is refused because there is no valid session.

#### Scenario: Session expires while working
- **WHEN** a periodic session check reports that the session is no longer valid
- **THEN** the sign-in screen is shown, and after signing in again the operator returns to the same screen

#### Scenario: A request refused for want of a session
- **WHEN** a request of the UI is answered 401 because the session ended, for example after a backend restart
- **THEN** the sign-in screen is shown at once, and after signing in again the operator returns to the same screen

#### Scenario: A session ended by its limits
- **WHEN** the backend says the session ended after the time without activity, or after the longest time a session may last
- **THEN** the sign-in screen says so, naming the time, for example "Your session ended after 8 hours without activity. Sign in again." or "Your session ended 24 hours after you signed in. Sign in again."

### Requirement: Sign-out
The UI SHALL let the operator sign out from the user menu, which ends the session of this browser only, and then SHALL take the browser to the identity provider's end-session address the backend gave, replacing the current history entry, so that the provider's own session ends too. The UI SHALL keep that address nowhere. Back on XANA, the sign-in screen SHALL say "You signed out.".

#### Scenario: Sign out
- **WHEN** the operator chooses sign-out
- **THEN** the session is ended, the browser goes to the identity provider's end-session address, and back on XANA the sign-in screen says "You signed out."

#### Scenario: The address is not kept
- **WHEN** the operator has signed out and returned to XANA
- **THEN** neither the browser's storage, the UI's state nor its log holds the end-session address or the ID token, and going back in the history doesn't reopen it

#### Scenario: Without an end-session address
- **WHEN** the backend gives no end-session address, as on the mock data source
- **THEN** the sign-in screen is shown at once, saying "You signed out."

#### Scenario: Other browsers stay signed in
- **WHEN** an operator signs out in one browser, while another operator works in a second browser
- **THEN** the second browser stays signed in and keeps working

### Requirement: Main navigation
The header SHALL show the product name and a navigation entry for each area: Dashboard, Active incidents, Data explorer, Alerts, Incident history, Dataspace, Flink and System, and Users for an operator the session status names a tenant superuser, with the current area marked.

#### Scenario: Navigate between areas
- **WHEN** the operator selects a navigation entry
- **THEN** that area is shown and its entry is marked as current, both visually and for assistive technology

#### Scenario: Flink entry
- **WHEN** the operator selects Flink
- **THEN** the Flink area is shown at `/flink`

#### Scenario: Users entry
- **WHEN** a tenant superuser selects Users
- **THEN** the Users area is shown at `/users`

#### Scenario: No Users entry
- **WHEN** the signed-in operator is not a tenant superuser, or sign-in is off
- **THEN** the navigation has no Users entry

### Requirement: Addressable screens
Every area and every selected item (run, incident, entity, alert) SHALL have its own URL, so the view can be bookmarked, shared and reloaded.

#### Scenario: Open by URL
- **WHEN** the operator opens the URL of an area or item directly
- **THEN** that area or item is shown after sign-in if required

#### Scenario: Reload keeps the view
- **WHEN** the operator reloads the page
- **THEN** the same area and selected item are shown again

#### Scenario: Unknown URL
- **WHEN** the operator opens a URL that matches no area
- **THEN** a not-found view is shown with a link to the dashboard

#### Scenario: Browser history
- **WHEN** the operator uses the browser back and forward buttons
- **THEN** the UI moves between the previously visited areas and items

### Requirement: User and factory information
The header SHALL show the signed-in operator and offer a user menu with name, e-mail, and the factory the operator acts for (factory identifier, owner and location when known).

#### Scenario: Show factory details
- **WHEN** the operator opens the user menu
- **THEN** name, e-mail and the available factory details are shown, and missing details are omitted without placeholders that look like data

### Requirement: Dataspace indicator
The header SHALL show the dataspace connection state, and when the dataspace session has expired it SHALL show a reconnect hint that leads to the Dataspace area.

#### Scenario: Connected
- **WHEN** the dataspace connection is valid
- **THEN** the indicator shows a connected state with a text label

#### Scenario: Session expired
- **WHEN** the dataspace session has expired
- **THEN** a reconnect hint is shown, and selecting it opens the Dataspace area

#### Scenario: Not configured
- **WHEN** no dataspace connection is configured
- **THEN** the indicator shows a not-configured state and no reconnect hint

### Requirement: Cross-navigation from entity references
Wherever the UI shows a reference to an entity, it SHALL offer to open the entity in the Data explorer, start a new incident for it, show its active incidents and show its incident history.

#### Scenario: Start an incident from a reference
- **WHEN** the operator chooses to start a new incident from an entity reference
- **THEN** the Active incidents area opens with the new-incident form prefilled with that entity's identifier

#### Scenario: Open an entity from a reference
- **WHEN** the operator chooses to open an entity reference in the Data explorer
- **THEN** the Data explorer URL for that entity is opened

### Requirement: Why the sign-in screen is shown
The sign-in screen SHALL say why the operator sees it when there is a reason: the identity provider did not sign them in, the sign-in ran out or was started elsewhere, the provider could not be reached, XANA is at its limit of sessions, the sign-in failed otherwise, the session ended by a limit, or the operator signed out. An unknown reason SHALL be shown as a failed sign-in, never as the text the address carries.

#### Scenario: An unknown reason
- **WHEN** the browser lands on XANA with `signin_error=<script>alert(1)</script>`
- **THEN** the sign-in screen says "The sign-in could not be completed. Sign in again; if it keeps failing, ask your administrator.", and nothing of the given text

### Requirement: A missing role is not a missing session
When a request of a signed-in operator is refused with 403 for a role they lack, the UI SHALL show the refusal where the request was made, naming the roles that may, and SHALL keep the operator signed in, without the sign-in screen.

#### Scenario: A reader confirms a resolution
- **WHEN** an operator with Factory-Reader only confirms the resolution of a run
- **THEN** the run view says that only Factory-Admin may do this, and the operator stays on the run, signed in

#### Scenario: No role at all
- **WHEN** an operator without a Factory role opens the active runs
- **THEN** the screen says which roles may read them, and does not show the sign-in screen
