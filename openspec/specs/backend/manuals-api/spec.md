# backend/manuals-api Specification

## Purpose

The backend's routes for the documents of its realm (Documents (RAG)), and how it reaches the RAG tool through its gateway: always for the deployment's realm, with a read key and a full key, the caller checked before an upload is read.

## Requirements

### Requirement: Always the deployment's realm
The backend SHALL reach the RAG tool only through its gateway at `RAG_GATEWAY_URL`, with one call per read or change. Every call, the agent's included, SHALL name the realm `KEYCLOAK_REALM`. No request SHALL be able to choose another realm.

#### Scenario: Two deployments
- **WHEN** a backend with realm `plant-a` uploads `press.pdf`, and a backend with realm `plant-b` on the same tool lists and searches
- **THEN** the first lists and finds `press.pdf`, and the second lists nothing and finds nothing

#### Scenario: A realm in the request
- **WHEN** a request to `/api/manuals` carries `realm: plant-b` in its body or query, on a backend with realm `plant-a`
- **THEN** every call to the gateway names `plant-a`

### Requirement: A key per kind of call
Listing, following an ingestion, searching, the health check and the agent's reads SHALL use the gateway's read key, `RAG_GATEWAY_READ_KEY`. Uploads, descriptions and deletions SHALL use its full key, `RAG_GATEWAY_API_KEY`. Without a read key the full key SHALL read too.

#### Scenario: Both keys
- **WHEN** an operator uploads, lists, searches, describes and deletes
- **THEN** the upload, the description and the deletion carry the full key, and the list and the search the read key

#### Scenario: No read key
- **WHEN** only the full key is set and an operator lists the documents
- **THEN** the list is read with the full key

### Requirement: Who may read and change the documents
Listing, following an ingestion and the test search SHALL need Factory-Admin or Factory-Reader, or the realm role of a tenant superuser. Uploading, describing and deleting SHALL need Factory-Admin or that realm role, and the UI's request header. A refusal SHALL name the roles that may, and nothing SHALL reach the gateway. With sign-in off, nothing is checked.

#### Scenario: A reader changes
- **WHEN** a Factory-Reader uploads, describes or deletes a document
- **THEN** the backend answers 403 naming Factory-Admin and the tenant superuser's realm role, and calls no gateway tool that changes anything

#### Scenario: A tenant superuser without factory roles
- **WHEN** an operator with only the tenant superuser's realm role uploads, lists and deletes
- **THEN** each succeeds

#### Scenario: That role as a client role
- **WHEN** an operator has the tenant superuser's role only as a client role, and no factory role
- **THEN** listing and searching answer 403, and nothing is read

### Requirement: The list of documents
`GET /api/manuals` SHALL answer the realm's documents, each with its name, status (queued, processing, done or failed), upload time, chunk count, description, failure reason and job. A running ingestion SHALL also give its progress, its stage, since when, and while indexing how many of how many records.

#### Scenario: A running ingestion
- **WHEN** a document is being indexed, 30 of 120 records done
- **THEN** it is listed as processing, at the indexing stage, with its start, 30 of 120 and a progress of 0.25

#### Scenario: A failed one
- **WHEN** a document's ingestion failed
- **THEN** it is listed as failed with the tool's reason

### Requirement: Upload a document
`POST /api/manuals` SHALL start the ingestion of a file of at most 45 MB, given as a data URL, and answer 202 with its job. Content already in the realm SHALL not be ingested again and SHALL answer as done; content being ingested SHALL answer 409. An empty file, or one that is no base64 data URL, SHALL be refused before the gateway is called. A larger file, or one a hop behind refuses for size, SHALL be refused naming the file and the limit.

#### Scenario: Above a KMS package's limit
- **WHEN** an operator uploads a 42 MB document
- **THEN** it is accepted with 202, although a KMS package may have only 40 MB

#### Scenario: Above the limit
- **WHEN** an operator uploads a document of 45 MB and one byte
- **THEN** the backend answers 422 "press.pdf is too large: a document may have at most 45 MB.", and the gateway is not called

#### Scenario: Refused for size behind the backend
- **WHEN** the gateway or the tool answers 413
- **THEN** the backend gives the same refusal naming the file and the limit, not a bad gateway

#### Scenario: The same content again
- **WHEN** a document whose content is already in the realm is uploaded
- **THEN** the answer is 202 with status done, and nothing is ingested again

### Requirement: Refused before the body is read
An upload SHALL be checked for its session, its role and its request header before its body is read, so that a refused caller makes the backend read nothing. A body larger than a 45 MB file takes as a data URL SHALL be refused with 413 naming the limit: at once when its declared length is larger, else as soon as the bytes read pass it, without reading the rest.

#### Scenario: A caller who may not change the documents
- **WHEN** a Factory-Reader sends an upload of 60 MB
- **THEN** the backend answers 403 before reading the body, and the gateway is not called

#### Scenario: A declared length above the limit
- **WHEN** an operator who may change the documents sends an upload whose declared length is 70 MB
- **THEN** the backend answers 413 naming the limit of 45 MB without reading the body

#### Scenario: A body that grows past the limit
- **WHEN** an upload without a declared length sends more bytes than the limit allows
- **THEN** the backend stops reading once the limit is passed and answers 413 naming the limit

### Requirement: Follow, describe and delete
`GET /api/manuals/jobs/{job}` SHALL answer an ingestion's status, progress, failure reason, chunk count and, while running, its stage. `PUT /api/manuals/{name}/description` SHALL set a document's description, which the agent chooses documents by. `DELETE /api/manuals/{name}` SHALL remove it, so the agent no longer finds its passages, and answer 204. An unknown job, or describing an unknown document, SHALL answer 404.

#### Scenario: Describe
- **WHEN** a Factory-Admin sets the description of `press.pdf` to "Press P-200"
- **THEN** the answer is 204, and the list shows that description

#### Scenario: Unknown
- **WHEN** the job, or the document to describe, is not in the realm
- **THEN** the answer is 404

#### Scenario: Delete
- **WHEN** a Factory-Admin deletes `press.pdf`
- **THEN** the answer is 204, the list no longer shows it, and a test search finds none of its passages

### Requirement: Test search
`POST /api/manuals/search` SHALL answer the passages the agent would find for a text of 1 to 2000 characters, best first, each with its document, page or section, text and score. It SHALL take a limit of 1 to 20 passages, 8 by default, and change nothing.

#### Scenario: A chosen number
- **WHEN** an operator searches "oil temperature" with a limit of 3
- **THEN** the gateway is asked for 3 passages, and at most 3 are answered

#### Scenario: Out of range
- **WHEN** the limit is 0 or 21
- **THEN** the search is refused as invalid

### Requirement: Without a gateway or when it fails
Without `RAG_GATEWAY_URL`, every documents route SHALL answer 503, saying that no document service is configured. A gateway that can't be reached, refuses the key or answers with an error SHALL be a bad gateway, without its address or a key. A refusal of the tool for the request SHALL keep the tool's reason.

#### Scenario: Not configured
- **WHEN** `RAG_GATEWAY_URL` is empty and an operator lists the documents
- **THEN** the answer is 503 naming `RAG_GATEWAY_URL`

#### Scenario: Unreachable
- **WHEN** the gateway can't be reached
- **THEN** the answer is 502, and its message holds neither the gateway's address nor a key
