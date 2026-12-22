## ADDED Requirements

### Requirement: Related entities in any direction
Wherever related entities are read from the context broker (observe, the support request, a grant, the incident agent), they SHALL be the entities the machine's relationships point to and the entities whose relationships point to the machine, through any relationship: `partOf` and `measures` asked for first, then, while fewer than wanted are found, the broker's entities read in ID order, 1000 a page, at most 20,000.

#### Scenario: Any relationship
- **WHEN** a laser cutter points to an air filter with `hasFilter`, and another entity doesn't point to it
- **THEN** the filter's related entities are the laser cutter only

#### Scenario: Every page, within a bound
- **WHEN** the entity pointing to the machine is on a later page
- **THEN** it is found; when it lies beyond the bound of entities read, it isn't
