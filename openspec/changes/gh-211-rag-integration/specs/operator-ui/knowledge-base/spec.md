## REMOVED Requirements

### Requirement: Documents per pipeline
**Reason**: The documents are one collection of the operator's realm, indexed by section with their tables and figures; there is no pipeline to choose. Replaced by "Documents of the realm".
**Migration**: None for operators; the mock's sample documents form one list.

### Requirement: Off by default
**Reason**: Document retrieval is part of the diagnosis now, so the documents are shown on every build. The build setting `VITE_KNOWLEDGE_BASE` is gone.
**Migration**: Remove `VITE_KNOWLEDGE_BASE` from build scripts. A backend without `RAG_GATEWAY_URL` makes the pane say that no document service is configured.

## MODIFIED Requirements

### Requirement: Upload documents
The operator SHALL be able to add PDF, Word (.docx), PowerPoint (.pptx), HTML and Markdown documents of at most 45 MB by dropping them or choosing files, and follow each upload's progress until it is done or failed.

#### Scenario: Upload succeeds
- **WHEN** the operator drops a supported document
- **THEN** it appears with progress, and when ingestion completes it shows as done with its number of chunks

#### Scenario: Unsupported file
- **WHEN** the operator drops a file of an unsupported type or above 45 MB
- **THEN** it is refused with the reason, such as "the file is larger than 45 MB", and nothing is uploaded

#### Scenario: Refused by the backend
- **WHEN** the backend refuses an upload
- **THEN** the pane says that the file was not uploaded, with the backend's reason

#### Scenario: Ingestion fails
- **WHEN** ingestion of a document fails
- **THEN** the document shows as failed with the reason and can be removed

### Requirement: Describe and delete documents
An operator who may change the documents SHALL be able to edit a document's description and delete a document after confirmation.

#### Scenario: Edit description
- **WHEN** the operator edits and saves a description
- **THEN** the new description is shown

#### Scenario: Delete a document
- **WHEN** the operator deletes a document and confirms
- **THEN** it is removed from the list, and the dialog has said that the agent no longer finds its passages

### Requirement: Test retrieval
The operator SHALL be able to enter a question and a number of passages from 1 to 20, 8 by default, and see the passages the agent would find, most relevant first, each with its source document, location and score.

#### Scenario: Results
- **WHEN** the operator runs a test query
- **THEN** ranked passages are shown with source document, page or section, and score

#### Scenario: A chosen number
- **WHEN** the operator runs a test query with 3 passages
- **THEN** at most 3 passages are shown

#### Scenario: Out of range
- **WHEN** the operator enters 0 or 21 passages
- **THEN** the pane says to choose 1 to 20 passages, and nothing is searched

#### Scenario: No results
- **WHEN** retrieval finds nothing
- **THEN** the result says that no passages were found

## ADDED Requirements

### Requirement: Documents of the realm
The System screen's pane "Documents (RAG)" SHALL list the documents of the operator's realm with name, status, date, number of chunks and description, and say what the agent does with them. It SHALL offer no choice of realm or pipeline.

#### Scenario: The list
- **WHEN** the operator opens the pane
- **THEN** the realm's documents are listed with their status, date and description, with no pipeline choice

#### Scenario: No documents
- **WHEN** the realm has no documents
- **THEN** the list says that no documents have been uploaded yet

### Requirement: Who may change the documents
A Factory-Admin or a tenant superuser SHALL see the controls to upload, describe and delete. A Factory-Reader SHALL see the list and the test search without them. An operator with neither SHALL see only a note naming the roles that may see the documents. With sign-in off, everyone may.

#### Scenario: A reader
- **WHEN** a Factory-Reader opens the pane
- **THEN** the documents and the test search are shown, without the drop zone, *Edit* and *Delete…*, and an empty list says that a Factory-Admin or tenant superuser can add documents

#### Scenario: A tenant superuser without factory roles
- **WHEN** a tenant superuser without factory roles opens the pane
- **THEN** the drop zone, *Edit* and *Delete…* are offered

#### Scenario: No role
- **WHEN** an operator without a factory role or the tenant superuser's role opens the pane
- **THEN** it shows no documents, and says that seeing them needs Factory-Admin or Factory-Reader, or the tenant superuser role

### Requirement: Steps of an ingestion
A running ingestion SHALL show its step and how long it has run: waiting to start, preparing the document reader, or "Step n of 4" of reading the document, splitting it into sections, indexing with its count, and writing a description. Its bar SHALL be filled by the count while indexing, and move without a count otherwise.

#### Scenario: Indexing
- **WHEN** a document is being indexed, 3 of 6 records done, for 12 seconds
- **THEN** its row shows "Step 3 of 4: Indexing sections and figures · 3 of 6 · for 12 s" with a bar at 50 %

#### Scenario: Reading a document
- **WHEN** a document is being read
- **THEN** its row shows "Step 1 of 4" with the time so far, which keeps counting, and a moving bar

#### Scenario: Done
- **WHEN** the ingestion is done
- **THEN** the row shows Done and no step
