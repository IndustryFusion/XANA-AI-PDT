## ADDED Requirements

### Requirement: Related entities and entity data from the backend
The backend data source SHALL serve `getRelatedEntities` from `GET /api/agent/related-entities/{id}`, answering `entities`, a list of IDs or null, and waiting up to 60 seconds; `sendConversationAct` SHALL pass `entities`, an empty list when none are given, and a `confirmation` as `{ digest, carry_over }`, and answer a refusal's details in interface terms; and an item of `escalationPreflight` SHALL keep the `entities` the backend names.

#### Scenario: Related entities
- **WHEN** the UI asks for a run's related entities on the backend data source
- **THEN** the source asks `GET /api/agent/related-entities/{id}` and answers `{ entities }` as the backend gives it

#### Scenario: Shapes
- **WHEN** the shape tests run on a recorded backend answer and on the mock
- **THEN** `getRelatedEntities` matches its documented shape
