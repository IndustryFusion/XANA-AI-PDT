## ADDED Requirements

### Requirement: Long machine IDs in the incidents tile
An entry of the active-incidents tile SHALL break a long machine ID anywhere, so that it stays inside the tile and clear of the entry's status badge; when the tile is too narrow for both, the badge SHALL go below the entry's title.

#### Scenario: A long machine ID
- **WHEN** a listed run's machine ID is a long URN, at a width of 1500, 1000 or 480 pixels
- **THEN** the machine ID stays inside the tile, no part of it lies under the status badge, and the badge stays inside the tile
