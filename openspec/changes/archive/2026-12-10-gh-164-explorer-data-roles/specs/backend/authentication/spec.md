## ADDED Requirements

### Requirement: Rights on the factory's data
The session status SHALL say whether the signed-in operator may read the factory's data (Factory-Admin or Factory-Reader) and change it (Factory-Admin), from the roles on the platform's client and in the realm, as the context broker checks them, and SHALL name the roles that may. Without a signed-in operator it SHALL say neither.

#### Scenario: Reader
- **WHEN** the operator has Factory-Reader on the platform's client or in the realm
- **THEN** the status says they may read and may not change the data

#### Scenario: Administrator
- **WHEN** the operator has Factory-Admin on the platform's client or in the realm
- **THEN** the status says they may read and change the data

#### Scenario: No platform role
- **WHEN** the operator has only other roles, Factory-Writer or a role on another client
- **THEN** the status says they may neither read nor change the data
