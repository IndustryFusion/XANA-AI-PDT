## ADDED Requirements

### Requirement: Changes need the write role
With sign-in on, the backend SHALL refuse a change to the factory's data -- editing, adding or deleting attributes, deleting an entity, deleting by type and importing -- from an operator without the write role, as unauthorized (403), naming the role, without asking the context broker. Reading SHALL need no write role.

#### Scenario: Reader changes
- **WHEN** an operator without Factory-Admin edits, adds, deletes, deletes by type or imports
- **THEN** the answer is 403 "Only an operator with Factory-Admin on client <client> can change the factory's data." and nothing reaches the broker

#### Scenario: Without sign-in
- **WHEN** sign-in is off
- **THEN** changes reach the broker, which decides
