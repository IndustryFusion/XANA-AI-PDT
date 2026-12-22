## ADDED Requirements

### Requirement: The stub keeps the access decided
The dataspace stub SHALL keep the access the backend approves or denies for a capability and report it in the machine builder's access until the backend resets it, `on-request` before any decision for related entities and history.

#### Scenario: Approved, then reset
- **WHEN** the backend approves `twin:adjacents` for the machine builder, and later resets it
- **THEN** the access reads `approved` after the approval, and `on-request` again after the reset
