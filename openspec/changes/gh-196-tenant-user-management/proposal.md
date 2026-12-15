# Proposal

Issue: #196

## Why

Every operator account of a XANA installation is created by hand in the platform's Keycloak today, by someone with the
Keycloak administrator's password, and the roles XANA checks (`Factory-Admin`, `Factory-Reader`, `kms-admin`) are
assigned there, one client at a time. A factory needs one person of its own, a **tenant superuser**, who creates its
operators in the XANA UI and gives them exactly the rights XANA knows, without access to Keycloak's administration.

## What Changes

- **A tenant superuser.** The realm role `Tenant-Admin` (setting `TENANT_ADMIN_ROLE`) may manage the users of the
  platform's realm in XANA. The tenant is the realm: one realm is one factory. The role gives no right on the
  factory's data by itself. The platform's user `tenant-admin` has it from the start, with a one-time password; XANA
  never assigns it.
- **Three assignable roles, and nothing else.** The UI offers bundles, and the backend refuses anything outside them:
  - *Factory-Admin*: `Factory-Admin` on the platform's client (`KEYCLOAK_CLIENT_ID`, `scorpio`) and on the
    knowledge-base client (`KEYCLOAK_FUSEKI_CLIENT_ID`, `fuseki`);
  - *Factory-Reader*: `Factory-Reader` on both clients;
  - *KMS deployer*: the realm role `kms-admin` (`KMS_ADMIN_ROLE`).
- **User management routes** under `/api/users`: list and search users with paging, create a user with a one-time
  temporary password that must be changed at first sign-in, change a user's roles, disable and enable, reset the
  password, and delete after confirmation. Every route has a role class of its own, *superuser*: **the request's own operator**
  holds `Tenant-Admin`, checked before the route runs and before anything is asked of Keycloak. Users with
  `Tenant-Admin`, users with a role of `realm-management` (such as the installer's realm user), each of these also
  through a group, and the caller, known by the `sub` of their token, are read-only; service accounts are not listed.
- **A dedicated Keycloak client for it.** The backend calls Keycloak's admin API as the service account of the
  confidential client `xana-user-admin` (`KEYCLOAK_USER_ADMIN_CLIENT_ID`, `KEYCLOAK_USER_ADMIN_CLIENT_SECRET`), which
  holds only `realm-management` `manage-users`, as the platform's security review settled. It can't read the realm's
  roles or clients, so XANA finds a role among those Keycloak lists as still assignable to the user (realm roles, and
  client roles through the admin console's search), and creates a new user before it looks up its roles. Without the
  client, user management is shown as not configured.
- **The first password at the first sign-in.** Operators sign in on the identity provider's own page
  (`gh-36-operator-sessions`, authorization code flow), which runs the required action `UPDATE_PASSWORD` itself: a user with
  a temporary password is asked for a new one there and then lands signed in in XANA. The dialog that hands over a
  temporary password says that the user sets a new password at their first sign-in. XANA never handles the user's new
  password.
- **A record.** Every change and every refusal of a superuser's change is recorded as in #166, with every role granted and removed: a log line
  `user_admin {json}` always, and a row in the memory database where there is one, never with a password or token; the
  latest 50 are shown. Whoever isn't a superuser is refused before that, which the audit log records as any request.
- **A Users area** in the UI, offered in the navigation to a `Tenant-Admin` only.
- **Chart and local environment.** The chart passes the new settings and reads the client's secret from the
  platform's Secret `keycloak-client-secret-xana-user-admin`. The local realm gets the roles, the `fuseki` client
  roles, the `xana-user-admin` client and a tenant superuser for tests.
- **Documentation**: how the first `Tenant-Admin` exists, how a `Tenant-Admin` assigns the three roles in XANA, and
  how to assign them in Keycloak by hand.

## Capabilities

### New Capabilities
- `backend/user-admin-api`: the user management routes, who may use them, the role bundles, the lifecycle of a user,
  the guards and the record.
- `operator-ui/user-management`: the Users area: the list, creating a user and handing over its temporary password,
  changing roles, disabling, resetting and deleting, and the record.

### Modified Capabilities
- `backend/authentication`: ADDED **Right to manage users** (the session status says whether the operator is a
  `Tenant-Admin`); MODIFIED **Each route's role** (the class *superuser*) and **Reads change nothing** (the Users
  area's reads are of that class).
- `backend/service-runtime`: ADDED **User management settings** (set together, kept secret).
- `operator-ui/app-shell`: MODIFIED **Main navigation** (a Users entry for a `Tenant-Admin`).
- `deployment/kubernetes`: ADDED **User management in the chart**.
- `backend/local-environment`: ADDED **Local realm for user management**.

## Impact

- **Depends on** the change `gh-36-operator-sessions` (each request is resolved to its own operator's session, and every
  `/api` call checks that operator) and on the platform change `gh-1414-keycloak-xana-user-management` (IndustryFusion/DigitalTwin#1415) (the realm roles
  `Tenant-Admin` and `kms-admin`, the `xana-user-admin` client and its Secret, on new and on running platforms).
  Without `gh-36-operator-sessions` the check "the caller is a `Tenant-Admin`" would only say that some `Tenant-Admin`
  signed in to the backend.
- **Backend:** `backend/app/api/operator.py` (the class), `backend/app/api/users.py` (new), `backend/app/users/` (new: the admin client, the bundles, the record),
  `backend/app/config.py` (settings), `backend/app/auth.py` (the right in the session status),
  `backend/migrations/012_user_management_record.sql` (new), `backend/keycloak/realm-iff.json`, `backend/compose.yaml`,
  `backend/.env.example`, `backend/README.md`.
- **Frontend:** `frontend/src/features/users/` (new), the navigation in `frontend/src/app/`,
  `frontend/src/data/`
  (interface, backend and mock sources).
- **Helm:** `helm/environment/default.yaml`, the chart's ConfigMap, Secret and checks, `helm/envs/iff-cluster.sh`,
  `helm/README.md`.
- **No new runtime dependency**: the admin API is called with the HTTP client the backend already uses.
- **Affected sections of architecture.md:**
  - the table of UI areas (a Users row) and the main navigation;
  - the table of endpoints (a `/api/users/*` row);
  - the memory database's schema (`user_admin_actions`);
  - the **Sign-in** paragraph (the superuser role and the admin client);
  - the **Sign-in** paragraph also: the first password is set at the first sign-in, on the identity provider's page;
  - the configuration listing (`TENANT_ADMIN_ROLE`, `KEYCLOAK_FUSEKI_CLIENT_ID`, `KEYCLOAK_USER_ADMIN_CLIENT_*`).

## Out of Scope

- Several tenants in one realm (groups, Keycloak organisations) and per-user factory claims.
- Creating, changing or removing a `Tenant-Admin` in XANA; that stays with the installer.
- Invitations by e-mail (the platform has no mail server configured); self-service registration and password
  recovery.
- Changing a password in XANA, the first one included: the identity provider's sign-in page does it.
- `Factory-Writer` and roles of other clients (Alerta, the fusion backend, MQTT).
- Creating the roles and the `xana-user-admin` client in Keycloak: the DigitalTwin change does that.
- Keycloak's own admin events; per-operator sessions themselves (`gh-36-operator-sessions`).
