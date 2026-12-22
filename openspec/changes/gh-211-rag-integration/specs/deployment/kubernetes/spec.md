## ADDED Requirements

### Requirement: The RAG tool deployed with XANA
With `ragToolEnabled`, Helmfile SHALL install the release `rag-tool` in XANA's namespace before XANA. The backend SHALL get `RAG_GATEWAY_URL` for that release's gateway and read `RAG_GATEWAY_API_KEY` and, optionally, `RAG_GATEWAY_READ_KEY` from the release's Secret `rag-tool-auth`, never copied into the chart's own Secret. Without it, nothing of the tool and no gateway SHALL be rendered.

#### Scenario: Off by default
- **WHEN** the default environment is rendered
- **THEN** no `rag-tool` resource is rendered, and the backend has no `RAG_GATEWAY_URL`

#### Scenario: On
- **WHEN** it is rendered with `ragToolEnabled: true` in namespace `xana-pdt`
- **THEN** the backend's `RAG_GATEWAY_URL` is `http://rag-tool-mcp.xana-pdt.svc.cluster.local:8000/mcp`, its keys are references to the keys `API_KEY` and `API_READ_KEY` of `rag-tool-auth`, and no Secret of the chart holds them

#### Scenario: Database URLs given
- **WHEN** the database URLs are given and `ragToolEnabled` is true
- **THEN** the backend still reads the gateway's keys from `rag-tool-auth`

#### Scenario: Installed
- **WHEN** an operator deploys with `ragToolEnabled: true` on the local test cluster, after creating the database
- **THEN** the tool's Pods reach ready, the health report's `manuals` check is `ok`, and an uploaded document is found by a run

### Requirement: A gateway elsewhere
With `ragGatewayUrl`, the backend SHALL use that gateway, and its keys SHALL come from `RAG_GATEWAY_API_KEY` and `RAG_GATEWAY_READ_KEY` in the shell, else their Section 3 keys, through the chart's own Secret. `ragGatewayTimeoutS` SHALL set `RAG_GATEWAY_TIMEOUT_S`.

#### Scenario: Own gateway
- **WHEN** `ragGatewayUrl` is set, `ragToolEnabled` is not, and `RAG_GATEWAY_API_KEY` is in the shell
- **THEN** no `rag-tool` resource is rendered, the backend's `RAG_GATEWAY_URL` is that address, and the backend's Secret holds the key

### Requirement: The RAG tool's models and database in the environment
Each RAG model, embedding, figures and reranker, SHALL have its own provider (local or cloud), provider name, endpoint and model name in `default.yaml`. By default, embeddings with `bge-m3` and figures with `gemma4` SHALL come from `<ollamaUrl>/v1/…`, without a reranker, and `ragToolVlmReasoningEffort` SHALL be `none`. The vectors SHALL be in database `ragToolDatabaseName` on `databaseHost`, with the platform's login.

#### Scenario: Each setting reaches the tool
- **WHEN** each `ragTool*` setting is given a value and the environment rendered
- **THEN** each reaches its variable in the ConfigMap of the tool's component that uses it

#### Scenario: Endpoints from the Ollama address
- **WHEN** it is rendered with `ollamaUrl` `http://ollama.ai.svc.cluster.local:11434/` and no cloud endpoints
- **THEN** the embedding endpoint is `http://ollama.ai.svc.cluster.local:11434/v1/embeddings` and the figure model's `…/v1/chat/completions`

#### Scenario: The database login
- **WHEN** no connection string is given
- **THEN** the tool's database login is the platform's, from the shell or read from the platform's Secret when deploying, for database `ragToolDatabaseName`

#### Scenario: What the tool may reach
- **WHEN** it is rendered with the defaults
- **THEN** the tool's NetworkPolicy lets its services reach, besides DNS, the ports 443, the database's port and `ragToolModelPorts` (11434), outside the link-local range

### Requirement: The RAG tool's secrets
The tool's database connection string and model keys SHALL come from their `RAG_TOOL_*` shell variables, else their Section 3 keys, which committed files leave empty, and SHALL reach only the tool's Secrets, never a ConfigMap.

#### Scenario: Shell or file, the shell winning
- **WHEN** each secret is set in the environment file, and then also in the shell
- **THEN** the tool's Secrets hold the file's values, and then the shell's, and no ConfigMap holds either

#### Scenario: Documented
- **WHEN** the check reads Section 3 of `default.yaml`
- **THEN** each of the tool's secrets is there, empty, with its shell variable and its `For:`, `Required:` and `Get:` lines
