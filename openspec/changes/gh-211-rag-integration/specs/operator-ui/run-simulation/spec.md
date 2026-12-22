## REMOVED Requirements

### Requirement: No document retrieval while the knowledge base is off
**Reason**: The knowledge base is no longer behind a build setting, and the backend's rounds search the documents, so simulated runs show the same steps. Replaced by "Document retrieval in simulated runs".
**Migration**: None.

## ADDED Requirements

### Requirement: Document retrieval in simulated runs
Every analysis round of a simulated run SHALL have a retrieve_manuals step after observe, or first in a later round, and a retrieve_evidence step after hypothesize, each with its queries and passages, and its decision SHALL name the document and page of its first evidence passage. Similar-incident lookup from agent memory SHALL still be shown.

#### Scenario: Round with documents
- **WHEN** a simulated run reaches its proposed resolution
- **THEN** its steps include both retrieval steps in that order, and the resolution names a document with its page

#### Scenario: Memory lookup stays
- **WHEN** a simulated run looks up similar incidents
- **THEN** that step is shown as before
