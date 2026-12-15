## ADDED Requirements

### Requirement: Right to manage users
The session status SHALL say whether the signed-in operator may manage users, which needs the realm role named by `TENANT_ADMIN_ROLE` (default `Tenant-Admin`), and SHALL name that role. The role SHALL give no right on the factory's data by itself. Without a signed-in operator it SHALL say no.

#### Scenario: Tenant superuser
- **WHEN** the operator holds the realm role `Tenant-Admin`
- **THEN** the status says they may manage users, and names the realm role `Tenant-Admin`

#### Scenario: The role on a client
- **WHEN** the operator holds a client role named `Tenant-Admin` but not the realm role
- **THEN** the status says they may not manage users

#### Scenario: No data rights from it
- **WHEN** the operator holds only `Tenant-Admin`
- **THEN** the status says they may manage users, and may neither read nor change the factory's data

## MODIFIED Requirements

### Requirement: Each route's role
With sign-in on, every route under `/api` and every WebSocket SHALL have one declared class: open, session, read (Factory-Admin or Factory-Reader), write (Factory-Admin), admin (Factory-Admin on the platform's client), the KMS area's roles or superuser (the realm role of `TENANT_ADMIN_ROLE`). A signed-in operator without the class's role SHALL be refused as `unauthorized` with 403, naming the roles that may, before the route does anything.

#### Scenario: A route without a class
- **WHEN** a route under `/api` or `/ws` is added without a class
- **THEN** the route-table test fails

#### Scenario: Missing role
- **WHEN** a signed-in operator without the role of a route's class calls it
- **THEN** it is answered 403 `unauthorized`, naming the roles that may, nothing is read or changed, and the operator stays signed in

#### Scenario: Sign-in off
- **WHEN** sign-in is off
- **THEN** no route checks a role, as before

### Requirement: Reads change nothing
A GET or HEAD request SHALL NOT change the platform, a third party or XANA's own records, except that reading the KMS area records the outcome of a deployer Job that has already ended. Every GET and HEAD route SHALL be of the class open, session or read, those of the Users area of the class superuser.

#### Scenario: A GET declared as a change
- **WHEN** a GET or HEAD route is declared with the class write, admin or KMS, or outside the Users area with superuser
- **THEN** the route-table test fails

#### Scenario: The ended Job
- **WHEN** the KMS area is read twice after a deployer Job ended
- **THEN** the Job's outcome is recorded once, the same whoever reads, and nothing reaches the platform
