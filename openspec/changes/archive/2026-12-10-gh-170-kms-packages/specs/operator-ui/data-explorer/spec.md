## MODIFIED Requirements

### Requirement: Import replaces
The import dialog SHALL say, before the operator confirms, that importing a JSON file or URL replaces entities that already exist and removes attributes that are not in the file; for a KMS package it SHALL say instead that the entities are created or updated, their other attributes stay, and nothing is removed.

#### Scenario: Preview
- **WHEN** the operator previews an import
- **THEN** the dialog says that existing entities are replaced, and the result lists replaced entities as updated

#### Scenario: A KMS package
- **WHEN** the operator picks a `.kms.zip` to import
- **THEN** the dialog says that its entities are created or updated where they exist, their other attributes stay, and nothing else is changed or removed
