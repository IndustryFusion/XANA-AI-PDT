## ADDED Requirements

### Requirement: What retrieval found
A retrieval step SHALL be labelled "Documents (RAG)" when it searched for the issue and "Document evidence" when it searched for the hypotheses. Its summary SHALL say how many passages it found in how many documents, or, when it found none or the documents were unavailable, why. It SHALL show its best three passages with document, place and the start of the text.

#### Scenario: Found
- **WHEN** retrieve_manuals found four passages in two documents
- **THEN** the step reads "4 passages from 2 documents for the issue" and shows three passages, each with its document and page

#### Scenario: Unavailable
- **WHEN** the documents were unavailable during retrieve_manuals
- **THEN** the step shows the reason the workflow gave, and no passages

#### Scenario: No documents
- **WHEN** the realm has no documents
- **THEN** the step says that no documents are uploaded for this realm

### Requirement: Documents a decision relied on
When a decision names documents, its step SHALL read "Based on the documents (RAG):" followed by each document with its place, once each, and the panel that asks to confirm the resolution SHALL list them under "From the documents (RAG)". A decision that names none SHALL show neither.

#### Scenario: Named
- **WHEN** the decision names page 19 of `press.pdf`
- **THEN** the decide step and the confirmation panel show "press.pdf, p. 19"

#### Scenario: None named
- **WHEN** the decision names no document
- **THEN** neither the step nor the panel mentions documents
