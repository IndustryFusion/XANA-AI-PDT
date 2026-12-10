## MODIFIED Requirements

### Requirement: Import and bulk delete
The operator SHALL be able to import entities from a file or a URL after a preview, see the result per entity, and delete all entities of selected types after a confirmation that names how many entities each type has and in total, where one control selects all listed types at once.

#### Scenario: Import from file
- **WHEN** the operator chooses a JSON file of entities, reviews the preview and confirms
- **THEN** the entities are imported and each entity's result (created, updated or failed with reason) is listed

#### Scenario: Invalid file
- **WHEN** the file is not valid NGSI-LD JSON
- **THEN** the preview explains the problem and import is not offered

#### Scenario: Delete by type
- **WHEN** the operator selects entity types, confirms deletion and the deletion completes
- **THEN** the number of deleted entities per type is shown and the list is refreshed

#### Scenario: Select all types
- **WHEN** the delete-by-type dialog lists several types and the operator selects *Select all types*
- **THEN** every listed type is selected, the confirmation names them all, and each is deleted by its name; selecting it again clears them all, and while only some types are selected it shows a mixed state

#### Scenario: A single type
- **WHEN** the delete-by-type dialog lists one type
- **THEN** *Select all types* is not offered

#### Scenario: The count in the confirmation
- **WHEN** the operator has selected types and goes on to the confirmation
- **THEN** it names each type's number of entities and the total, and its button says "Delete <n> entities"; while counting, and when the count fails, nothing can be deleted

#### Scenario: Nothing to delete
- **WHEN** the selected types have no entities
- **THEN** the confirmation says so and offers no deletion

#### Scenario: A count that changed
- **WHEN** a type's deleted count differs from the one confirmed
- **THEN** the result names both, and says the count changed before the delete
