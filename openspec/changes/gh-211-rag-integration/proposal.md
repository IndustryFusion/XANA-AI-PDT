Issue: #211

## Why

The agent diagnoses a machine from its data alone. What its manuals say about limits, alarms, causes and procedures never reaches a round, so a hypothesis rests on the model's general knowledge. The repository has a RAG tool that keeps and searches documents, but nothing in XANA uses it: the UI's knowledge base is off by default, works only on the mock source, and the workflow has no retrieve step. The tool also keeps every document in one collection, so the operators of one realm would see another realm's manuals.

## What Changes

- **Documents per realm in the RAG tool.** The routes of its structured pipeline and the gateway's tools for it take an optional realm. A realm stores, lists, searches, describes and deletes only in its own collection; without one the shared collection is used as before. The gateway can set a document's description and restrict a search to several documents. A stored file that another collection still records is kept on delete, and startup recovery covers every realm.
- **The RAG tool's gateway takes the requests its settings allow.** Its request size limit was stuck at 4 MiB, whatever `MCP_MAX_REQUEST_BYTES` said; now that setting counts.
- **The RAG tool reports its models and its ingestion steps.** Its health answer says, on request, whether each model's endpoint lists the model. Each ingestion records its stage with its start time. `VLM_REASONING_EFFORT` is sent to the figure model when set, so a reasoning model writes captions and descriptions.
- **Documents API in the backend.** With `RAG_GATEWAY_URL` the backend reaches the tool through its gateway, with a full key and a read key, always naming its own realm, `KEYCLOAK_REALM`. `/api/manuals` lists, uploads (up to 45 MB), follows, describes, deletes and test-searches the realm's documents (1 to 20 passages, 8 by default). Factory-Admin or a tenant superuser changes them; Factory-Reader reads them as well. A refusal for size names the file and the limit. An upload's caller is checked before its body is read, and the body is read with a cap. The 40 MB limit of a KMS package no longer applies to a document.
- **Health.** The health report has a `manuals` check, labelled "Documents (RAG)", and lists the RAG tool's models (embedding, figures and descriptions, reranker) apart from the agent's.
- **Retrieval in a round.** With a manual source a round runs observe → retrieve_manuals → hypothesize → retrieve_evidence → validate → decide. The passages ground the hypotheses, the validation and the decision, and the decision names the documents and pages it relied on. Unreachable or empty documents never fail a round. Without a manual source the round is unchanged.
- **UI.** The knowledge base is no longer behind a build setting. It is called "Documents (RAG)", has one collection without a pipeline choice, and shows each ingestion's steps with their durations. The System screen is split into panes, each with its own address: `#health`, `#access`, `#configuration`, `#logs` and `#documents` (`#manuals` still leads there). The run view shows what retrieval found, and the decision and the proposed resolution name the documents.
- **Helm.** With `ragToolEnabled` the `rag-tool` release runs in XANA's namespace, and the backend gets the gateway and reads the keys from the Secret `rag-tool-auth`. Each model has its own provider settings. The database is `ragToolDatabaseName`, and the tool's secrets come from the shell. `ragToolVlmReasoningEffort` sets the reasoning effort. A gateway elsewhere is `ragGatewayUrl` with its keys.
- **BREAKING** for a UI build that relied on `VITE_KNOWLEDGE_BASE`: the setting is gone, and the documents are always shown. On a backend build they come from `/api/manuals`; without a gateway the pane shows the backend's refusal.

## Out of Scope

- The diagnosis flow's rework, the machine-builder conversation's changes and the incident agent's rework: each comes as a later change.
- Follow-ups of the RAG tool itself stay in #202.
- A realm chosen per request: the backend always uses its deployment's realm.
- The tool's base pipeline: XANA uses only the structured one.

## Capabilities

### New Capabilities

- `backend/manuals-api`: the backend's routes for the documents of its realm, and how it reaches the RAG tool.
- `rag-tool/document-service`: the RAG tool's realm collections, request size, model check, ingestion steps and reasoning effort, as XANA relies on them.

### Modified Capabilities

- `backend/diagnostic-workflow`: two retrieval steps in a round with a manual source; degradation covers the documents.
- `backend/service-runtime`: the documents settings and their keys, the `manuals` check, the RAG models in the health report.
- `operator-ui/knowledge-base`: one collection per realm, on every build, with roles, ingestion steps and a passage count.
- `operator-ui/system-health`: the System screen in panes; the RAG models in the model list.
- `operator-ui/run-view`: what retrieval found, and the documents a decision relied on.
- `operator-ui/run-simulation`: simulated runs search the documents.
- `operator-ui/data-source`: the knowledge base area is always there and served by the backend.
- `deployment/kubernetes`: the RAG tool deployed with XANA, or a gateway elsewhere.

## Impact

- `rag-tool-microservice/` (common library, ingestion, retrieval, gateway), `backend/app` (settings, health, a new documents service and router, route classes), `backend/agent` (a manual source, two steps, prompts), `frontend/src` (System panes, documents pane, run view, data layer, mock), `helm/` (release, values, checks), the CI workflow of the frontend, READMEs and `frontend/docs/data-interface.md`.
- Affected sections of architecture.md: "System Overview" (the note that document retrieval is not built), "Frontend (`frontend/`)" (the System row and the data layer), "Agent Runtime (`agent/xana_agent/`)" (the two retrieval steps), "Knowledge Base (`rag-tool`)" (now built, renamed "Documents (RAG)") and "Deployment Architecture" (the `rag-tool` release). The design describes where the change departs from the target in "Knowledge Base (`rag-tool`)".
