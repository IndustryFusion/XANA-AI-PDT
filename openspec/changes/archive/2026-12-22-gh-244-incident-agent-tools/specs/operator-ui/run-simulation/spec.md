## ADDED Requirements

### Requirement: Entity data in the demo
On the mock data source, a run's related entities SHALL be the seeded entities one relationship away from its machine, in either direction. Entity data SHALL be previewed, confirmed and refused as on the backend, with the tier `minimal` and the access of the mock's policies; once confirmed, a data step naming the entities and a file message SHALL come before the message, which names them; another act with `entities` SHALL be refused as `invalid`.

#### Scenario: Data in the demo
- **WHEN** in a demo run the operator attaches the machine to an inform and confirms it
- **THEN** the outbox shows "Data sent" naming the machine, and the inform says "With the data of 1 entity"

#### Scenario: Outside the demo's tier
- **WHEN** in a demo run the operator attaches a linked entity
- **THEN** it is refused, saying that the data-sharing tier minimal doesn't include it, and nothing is sent

#### Scenario: Another act
- **WHEN** a demo escalate names entities
- **THEN** it is refused as `invalid`
