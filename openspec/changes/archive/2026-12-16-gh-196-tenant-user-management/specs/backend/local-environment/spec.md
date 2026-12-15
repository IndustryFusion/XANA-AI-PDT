## ADDED Requirements

### Requirement: Local realm for user management
The local identity provider's realm SHALL hold the realm roles `Tenant-Admin` and `kms-admin`, the client roles `Factory-Admin` and `Factory-Reader` on `scorpio` and on `fuseki`, a confidential development client `xana-user-admin` whose service account holds only `realm-management` `manage-users`, as on the platform, and a test user who is a tenant superuser.

#### Scenario: Managing users locally
- **WHEN** a contributor starts the local environment with the authentication profile and the documented user management settings, and signs in as the tenant superuser test user
- **THEN** the Users area lists the realm's users, and a user created there can sign in after setting a new password

#### Scenario: No more rights than needed
- **WHEN** the realm's `xana-user-admin` service account is inspected
- **THEN** it holds exactly `manage-users` of `realm-management`, and not `view-realm`, `view-clients` or `realm-admin`
