# rag-tool/document-service Specification

## Purpose

What XANA relies on in the RAG tool: a document collection per realm, the gateway's request size, whether each model is offered, each ingestion's stages, and the figure model's reasoning effort.

## Requirements

### Requirement: A collection per realm
Every route of the RAG tool's structured pipeline, and every gateway tool for it, SHALL take an optional realm. With a realm, storing, listing, following an ingestion, searching, describing and deleting SHALL touch only that realm's documents. Without one the shared collection SHALL be used as before. A file stored in two realms SHALL be two documents.

#### Scenario: Two realms
- **WHEN** a document is uploaded with realm `plant-a`
- **THEN** listing and searching with realm `plant-a` find it, and listing and searching with realm `plant-b` or without a realm don't

#### Scenario: Deleted in one realm
- **WHEN** the same file is uploaded in realms `plant-a` and `plant-b`, and deleted in `plant-a`
- **THEN** it is still listed and found in `plant-b`

#### Scenario: Without a realm
- **WHEN** a client calls the structured routes without a realm
- **THEN** they use the shared collection, as before

### Requirement: A realm name reaches no other collection
A realm SHALL be letters, digits, `.`, `_` and `-`, start with a letter or digit, and have at most 64 characters. Any other realm SHALL be refused before anything is read or stored.

#### Scenario: A name with a wildcard or separator
- **WHEN** a request names the realm `plant%`, `a@b` or an empty realm
- **THEN** it is refused as invalid, and nothing is read or stored

### Requirement: A stored file shared by collections is kept
Deleting a document SHALL delete its stored original file only when no other collection, of any realm or pipeline, still records the same file.

#### Scenario: Still recorded elsewhere
- **WHEN** a file stored in realms `plant-a` and `plant-b` is deleted in `plant-a`
- **THEN** its stored original stays, and is deleted once it is deleted in `plant-b` too

### Requirement: Startup recovery covers every realm
When the ingestion service starts, ingestions left running by an earlier process with no progress for the stale interval SHALL be marked failed in the shared collection and in every realm's collection.

#### Scenario: A restart during an ingestion in a realm
- **WHEN** the ingestion service restarts while an ingestion in realm `plant-a` was running, and it had no progress for the stale interval
- **THEN** that document shows as failed with the reason that a restart orphaned it

### Requirement: Description and several documents through the gateway
The gateway SHALL offer a tool, needing the write key, that sets a document's description in a realm. Its search tool SHALL take a list of document names and search only those.

#### Scenario: Set a description
- **WHEN** a client with the write key sets the description of `press.pdf` in realm `plant-a`
- **THEN** listing realm `plant-a` shows that description

#### Scenario: With the read key only
- **WHEN** a client with the read key only sets a description
- **THEN** the gateway refuses it

#### Scenario: Several documents
- **WHEN** a search names `a.pdf` and `b.pdf`
- **THEN** only passages of these two documents are returned

### Requirement: The gateway's request size
The gateway SHALL accept a request up to `MCP_MAX_REQUEST_BYTES`, and refuse a larger one with 413.

#### Scenario: A document above 4 MiB
- **WHEN** a client uploads a 5 MB document through the gateway, with the default `MCP_MAX_REQUEST_BYTES`
- **THEN** it reaches the ingestion service

#### Scenario: Above the limit
- **WHEN** a request is larger than `MCP_MAX_REQUEST_BYTES`
- **THEN** the gateway answers 413

### Requirement: Whether each model is offered
On request, the retrieval service's health answer, for a caller with a key, SHALL say for the embedding, figure and enabled reranker models whether their endpoint lists them: available, not available (not listed or not reachable), or unknown when the endpoint offers no model list. A gateway tool SHALL give these models with their provider, for the read key.

#### Scenario: A model not pulled
- **WHEN** the embedding endpoint answers its model list without the configured model
- **THEN** the embedding model is not available

#### Scenario: No model list
- **WHEN** the endpoint answers its model list with 404
- **THEN** the model's availability is unknown

#### Scenario: Through the gateway
- **WHEN** a client with the read key asks the gateway for the models
- **THEN** it gets the embedding, figure and reranker models, each with its provider, model and availability

### Requirement: An ingestion's stages
An ingestion of the structured pipeline SHALL record its stage with the time it began: preparing the document reader on its first use, or reading the document, then splitting it into sections, then indexing with its count of done and total records, then, for a document with text, writing a description.

#### Scenario: Stages in order
- **WHEN** a document is ingested
- **THEN** its job shows each stage in that order, each with its start, and the indexing stage with its count

### Requirement: The figure model's reasoning effort
When `VLM_REASONING_EFFORT` is set, the tool SHALL send it with every call to the figure model. An empty answer of that model SHALL be logged, with a hint to set it when the answer was cut by the token limit.

#### Scenario: Set
- **WHEN** `VLM_REASONING_EFFORT` is `none`
- **THEN** every call to the figure model carries the reasoning effort `none`

#### Scenario: Not set
- **WHEN** it is empty
- **THEN** no reasoning effort is sent

#### Scenario: An empty answer
- **WHEN** the figure model answers with empty text, cut by the token limit, and no reasoning effort is set
- **THEN** a warning names the model and says to set `VLM_REASONING_EFFORT`
