## ADDED Requirements

### Requirement: Count before a bulk deletion
The backend SHALL count, for given types, how many entities each has in the context broker and in total, without reading the entities, counting a type the broker doesn't list as 0.

#### Scenario: Counts
- **WHEN** two types with 3 and 1,200 entities are counted
- **THEN** the answer gives 3 and 1,200 and the total 1,203, more than one page included

#### Scenario: An unknown type
- **WHEN** a type the broker doesn't list is counted
- **THEN** its count is 0 and the broker isn't asked for it

### Requirement: The record of bulk deletions
Every deletion by type SHALL be recorded with who asked for it, when, each type with its confirmed and deleted count, the total, the outcome and a failure's message: always in the backend's log, and in the memory database where there is one. The deletion SHALL never wait for or fail on its record. The backend SHALL list the latest 50, newest first, and say why there are none when it can't.

#### Scenario: Recorded
- **WHEN** a signed-in operator deletes two types
- **THEN** the record names the operator, both types with their counts, the total and `succeeded`

#### Scenario: A failed deletion
- **WHEN** the broker fails part way
- **THEN** the record says `failed`, what went before, and the message

#### Scenario: Nothing to delete
- **WHEN** a deletion deletes nothing
- **THEN** it is recorded all the same

#### Scenario: The record can't be stored
- **WHEN** the memory database refuses the row
- **THEN** the deletion still succeeds, and the log line is the record

#### Scenario: No memory database
- **WHEN** there is no memory database
- **THEN** the list is empty and says that bulk deletions are only written to the log

#### Scenario: Without sign-in
- **WHEN** sign-in is off
- **THEN** the record names nobody

## MODIFIED Requirements

### Requirement: Delete by type
The backend SHALL delete all entities of the given types and report the count per type. When the request gives the counts the operator confirmed, the answer SHALL give each beside the count deleted.

#### Scenario: Several types
- **WHEN** two types are deleted
- **THEN** all their entities are gone, including more than one page of them, and the counts are reported

#### Scenario: Failure part way
- **WHEN** the broker fails part way
- **THEN** the message says how many were deleted before it failed

#### Scenario: A count that changed
- **WHEN** 12 entities were confirmed and 13 are deleted
- **THEN** the answer gives 12 as confirmed and 13 as deleted
