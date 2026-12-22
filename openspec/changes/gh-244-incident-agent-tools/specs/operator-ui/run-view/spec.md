## ADDED Requirements

### Requirement: Whose data the support request sends
In the support request dialog, the item of related entities under "Data sent with the request" SHALL list the IDs of the entities whose data would go, or say "No entity is linked to this machine, so the file would be empty."; when the backend names none, nothing SHALL be added.

#### Scenario: Linked entities
- **WHEN** the dialog opens for a run whose machine has linked entities and related entities would be sent
- **THEN** their IDs are listed under that item

#### Scenario: Not known
- **WHEN** the preflight names no entities for the item
- **THEN** the item shows its label only
