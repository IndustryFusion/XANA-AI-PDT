## REMOVED Requirements

### Requirement: Knowledge base area is optional
**Reason**: The knowledge base area is always there, on every data source, and the backend serves it. Replaced by "Documents (RAG) from the backend and the mock".
**Migration**: Remove `VITE_KNOWLEDGE_BASE` from build scripts; it has no effect.

## MODIFIED Requirements

### Requirement: No mock data on a backend build
The backend source SHALL serve every operation of the interface itself, and SHALL NOT use the mock source.

#### Scenario: Every operation
- **WHEN** the interface's operations are compared with what the backend source serves
- **THEN** all are served, the knowledge base's included

#### Scenario: No way to the mock
- **WHEN** a test reads the backend source's files
- **THEN** none imports the mock source, and its operations differ from the mock's

#### Scenario: The optional knowledge base
- **WHEN** a backend build lists the documents
- **THEN** they come from the backend's `/api/manuals`, and no sample documents of the mock are shown

#### Scenario: Development controls
- **WHEN** a backend build runs in development
- **THEN** there are no mock data controls

## ADDED Requirements

### Requirement: Documents (RAG) from the backend and the mock
The data interface SHALL have a `knowledgeBase` area (list, upload, follow an ingestion, describe, delete, test search) without a pipeline or realm, served by the backend's `/api/manuals` routes and by the mock. A running ingestion SHALL give its stage, since when, and while indexing its count. The test search SHALL take a limit of 1 to 20 passages, 8 by default.

#### Scenario: Shapes
- **WHEN** the data-interface tests run the `knowledgeBase` area on the mock and on answers recorded from the backend
- **THEN** every operation returns the documented shape

#### Scenario: No realm from the UI
- **WHEN** the backend source lists, uploads, describes, deletes and searches
- **THEN** it calls `/api/manuals` without a realm or a pipeline, and maps the answers to the interface's names

#### Scenario: Mock limit
- **WHEN** the mock's test search is asked for 21 passages
- **THEN** it refuses as `invalid`
