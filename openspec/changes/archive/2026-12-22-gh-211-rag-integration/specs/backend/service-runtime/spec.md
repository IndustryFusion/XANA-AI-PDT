## MODIFIED Requirements

### Requirement: Every connection in the health report
The health report SHALL hold checks for `memory`, `timeseries`, `broker`, `llm`, `alerta`, `mqtt`, `pgrest`, `gateway`, `dataspace_connector`, `ifric`, `fuseki`, `machine_events` and `manuals`, each with its probe address, with any password masked, and a hint of what to look at.

#### Scenario: One service stops
- **WHEN** any one service stops
- **THEN** only its own check is `error`, the report still answers, and the rest of the app keeps working

#### Scenario: What depends on a stopped service
- **WHEN** the context broker stops
- **THEN** the `broker` check is `error`, and `machine_events`, which follows from it, is `degraded`

#### Scenario: Refused
- **WHEN** a service other than the context and MQTT brokers answers 401 or 403
- **THEN** its check is `error`, and says it was refused

#### Scenario: An empty ontology
- **WHEN** Fuseki answers, and the dataset holds nothing
- **THEN** the check is `degraded`, and says so

#### Scenario: MQTT with nobody signed in
- **WHEN** sign-in is on, nobody is signed in, and the MQTT broker can be reached
- **THEN** the MQTT check is `ok`: it checks only that the broker can be reached, whoever is signed in; who it accepts is access

#### Scenario: Refused MQTT credentials
- **WHEN** the MQTT broker refuses the operator's credentials
- **THEN** live updates are `refused` in access, and the MQTT check is unchanged

#### Scenario: No secret
- **WHEN** an address holds a password, in its query too under a name with password, token, key or secret, or a service needs a key
- **THEN** neither is in the report

## ADDED Requirements

### Requirement: Documents settings
The backend SHALL read `RAG_GATEWAY_URL` (an http or https address; empty means no documents), `RAG_GATEWAY_API_KEY`, `RAG_GATEWAY_READ_KEY` and `RAG_GATEWAY_TIMEOUT_S` (default 30 seconds, an upload two minutes). It SHALL refuse to start with an address that isn't http or https, a key with a space, or a timeout that isn't positive.

#### Scenario: No gateway
- **WHEN** the backend starts without `RAG_GATEWAY_URL`
- **THEN** it starts, the documents routes answer 503, and rounds run without retrieval steps

#### Scenario: An invalid key
- **WHEN** `RAG_GATEWAY_API_KEY` contains a space
- **THEN** the backend does not start, and names the variable but not its value

### Requirement: The gateway's keys stay secret
`RAG_GATEWAY_API_KEY` and `RAG_GATEWAY_READ_KEY` SHALL be in no response, log line or error message.

#### Scenario: Logged
- **WHEN** a log line would hold either key
- **THEN** the key is masked

#### Scenario: A failing gateway
- **WHEN** the gateway refuses the key or can't be reached
- **THEN** neither the documents routes' answers nor the `manuals` check hold a key or the gateway's address beyond its masked probe address

### Requirement: The documents check
The `manuals` check, labelled "Documents (RAG)", SHALL list the realm's documents through the gateway with the read key. It SHALL be `not_configured` without `RAG_GATEWAY_URL`, `error` with the reason when listing fails, `degraded` when the embedding or figure model isn't offered by its endpoint, naming it, and `ok` otherwise, saying how many documents are ready in which realm.

#### Scenario: Ready documents
- **WHEN** the realm `plant-a` has two ready documents and one being ingested
- **THEN** the check is `ok` with "2 documents ready in realm plant-a"

#### Scenario: Not configured
- **WHEN** `RAG_GATEWAY_URL` is empty
- **THEN** the check is `not_configured`, and the overall health is unchanged by it

#### Scenario: A model not pulled
- **WHEN** the embedding model's endpoint doesn't list it
- **THEN** the check is `degraded` and names the model with its role

#### Scenario: Recovery
- **WHEN** the gateway was down at the last check and answers at the next one
- **THEN** the check is `ok` again

### Requirement: The RAG tool's models in the health report
The health report's model list SHALL give, after the agent's model, the RAG tool's models as the documents check read them: the embedding model, the figure and description model, and the reranker when it is enabled, each with its role, provider and whether its endpoint lists it, which is unknown when the endpoint offers no list. Without a gateway, or when they can't be read, only the agent's model SHALL be listed.

#### Scenario: Listed apart
- **WHEN** the tool uses `bge-m3` for embeddings and `gemma4` for figures, without a reranker
- **THEN** the model list holds the agent's model, then `bge-m3` with the role `rag_embedding` and `gemma4` with the role `rag_vlm`

#### Scenario: No model list
- **WHEN** a model's endpoint offers no model list
- **THEN** that model's availability is null, and the check isn't degraded by it

#### Scenario: Without the tool
- **WHEN** `RAG_GATEWAY_URL` is empty
- **THEN** the model list holds only the agent's model
