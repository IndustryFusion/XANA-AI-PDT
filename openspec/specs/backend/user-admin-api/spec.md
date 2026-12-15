# backend/user-admin-api Specification

## Purpose
Backend routes with which a tenant superuser manages the users of the platform's realm: who they are, which of the
roles XANA knows they hold, their first password and their access, with every change and refusal on record.

## Requirements

### Requirement: User management routes
The backend SHALL offer under `/api/users` the users (`GET /api/users`), creating one (`POST /api/users`), its roles (`PUT /api/users/{id}/roles`), disabling and enabling it (`POST /api/users/{id}/disable`, `/enable`), a new temporary password (`POST /api/users/{id}/reset-password`), deleting it (`DELETE /api/users/{id}`) and the record (`GET /api/users/actions`).

#### Scenario: The routes
- **WHEN** a tenant superuser calls each route for a user that may be managed
- **THEN** each answers with the result described in this capability

### Requirement: Only a tenant superuser
Every user management route, its reads included, SHALL have the role class superuser: the operator of the request itself holds the realm role named by `TENANT_ADMIN_ROLE` (default `Tenant-Admin`). Without a session it SHALL answer 401; a signed-in operator without the role SHALL be refused as `unauthorized` with status 403, naming the role, and SHALL stay signed in. In both cases the identity provider SHALL NOT be asked anything.

#### Scenario: Not signed in
- **WHEN** a request to `GET /api/users` has no session of its own
- **THEN** it answers 401, and no request reaches the identity provider

#### Scenario: Factory-Admin only
- **WHEN** an operator with `Factory-Admin` but not `Tenant-Admin` posts a new user
- **THEN** it is refused as `unauthorized` with status 403 saying "Only an operator with the realm role Tenant-Admin can do this.", no request reaches the identity provider, the audit log names the operator and the route, the record of user management doesn't, and the operator's session goes on

#### Scenario: Another browser's superuser
- **WHEN** a tenant superuser is signed in in one browser, and a request without that browser's session posts a new user
- **THEN** it answers 401, and no user is created

#### Scenario: Superuser
- **WHEN** an operator with `Tenant-Admin` calls `GET /api/users`
- **THEN** the users are listed

### Requirement: Off when not configured
User management SHALL be on only when sign-in is on and both `KEYCLOAK_USER_ADMIN_CLIENT_ID` and `KEYCLOAK_USER_ADMIN_CLIENT_SECRET` are set. When it is off, `GET /api/users` SHALL answer `configured: false` with the reason, and every other route SHALL refuse as `conflict`.

#### Scenario: No admin client
- **WHEN** a tenant superuser calls `GET /api/users` on a backend without the admin client's settings
- **THEN** it answers `configured: false` saying that the user management client is not set up, and a `POST /api/users` is refused as `conflict`

#### Scenario: Sign-in off
- **WHEN** sign-in is off
- **THEN** `GET /api/users` answers `configured: false` saying that sign-in is off

### Requirement: Assignable roles
The backend SHALL offer exactly three role sets and SHALL assign no other role: *Factory-Admin* (client role `Factory-Admin` on the platform's client and on the knowledge-base client), *Factory-Reader* (`Factory-Reader` on both) and *KMS deployer* (the realm role named by `KMS_ADMIN_ROLE`). `GET /api/users` SHALL list them with the roles each consists of.

#### Scenario: The list of role sets
- **WHEN** a tenant superuser calls `GET /api/users`
- **THEN** the answer names the three role sets, Factory-Admin as `Factory-Admin` on clients `scorpio` and `fuseki`, Factory-Reader likewise, KMS deployer as realm role `kms-admin`

#### Scenario: A role outside the sets
- **WHEN** a request asks to assign `Factory-Writer`, `Tenant-Admin`, `realm-admin` or any other name
- **THEN** it is refused as `invalid` naming the unknown role set, nothing is changed, and the refusal is recorded

#### Scenario: A role missing in the realm
- **WHEN** the realm has no realm role `kms-admin` and an existing user is to get *KMS deployer*
- **THEN** it is refused as `conflict` saying that the realm lacks that role, and the user's roles are unchanged

#### Scenario: Only the sets' roles are mapped
- **WHEN** the identity provider would map any role, and any request of the routes is made
- **THEN** every role mapping the backend sends names a role of the three sets, and no other

### Requirement: Roles found with manage-users alone
The backend SHALL find a role it assigns among the roles the identity provider lists as still assignable to that user: a realm role by name, a client role by client ID and name. It SHALL NOT read the realm's roles or clients. A role not listed SHALL count as held when the user's role mappings show it, and as missing in the realm otherwise.

#### Scenario: Only manage-users
- **WHEN** the admin client holds only `realm-management` `manage-users` and a tenant superuser gives a user *Factory-Admin* and *KMS deployer*
- **THEN** the user holds `Factory-Admin` on both clients and `kms-admin`, and no request reads the realm's roles or clients

#### Scenario: Partly held
- **WHEN** a user holds `Factory-Admin` on `scorpio` and is given *Factory-Admin*
- **THEN** only `Factory-Admin` on `fuseki` is mapped, and nothing is refused

### Requirement: Role sets held
For each listed user the backend SHALL say, per role set, whether the user holds all of its roles by their own mappings, some of them (partial, naming the missing ones), or none. Roles outside the sets SHALL be neither listed nor changed.

#### Scenario: Partial
- **WHEN** a user holds `Factory-Admin` on `scorpio` but not on `fuseki`
- **THEN** *Factory-Admin* is partial, naming `Factory-Admin` on `fuseki` as missing

#### Scenario: Other roles kept
- **WHEN** a user with `Factory-Writer` gets *Factory-Reader*
- **THEN** the user holds both role sets' roles and still holds `Factory-Writer`

### Requirement: Roles held through a group
For each role set the backend SHALL name apart (`inherited`) those of its roles the user has only through a group, one of its parents or another role, since XANA can't take them away. When roles not chosen still reach the user that way after a change of roles, the change SHALL stand, and its answer and its record SHALL name them. When that can't be read after the change, both SHALL say so.

#### Scenario: Listed as such
- **WHEN** a user holds no role directly and their group holds `Factory-Admin` on `scorpio` and `fuseki`
- **THEN** the user's *Factory-Admin* is none by their own mappings, and names both roles as inherited

#### Scenario: A group still gives the role
- **WHEN** a user holds *Factory-Reader* directly, their group holds `Factory-Reader` on `scorpio`, and the user's role sets are set to none
- **THEN** their own roles are removed, and the answer and the record say that a group or another role still gives `Factory-Reader` on `scorpio`

#### Scenario: Chosen anyway
- **WHEN** a user whose group gives *Factory-Reader* is given *Factory-Reader*
- **THEN** the user holds it directly too, and the answer holds no notice

#### Scenario: Not readable after the change
- **WHEN** the identity provider fails right after the roles were changed
- **THEN** the change stands, and the answer says that it could not be checked whether a group still gives a role

### Requirement: List and search users
`GET /api/users` SHALL list the realm's users with paging, at most 100 per page, optionally filtered by a search text over username, names and e-mail, each with id, username, names, e-mail, whether enabled, whether a password change is pending, whether it is a tenant superuser, whether XANA may change it (`readOnly`), and its role sets. Service accounts SHALL NOT be listed.

#### Scenario: Paging
- **WHEN** the realm has 130 users and the first page of 100 is asked for
- **THEN** 100 users are listed and the answer says that more follow

#### Scenario: Search
- **WHEN** the search text is `smith`
- **THEN** only users whose username, name or e-mail contains `smith` are listed

#### Scenario: Service accounts
- **WHEN** the realm has the service account of a client
- **THEN** it is not listed, and any route naming its id answers `not_found`

#### Scenario: The total without service accounts
- **WHEN** the realm has 4 users and 3 service accounts whose names match the search, and the first page of 3 is asked for
- **THEN** 3 users are listed, the total is 4, and the answer says that more follow

### Requirement: Create a user
`POST /api/users` SHALL create an enabled user with a username, first name, last name, e-mail, a temporary password to change at the first sign-in, and then the chosen role sets, looked up for the new user. All four fields SHALL be required. A taken username or e-mail SHALL be refused as `conflict`, an empty or invalid field as `invalid`, naming it. When a role is missing or refused, the user SHALL be deleted again.

#### Scenario: Created
- **WHEN** a tenant superuser creates `anna` with *Factory-Reader*
- **THEN** `anna` exists, is enabled, holds `Factory-Reader` on `scorpio` and `fuseki`, and must set a new password at her first sign-in

#### Scenario: A field missing
- **WHEN** a user is created without a last name
- **THEN** it is refused as `invalid` naming the last name, and no request reaches the identity provider

#### Scenario: Taken
- **WHEN** a user `anna` exists and another `anna` is created
- **THEN** it is refused as `conflict` saying that the username is taken, and nothing is changed

#### Scenario: Roles fail after the user was made
- **WHEN** the identity provider creates the user but refuses a role
- **THEN** the user is deleted again, the request fails naming the role set, and the record says `failed`

#### Scenario: A role missing at creation
- **WHEN** the realm has no realm role `kms-admin` and a user is created with *KMS deployer*
- **THEN** the user is deleted again, the request is refused as `conflict` saying that the realm lacks that role, and the record says `failed`

### Requirement: The temporary password
The backend SHALL generate each temporary password itself, at least 16 characters from a cryptographically secure source, and SHALL give it only once, in the answer to the request that created or reset it. That answer SHALL carry `Cache-Control: no-store`. The password SHALL NOT be logged, stored or recorded, and the user SHALL have to set a new password at the next sign-in, on the identity provider's sign-in page.

#### Scenario: Handed over once
- **WHEN** a user is created
- **THEN** the answer holds the temporary password and says `Cache-Control: no-store`, and no later answer, log line or record contains it

#### Scenario: First sign-in
- **WHEN** the new user signs in to XANA with the temporary password, on the identity provider's sign-in page
- **THEN** the identity provider asks for a new password before XANA opens, and with it the user lands signed in in XANA

### Requirement: Change a user's roles
`PUT /api/users/{id}/roles` SHALL make the user hold exactly the chosen role sets: it SHALL add the roles of chosen sets the user lacks, remove the roles of sets not chosen, and change nothing else.

#### Scenario: From reader to admin
- **WHEN** a user with *Factory-Reader* is set to *Factory-Admin* and *KMS deployer*
- **THEN** the user holds `Factory-Admin` on both clients and `kms-admin`, and no longer `Factory-Reader`

#### Scenario: No roles
- **WHEN** a user's role sets are set to none
- **THEN** the user holds none of the three sets' roles by their own mappings, and stays enabled; what a group still gives is named as *Roles held through a group* requires

### Requirement: Disable and enable a user
`POST /api/users/{id}/disable` SHALL disable the user, so that it can no longer sign in, keeping its roles; `POST /api/users/{id}/enable` SHALL enable it again.

#### Scenario: Disabled
- **WHEN** a tenant superuser disables `anna`
- **THEN** `anna` cannot sign in, and is listed as disabled with her role sets

#### Scenario: Enabled again
- **WHEN** `anna` is enabled again
- **THEN** she can sign in with her password

### Requirement: Reset a user's password
`POST /api/users/{id}/reset-password` SHALL give the user a new temporary password that must be changed at the next sign-in, and SHALL answer with it once.

#### Scenario: Reset
- **WHEN** a tenant superuser resets `anna`'s password
- **THEN** her old password no longer works, the answer holds the new temporary one, and she must set her own at the next sign-in

### Requirement: When access ends
Disabling, resetting and deleting a user SHALL end their XANA sessions at once, their open streams included, and their sessions at the identity provider. A removed role SHALL take effect in XANA within one access-token lifetime. When the identity provider doesn't end the sessions after a disable or a reset, the change SHALL stand, and the answer and the record SHALL say so.

#### Scenario: An open session
- **WHEN** `anna` has XANA open with live updates in her browser, and a tenant superuser disables her, resets her password or deletes her
- **THEN** her live updates end at once, her browser's next request answers 401, and the superuser's session goes on

#### Scenario: A removed role
- **WHEN** `anna` has XANA open and loses her only role set
- **THEN** her session goes on until its next token, at most one access-token lifetime later, and from then on she is refused with 403

#### Scenario: The sessions can't be ended
- **WHEN** the identity provider disables `anna` but fails to end her sessions
- **THEN** she is disabled, her XANA sessions have ended, the request succeeds, and the answer and the record say that her sessions at the identity provider could not be ended

### Requirement: Delete a user
`DELETE /api/users/{id}` SHALL delete the user only when the request confirms its username; otherwise it SHALL refuse as `invalid` and delete nothing.

#### Scenario: Confirmed
- **WHEN** a tenant superuser deletes `anna`, confirming `anna`
- **THEN** `anna` no longer exists

#### Scenario: Not confirmed
- **WHEN** the confirmation is missing or names another user
- **THEN** it is refused as `invalid`, and `anna` still exists

### Requirement: Users XANA does not change
These users SHALL be listed as `readOnly` and SHALL NOT be changed, disabled, reset or deleted, refused as `conflict` and recorded: a holder of the tenant superuser role; a holder of a role of the client `realm-management`; both also through a group or one of its parents; and the calling operator, known by the `sub` of their token. A caller whose token has no `sub` SHALL be refused every change.

#### Scenario: Oneself
- **WHEN** a tenant superuser disables their own account, the one their token's `sub` names
- **THEN** it is refused as `conflict` saying that tenant superusers are managed by the installer, and the account is unchanged

#### Scenario: Another superuser
- **WHEN** a tenant superuser removes the roles of another user who holds `Tenant-Admin`
- **THEN** it is refused as `conflict`, and the other user is unchanged

#### Scenario: A realm administrator
- **WHEN** a tenant superuser resets the password of a user who holds `realm-management` `view-users`, such as the installer's realm user
- **THEN** it is refused as `conflict` saying that the installer manages that user, the user is unchanged, and the list marks the user `readOnly`

#### Scenario: A realm administrator through a group
- **WHEN** a user holds no role directly, is a member of a group whose parent group holds `realm-management` `view-users`, and a tenant superuser changes the user in any way
- **THEN** it is refused as `conflict` saying that the installer manages that user, the user is unchanged, and the list marks the user `readOnly`

#### Scenario: No subject in the token
- **WHEN** a tenant superuser whose token carries no `sub` changes a user's roles
- **THEN** it is refused as `conflict` saying that the sign-in token doesn't name the operator, and nothing is changed

### Requirement: The identity provider's answers
When the identity provider cannot be reached, the request SHALL be refused as `unavailable`; when it refuses the admin client, as `unavailable` saying that the user management client lacks a right; an unknown user id as `not_found`. Answers SHALL NOT repeat the identity provider's own error text, and SHALL NOT hold any token.

#### Scenario: Provider down
- **WHEN** the identity provider cannot be reached
- **THEN** the request is refused as `unavailable` and nothing is recorded as succeeded

#### Scenario: Missing right
- **WHEN** the admin client lacks `manage-users` and a user is created
- **THEN** it is refused as `unavailable` saying that the user management client may not do this, and the record says `failed`

### Requirement: The record of user management
Every change and every refusal of a tenant superuser's change SHALL be recorded with who (the operator's id and username), when, whom (id and username), the action, the role sets before and after, every role granted and removed, the outcome and a failure's message, never with a password or token: as a log line `user_admin {json}`, and as a row in the memory database where there is one. A change SHALL never wait for its record.

#### Scenario: Recorded
- **WHEN** a tenant superuser gives `anna` *KMS deployer*
- **THEN** the record names the superuser, `anna`, `roles`, the role sets before and after, `realm role kms-admin` as granted and `succeeded`

#### Scenario: A grant that fails half way
- **WHEN** a role change maps `Factory-Admin` on `scorpio` and is then refused for `fuseki`
- **THEN** the record says `failed` and names `Factory-Admin on scorpio` as granted

#### Scenario: The record can't be stored
- **WHEN** the memory database refuses the row
- **THEN** the change still succeeds, and the log line is the record

### Requirement: Listing the record
`GET /api/users/actions` SHALL list the latest 50 entries of the record, newest first, for a tenant superuser only, and SHALL say why there are none when it can't read them or there is no memory database.

#### Scenario: Latest first
- **WHEN** three changes were made
- **THEN** they are listed newest first

#### Scenario: No memory database
- **WHEN** there is no memory database
- **THEN** the list is empty and says that user management is only written to the log
