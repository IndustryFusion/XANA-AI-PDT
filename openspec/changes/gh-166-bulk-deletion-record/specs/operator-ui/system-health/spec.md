## ADDED Requirements

### Requirement: Bulk deletions
The System screen SHALL list the latest bulk deletions, newest first, each with who, when, each type's deleted and confirmed count, the total and the outcome, and SHALL say why the list is empty when the backend gives a reason.

#### Scenario: None yet
- **WHEN** nothing was deleted by type
- **THEN** the list says "No entities were deleted by type."

#### Scenario: Two deletions
- **WHEN** two deletions were made, the older with a count that changed
- **THEN** the newer comes first, and the older names its type as "Sensor: 13 of 12 (changed)"

#### Scenario: No record kept
- **WHEN** the backend says it keeps no record
- **THEN** the list shows its reason
