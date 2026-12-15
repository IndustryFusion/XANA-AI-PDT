## MODIFIED Requirements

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
