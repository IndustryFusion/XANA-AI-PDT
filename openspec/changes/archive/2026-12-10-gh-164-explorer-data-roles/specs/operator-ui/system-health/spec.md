## ADDED Requirements

### Requirement: Your access
The System screen SHALL show, apart from the dependency health, what the signed-in operator may do: each access with its status -- Allowed, No access (role missing) as neutral information, Access problem as a warning, Not signed in, Not checked -- and its detail. The operator's access SHALL never change the overall health shown.

#### Scenario: No read role
- **WHEN** the operator has no read role and the context broker is up
- **THEN** the overall health and the context broker are OK, and reading shows "No access (role missing)" naming the roles

#### Scenario: Access problem
- **WHEN** the broker refuses an operator whose role allows reading
- **THEN** reading shows "Access problem" as a warning, and the overall health is unchanged

#### Scenario: Outage
- **WHEN** the context broker is down
- **THEN** the overall health is degraded, with or without a role

### Requirement: Not configured
A dependency the installation has not set up, such as a dataspace without its settings, SHALL show "Not configured" as neutral information and SHALL not change the overall health; one set up and unreachable SHALL stay degraded.

#### Scenario: No dataspace
- **WHEN** no dataspace is configured
- **THEN** its checks show "Not configured", and the overall health is OK if everything else is

#### Scenario: Configured but down
- **WHEN** the dataspace is configured and its gateway can't be reached
- **THEN** the overall health is degraded
