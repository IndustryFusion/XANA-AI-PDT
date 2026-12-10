## ADDED Requirements

### Requirement: KMS packages from the backend and the mock
The data interface SHALL have a `kms` area (state, upload, remove a package, start an action, an action's progress), served by the
backend's `/api/kms` routes and by the mock, whose development controls turn the role on and off and make a target
busy or an action fail.

#### Scenario: Shapes
- **WHEN** the data-interface tests run the `kms` area on the mock and on a recorded backend
- **THEN** every operation returns the documented shape

#### Scenario: Mock without the role
- **WHEN** the role is turned off in the development controls
- **THEN** the mock refuses upload and actions as `unauthorized`
