# operator-ui/user-management Specification

## Purpose
The Users area of the operator UI, where a tenant superuser creates the factory's operators, hands over their first
password, gives them the roles XANA knows and takes access away again, and sees who changed what.

## Requirements

### Requirement: Users area
The UI SHALL have a Users area at `/users` that lists the realm's users with username, name, e-mail, state (enabled, disabled, password change pending) and role sets, with a search field and paging, and marks tenant superusers.

#### Scenario: The list
- **WHEN** a tenant superuser opens the Users area
- **THEN** the users are listed with their role sets, a disabled one marked as disabled, a tenant superuser marked as such

#### Scenario: Search
- **WHEN** the superuser types `smith` into the search field
- **THEN** only matching users are listed

#### Scenario: More than a page
- **WHEN** more users exist than one page holds
- **THEN** the list offers the next page

### Requirement: Only for a tenant superuser
The Users area SHALL show its list and controls only to an operator the session status names a tenant superuser; others opening `/users` SHALL see which role may manage users and nothing else. This is guidance only; the backend decides.

#### Scenario: Without the role
- **WHEN** an operator without `Tenant-Admin` opens `/users`
- **THEN** no user is listed, and it says "Only an operator with the realm role Tenant-Admin can manage users."

### Requirement: Not configured
When the backend says that user management is not configured, the Users area SHALL say why, and offer nothing to change.

#### Scenario: No admin client
- **WHEN** the backend answers that the user management client is not set up
- **THEN** the area says "User management is not configured: the user management client is not set up." and shows no list

### Requirement: Role sets shown as XANA knows them
The UI SHALL show each user's role sets by their names, Factory-Admin, Factory-Reader and KMS deployer, with the roles each consists of on hover or in its description, and SHALL show a partially held set as partial, naming what is missing.

#### Scenario: Partial
- **WHEN** a user holds `Factory-Admin` on `scorpio` but not on `fuseki`
- **THEN** the user's Factory-Admin is shown as partial, saying "missing: Factory-Admin on fuseki"

### Requirement: Roles from a group
The UI SHALL show the roles a user has only through a group or another role apart from the user's own role sets, in the list and in the roles dialog, saying there that they are changed in Keycloak.

#### Scenario: In the list
- **WHEN** a user has Factory-Reader only through a group
- **THEN** the user's Factory-Reader says "through a group or another role" with the roles, and the roles dialog doesn't show it as chosen

### Requirement: A change with a notice
When the backend's answer to a change holds a notice, the UI SHALL show it where the change was made, together with its result.

#### Scenario: A group still gives a role
- **WHEN** the superuser saves no role sets for a user whose group gives Factory-Reader
- **THEN** the dialog says that the role sets are saved and that a group or another role still gives Factory-Reader

#### Scenario: Sessions not ended
- **WHEN** a user is disabled or their password reset, and the identity provider didn't end their sessions
- **THEN** the user's row, or the dialog with the temporary password, says so

### Requirement: Create a user
The UI SHALL offer *New user…* with username, first name, last name and e-mail, all required, and the three role sets to choose from, and after creating it SHALL show the temporary password once, with a way to copy it and the note that the user sets a new password at their first sign-in.

#### Scenario: Created
- **WHEN** the superuser creates `anna` with Factory-Reader
- **THEN** a dialog shows `anna`'s temporary password with *Copy*, says that she sets a new password at her first sign-in, and the list shows `anna` with Factory-Reader and a pending password change

#### Scenario: The password is gone after closing
- **WHEN** the superuser closes that dialog
- **THEN** the password is shown nowhere in the UI anymore

#### Scenario: A field empty
- **WHEN** the e-mail is left empty
- **THEN** the form can't be sent and names the e-mail as required

#### Scenario: Taken
- **WHEN** the username is taken
- **THEN** the form stays open and says that the username is taken

### Requirement: Change a user's roles
The UI SHALL let the superuser choose a user's role sets and save them, showing the result in the list.

#### Scenario: Promote
- **WHEN** the superuser gives `anna` Factory-Admin and KMS deployer instead of Factory-Reader, and saves
- **THEN** the list shows `anna` with Factory-Admin and KMS deployer

### Requirement: Disable, enable, reset and delete
The UI SHALL offer, per user, *Disable*/*Enable*, *Reset password…* showing the new temporary password once with the same note as for a new user, and *Delete…*, which asks the superuser to type the username before it deletes.

#### Scenario: Disable
- **WHEN** the superuser disables `anna`
- **THEN** `anna` is shown as disabled, with her role sets kept

#### Scenario: Delete
- **WHEN** the superuser chooses *Delete…* for `anna` and types `anna`
- **THEN** `anna` is no longer listed; with another name typed, *Delete* stays disabled

#### Scenario: Reset
- **WHEN** the superuser resets `anna`'s password
- **THEN** the new temporary password is shown once with *Copy*, and the note says that she sets a new password at her next sign-in

### Requirement: Tenant superusers can't be changed here
A tenant superuser, the signed-in one included, and any other user the backend lists as `readOnly` SHALL be listed without any control to change, disable, reset or delete, saying that the installer manages them.

#### Scenario: Own row
- **WHEN** the superuser looks at their own row
- **THEN** it has no controls, and says "Tenant superusers are managed by the installer."

#### Scenario: A realm administrator's row
- **WHEN** the list holds a user the backend marks `readOnly` who is not a tenant superuser
- **THEN** that row has no controls, and says "Managed by the installer."

### Requirement: A refusal is shown
When the backend refuses or fails a user management request, the UI SHALL show its message where the request was made, and SHALL keep the list as the backend last gave it.

#### Scenario: Provider down
- **WHEN** the identity provider can't be reached while saving roles
- **THEN** the dialog says so, and the list still shows the roles from before

### Requirement: The record
The Users area SHALL list the latest user management actions, newest first, each with who, when, whom, the action, the role sets before and after and the outcome, and SHALL say why the list is empty when the backend gives a reason.

#### Scenario: None yet
- **WHEN** no user was managed in XANA
- **THEN** the list says "No users were managed in XANA yet."

#### Scenario: A change
- **WHEN** the superuser gave `anna` KMS deployer
- **THEN** the newest entry names the superuser, `anna`, "Roles: Factory-Reader → Factory-Reader, KMS deployer" and Succeeded
