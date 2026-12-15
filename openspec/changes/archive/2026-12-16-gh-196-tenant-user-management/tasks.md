# Tasks

Prerequisites: the change `gh-36-operator-sessions` is implemented (each request has its own operator), and the DigitalTwin
change `keycloak-xana-user-management` provides the roles and the `xana-user-admin` client on the platform.

## 1. Settings and the superuser's right

- [x] 1.1 Add `KEYCLOAK_USER_ADMIN_CLIENT_ID`, `KEYCLOAK_USER_ADMIN_CLIENT_SECRET`, `TENANT_ADMIN_ROLE` and `KEYCLOAK_FUSEKI_CLIENT_ID` to `backend/app/config.py` with the pair checks, and to `backend/.env.example`. Verify with `test_config.py` cases for every scenario of *User management settings*, including that `Settings` never prints the secret.
- [x] 1.2 Add the right to manage users to the session status (realm role only) (design 2). Verify with `test_auth.py` cases for every scenario of *Right to manage users*.

## 2. Keycloak admin client

- [x] 2.1 Add the admin client (`backend/app/users/keycloak_admin.py`): client-credentials token kept in memory until 30 s before expiry, users list/count/search, create, update, reset-password, logout, delete, role lookups by name and role mappings, with the error mapping of design 9. Verify with unit tests against an `httpx.MockTransport` Keycloak covering each call, token reuse and refresh, each mapped error, and that no log line or exception text holds the token or Keycloak's body.
- [x] 2.2 Add the role sets (design 4): resolution by name, held / partial / none, and the add/remove plan for a change that leaves other roles alone. Verify with unit tests for *Assignable roles* and *Role sets held*, including a missing `kms-admin` and a user with `Factory-Writer`.

## 3. User management routes

- [x] 3.1 Add `/api/users` with the guards of design 6 in their order, using the request's own operator from `gh-36-operator-sessions`. Verify with route tests for every scenario of *Only a tenant superuser* and *Off when not configured*, asserting that the mock Keycloak receives no request on a refusal.
- [x] 3.2 List and search with paging, hiding service accounts. Verify with route tests for *List and search users* (130 users, search, a service account).
- [x] 3.3 Create with a generated temporary password, `UPDATE_PASSWORD` and the role sets, deleting the user again when a later step fails. Verify with route tests for *Create a user* and *The temporary password* (length, alphabet, only in the creation answer; a log capture at DEBUG holds no password).
- [x] 3.4 Change roles, disable (ending sessions), enable, reset (ending sessions) and delete with the typed confirmation. Verify with route tests for *Change a user's roles*, *Disable and enable a user*, *Reset a user's password* and *Delete a user*.
- [x] 3.5 Refuse every change to a tenant superuser and to oneself. Verify with route tests for *Tenant superusers are read-only*.
- [x] 3.6 Add security route tests, written before 3.1 to 3.5: (a) granting a role outside the allowlist (`Factory-Writer`, `Tenant-Admin`, `realm-admin`, `manage-users`, an unknown name, a role of another client) is refused by the backend with the mock Keycloak set to accept every role mapping, as `xana-user-admin`'s `manage-users` would, and the mock receives no role-mapping request; (b) every `/api/users` route and method, read and change alike, refuses a caller without `Tenant-Admin` (no session, Factory-Admin, Factory-Reader, kms-admin, `Tenant-Admin` only as a client role) before any request to the mock; (c) a Tenant-Admin can't be created (a creation naming `Tenant-Admin`) or changed, disabled, reset or deleted through the API, the caller included. Verify that the tests fail before the guards and pass after them, and that a parametrised list of routes fails the test when a new route is added without being listed.
- [x] 3.7 Map the identity provider's failures. Verify with route tests for *The identity provider's answers*.

## 4. The record

- [x] 4.1 Add `UserAdminLog` and migration `012_user_management_record.sql`, write a record for every change and refusal, and list the latest 50 at `GET /api/users/actions` (design 7). Verify with unit tests for *The record of user management* and *Listing the record*, against a database (as `test_deletions_real.py`), and `test_migrate.py` for the new migration.

## 5. Operator UI

- [x] 5.1 Add `listUsers`, `createUser`, `setUserRoles`, `disableUser`, `enableUser`, `resetUserPassword`, `deleteUser` and `listUserActions` to the data interface, the backend source and the mock source (in-memory users), with the backend fixtures and `frontend/docs/data-interface.md`. Verify with the interface and shape tests.
- [x] 5.2 Add the Users entry to the navigation for a tenant superuser. Verify with component tests for every scenario of the modified *Main navigation*.
- [x] 5.3 Add the Users area (`frontend/src/features/users/`): list, search, paging, role sets with partial ones, the not-configured and no-role states, tenant superusers without controls. Verify with component tests for *Users area*, *Only for a tenant superuser*, *Not configured*, *Role sets shown as XANA knows them* and *Tenant superusers can't be changed here*.
- [x] 5.4 Add *New user…* with the one-time password dialog and *Copy*, role changes, *Disable*/*Enable*, *Reset password…*, *Delete…* with the typed username, the refusals and the record list. Verify with component tests for *Create a user*, *Change a user's roles*, *Disable, enable, reset and delete*, *A refusal is shown* and *The record*, and an accessibility check of the dialogs (axe, as `accessibility.spec.js`).

## 6. Local environment, chart and documents

- [x] 6.1 Extend `backend/keycloak/realm-iff.json`: realm roles `Tenant-Admin` and `kms-admin`, the `fuseki` client with `Factory-Admin` and `Factory-Reader`, the `xana-user-admin` development client whose service account holds only `realm-management` `manage-users`, a tenant superuser test user; document the settings in `backend/README.md`. Verify with the scenarios of *Local realm for user management* by starting compose with `--profile auth` and inspecting the service account's roles.
- [x] 6.2 Pass the settings in the chart, add the `secretLookups` entry for `keycloak-client-secret-xana-user-admin`, the render check, the `envs/iff-cluster.sh` export, and the keys in `default.yaml`. Verify with the chart's render tests for every scenario of *User management in the chart* and the committed-secret check.
- [x] 6.3 Document in `helm/README.md` and `backend/README.md`: how the first `Tenant-Admin` exists (the platform's user `tenant-admin`), how a `Tenant-Admin` assigns Factory-Admin, Factory-Reader and KMS deployer in XANA, which Keycloak roles each set consists of and how to assign them by hand in Keycloak, how a new user sets the first password at the first sign-in, on the identity provider's sign-in page, and how to rotate the `xana-user-admin` secret. Verify by following the documented steps on the local environment.
- [x] 6.4 Update `architecture.md`: the Users row in the UI areas and the navigation, the `/api/users/*` endpoint row, the `user_admin_actions` table, the superuser role, the admin client and the first password at the first sign-in under **Sign-in**, and the configuration listing. Verify by reading them against the delta specs.

## 7. End to end and checks

- [x] 7.1 Add `frontend/e2e/backend/users.spec.js` (run with `XANA_E2E_SIGNIN=1` against the local Keycloak): the tenant superuser creates a user with Factory-Reader, the new user signs in with the temporary password on Keycloak's page, sets a new password there and lands signed in in XANA, its token carries `Factory-Reader` on `scorpio` and `fuseki`, the superuser gives it KMS deployer, disables it (sign-in refused), enables, resets it (the old password refused, a new one set at the next sign-in) and deletes it, and a Factory-Admin without `Tenant-Admin` sees no Users entry and gets 403/`unauthorized` from `/api/users` and stays signed in. Verify that it passes locally.
- [ ] 7.2 Verify on a platform deployment: the installer's realm user as `Tenant-Admin` creates a user with each role set, the user reads data (Factory-Reader), changes it (Factory-Admin) and deploys a KMS package (KMS deployer), and the existing test users `xana-role-admin` and `xana-role-reader` are untouched.
- [x] 7.3 Run the linters, the backend and frontend tests and the production build, and measure the coverage of the changed code. Verify that all pass and the coverage is above 80 %.

## 9. The first password at the first sign-in (design 10)

- [x] 9.2 Creating a user and resetting a password answer `{user, temporaryPassword}` (a reset also its `notice`) without an account page; verify with route tests for *The temporary password*
- [x] 9.3 The password dialog says that the user sets a new password at their first sign-in, without a link; verify with component tests for *Create a user* and *Disable, enable, reset and delete*, written first, and the shape tests
- [x] 9.5 `frontend/e2e/backend/users.spec.js`: the new user's first sign-in on Keycloak's page sets a new password there and lands in XANA; verify locally against the compose `auth` profile where possible
- [x] 9.6 `openspec validate gh-196-tenant-user-management --strict` passes

## 10. The user management client holds only `manage-users` (the platform's security review)

- [x] 10.1 Find the roles to add among those the user may be given: realm roles through `GET /users/{id}/role-mappings/realm/available`, client roles through `GET /ui-ext/available-roles/users/{id}?first=0&max=100&search=<role>` by client ID and role name, mapped to the entry's client id; a role not listed is held when the user's mappings show it, else missing in the realm; never read the realm's roles or clients. Verify with unit tests against a fake Keycloak that refuses `GET /roles` and `GET /clients` with 403, for *Roles found with manage-users alone* and *Assignable roles*
- [x] 10.2 Create the user first, then look up and map its roles set by set; a missing or refused role deletes the user again. Verify with route tests for *Create a user* (*A role missing at creation*, *Roles fail after the user was made*)
- [x] 10.3 Refuse to change a holder of a direct `realm-management` role, and every change by a caller whose token has no `sub`; list both kinds of protected users as `readOnly`, and the UI shows them without controls. Verify with security tests for *Users XANA does not change* and a component test for *A realm administrator's row*
- [x] 10.4 Check once more, just before a mapping is sent, that each role belongs to a set. Verify with a unit test that maps a role outside the sets directly and sees no request sent
- [x] 10.5 Record every role granted and removed (`roles_granted`, `roles_removed` in `user_admin_actions` and the log line, `rolesGranted`/`rolesRemoved` in the record list). Verify with route tests for *The record of user management* (*A grant that fails half way*)
- [x] 10.6 The local realm's `xana-user-admin` holds only `manage-users`; README, helm README, `architecture.md`, `.env.example` and `frontend/docs/data-interface.md` say so. Verify by review against the delta specs
- [x] 10.7 Verify on a platform deployment whose `xana-user-admin` holds only `manage-users`: create a user with each role set, change and remove them, and see the installer's realm user and the caller refused
- [x] 10.8 `openspec validate gh-196-tenant-user-management --strict` passes
- [x] 10.9 The list's pages and `total` leave out service accounts: read the matching users 100 at a time, at most 100 pages, without `GET /users/count`. Verify with route tests for *List and search users* (*The total without service accounts*, a scan that stops early says more follow)

## 11. On the merged operator sessions

- [x] 11.1 The role class *superuser* in `backend/app/api/operator.py`, on every route of the area; the area's own check goes. Verify with the route-table test, and with route tests that each role but `Tenant-Admin` (a client role of that name included) is refused 403 before anything reaches the identity provider, on every route.
- [x] 11.2 A refusal by the class is in the audit log and not in the area's record. Verify with a route test for *Factory-Admin only*.
- [x] 11.3 Refuse administrators and superusers who are it through a group: effective client roles from `GET /ui-ext/effective-roles/users/{id}`. Verify with route tests for *A realm administrator through a group* on every change, and against a real Keycloak with a subgroup.
- [x] 11.4 Migration `012` completes a table without the columns for granted and removed roles. Verify with a database test that starts from such a table.
- [x] 11.5 CI runs `frontend/e2e/backend/users.spec.js` with sign-in on against the real Keycloak, in the step of the sign-in tests. Verify in its log that no test of it is skipped.
- [x] 11.6 Report the result of every scenario of the delta specs in the pull request, with the test that shows it.

## 12. From the security review of the proposal

- [x] 12.1 Roles held only through a group or another role: `inherited` per role set in the list, a notice in the answer and the record when a change leaves such a role, read again after the change. Verify with route tests for *Roles held through a group* and component tests for *Roles from a group* and *A change with a notice*.
- [x] 12.2 Disable, reset and delete end the user's XANA sessions at once, streams included. Verify with a route test on an open session with live updates, for each of the three, and in a browser against a real Keycloak; a removed role with a route test over a token refresh, for *When access ends*.
- [x] 12.3 A provider that doesn't end the sessions: the change stands, the answer and the record say so. Verify with route tests for disable and reset.
- [x] 12.4 `Cache-Control: no-store` on the answers with a temporary password. Verify with a route test for create and reset.

## Workflow follow-up

- Archive the change after its pull request is merged.
