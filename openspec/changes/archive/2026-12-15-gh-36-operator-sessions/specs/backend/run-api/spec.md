## MODIFIED Requirements

### Requirement: Stable error kinds
Every refused request SHALL carry an error kind (`not_found`, `conflict`, `invalid`, `unavailable`, `unauthorized`, `forbidden`) and a readable message, with a matching HTTP status. `unavailable` answers 503 for the backend's own state, and 502 for a service behind the backend that cannot be used. `unauthorized` answers 401 without a valid session, and 403 when a signed-in operator lacks the role the request needs. `forbidden` answers 403.

#### Scenario: Error shape
- **WHEN** any request is refused
- **THEN** the response holds the kind and the message, and the HTTP status is 404, 409, 422, 503 or 401 respectively, or 502 for a service behind the backend, or 403 for a signed-in operator without the needed role or for `forbidden`

#### Scenario: A role is missing, the session is not
- **WHEN** a signed-in operator without the KMS deployer's role asks to deploy a package
- **THEN** it is refused as `unauthorized` with status 403, naming the role, and the operator stays signed in
