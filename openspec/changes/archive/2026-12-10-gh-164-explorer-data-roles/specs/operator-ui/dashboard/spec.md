## ADDED Requirements

### Requirement: Access beside the health
The System health tile SHALL list, below the checks, each access the signed-in operator lacks or has a problem with, such as "No read access (role missing)", with its status, without changing the overall health shown.

#### Scenario: No read role
- **WHEN** the operator has no read role and every dependency is up
- **THEN** the tile shows "Overall: ok" and "No read access (role missing)"
