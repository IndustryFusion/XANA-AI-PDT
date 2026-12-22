## 1. RAG tool

- [x] 1.1 A collection per realm in the structured routes of ingestion and retrieval, realm names checked, shared stored files kept, startup recovery over every realm. Verified by `rag-tool-microservice/ingestion-service/tests/test_realms.py` and `rag-tool-microservice/retrieval-service/tests/test_realms.py` (two realms, a refused name, a file in two realms, a blob in use, recovery).
- [x] 1.2 The gateway's structured tools pass the realm; a write-key tool sets a description; the search takes several documents; a read tool reports the models. Verified by `rag-tool-microservice/mcp/tests/test_gateway_realms.py`.
- [x] 1.3 The gateway accepts requests up to `MCP_MAX_REQUEST_BYTES`. Verified by `rag-tool-microservice/mcp/tests/test_gateway_body_size.py`, whose first test shows the 413 for a 5 MB document without the change.
- [x] 1.4 The retrieval service's health answer says whether each model's endpoint lists it. Verified by `rag-tool-microservice/common_lib/tests/test_model_list.py` and the health test in `retrieval-service/tests/test_realms.py`.
- [x] 1.5 Each ingestion records its stage with its start; `VLM_REASONING_EFFORT` is sent when set and an empty answer is logged. Verified by `ingestion-service/tests/test_stages.py` and `common_lib/tests/test_vlm_reasoning.py`.

## 2. Backend

- [x] 2.1 Settings `RAG_GATEWAY_URL`, `RAG_GATEWAY_API_KEY`, `RAG_GATEWAY_READ_KEY`, `RAG_GATEWAY_TIMEOUT_S`, validated and redacted, in `backend/.env.example`. Verified by `backend/tests/test_manuals.py` (keys redacted) and the settings tests.
- [x] 2.2 The documents service and `/api/manuals` with the route classes `MANUALS` and `MANUALS_READ`: realm, keys, roles, list, upload with the 45 MB limit and size refusals, job, description, delete, test search with 1 to 20 passages, 503 and 502. Verified by `backend/tests/test_manuals.py` and `backend/tests/test_route_classes.py`, covering every scenario of `backend/manuals-api`.
- [x] 2.3 The `manuals` check and the RAG models in the health report. Verified by `backend/tests/test_manuals.py` (ready documents, degraded for a missing model, unknown availability, only the agent's model without the tool), `backend/tests/test_health.py` and `backend/tests/test_health_checks.py`; a test for recovery from an earlier failed check is added to `test_manuals.py`.

## 3. Agent

- [x] 3.1 The manual source through the gateway, one JSON-RPC call per read, the realm fixed by the caller. Verified by `backend/agent/tests/test_manuals_gateway.py`.
- [x] 3.2 retrieve_manuals and retrieve_evidence, the document choice, query cleaning and fallbacks, passages to hypothesize, validate and decide, data sections, references, degradation; the round unchanged without a manual source. Verified by `backend/agent/tests/test_retrieve.py`, covering every scenario of the `backend/diagnostic-workflow` delta.

## 4. Frontend

- [x] 4.1 The knowledge base area without the build setting and the pipeline, served by `/api/manuals` on the backend source, with stages and the passage limit on the mock. Verified by `frontend/tests/data/knowledgeBase.test.js`, `frontend/tests/data/backendSource.test.js`, `frontend/tests/data/backendShapes.test.js` with answers recorded from the real backend and tool (`frontend/scripts/record-manuals-fixtures.mjs`), and `frontend/tests/data/system.test.js`.
- [x] 4.2 The Documents (RAG) pane: list, roles, upload with 45 MB and the types, ingestion steps with durations, description, delete, test search with the passage count. Verified by `frontend/tests/system/knowledgeBase.test.jsx`.
- [x] 4.3 The System screen in panes with addresses, the `#manuals` alias, keyboard and history; the RAG models in the model list. Verified by `frontend/tests/system/panes.test.jsx`, `frontend/tests/system/system.test.jsx` and `frontend/tests/system/access.test.jsx`.
- [x] 4.4 The run view's retrieval steps and the documents a decision relied on; simulated runs with both retrieval steps. Verified by `frontend/tests/incidents/runView.test.jsx` and `frontend/tests/data/runEngine.test.js`.
- [x] 4.5 The CI workflow no longer runs the tests with the knowledge base on. Verified by reading `.github/workflows/frontend.yml` and a green Frontend run.

## 5. Helm

- [x] 5.1 The `rag-tool` release with `ragToolEnabled`, before XANA, its settings, secrets, database login and NetworkPolicy; the backend's gateway and keys from `rag-tool-auth`; `ragGatewayUrl` with its keys; `ragGatewayTimeoutS`. Verified by `check_rag_tool` in `helm/test/check_values.py` and `check_rag_gateway` in `helm/test/check_render.py`, and the environment checks for the new keys in Sections 1 to 3.

## 6. End-to-end

- [x] 6.1 `backend/tests/test_manuals_runs.py` runs the real backend with its database and a stand-in gateway: a document uploaded in one realm is found by a run there, which runs both retrieval steps and names it in its decision, and isn't found in another realm, where retrieve_evidence doesn't run; all agent reads carry the read key; without a gateway a run has the four steps; an unreachable gateway doesn't hold up a run. Verified by the test in the backend CI job with the database.
- [x] 6.2 `frontend/e2e/system.spec.js` (the pane, upload, ingestion steps, failure, test search, panes and their addresses) and `frontend/e2e/incidents.spec.js` (a simulated run searches the documents and its resolution names them) on the mock; `frontend/e2e/accessibility.spec.js` and `frontend/e2e/layout.spec.js` for the panes. Verified by the Frontend workflow.
- [ ] 6.3 `frontend/e2e/backend/manuals.spec.js` runs against a backend with sign-in and the real RAG tool, only with `XANA_E2E_MANUALS=1`: a document just under 45 MB reaches the tool, one just over is refused by the UI and by the backend naming the limit. Verified by running it locally against the stack, with its result in the Pull Request.

## 7. Documentation

- [x] 7.1 architecture.md's sections named in the proposal, `backend/README.md`, `backend/agent/README.md`, `frontend/README.md`, `frontend/docs/data-interface.md`, `helm/README.md` and `rag-tool-microservice/README.md` describe the behaviour of the delta specs. Verified by reading them against the specs and grepping for `VITE_KNOWLEDGE_BASE` and "pipeline" in the UI's docs.

## 8. Verification on k3d

- [x] 8.1 Deploy with `ragToolEnabled: true` on the local test cluster, with the database `ragToolDatabaseName` created and the default models pulled on the Ollama at `ollamaUrl`. Verified by: the tool's Pods ready; the Health pane's "Documents (RAG)" check `ok` and the RAG models listed as available; a manual uploaded on `/system#documents` showing its ingestion steps until done, with a description; the test search finding its passages; a run on a machine of that manual showing both retrieval steps and a resolution naming the manual's pages; a Factory-Reader seeing the list and the test search without changes; and, after scaling the tool's gateway to zero, a run still reaching its outcome with the step saying why.

## 9. Order of checks and architecture

- [x] 9.1 `POST /api/manuals` checks session, role and request header before reading the body, and reads the body with a cap: 413 naming the limit for a declared length above it, or once the bytes read pass it. Verified by tests of the three scenarios of "Refused before the body is read" that count the bytes the backend read.
- [x] 9.2 architecture.md, section "Knowledge Base (`rag-tool`)": built, named "Documents (RAG)" in the UI, a collection per realm, the backend's documents API through the gateway, and the two directed retrieval steps of a round instead of the one RETRIEVE step it describes; the overview's note that document retrieval is not built is gone. Verified: the section and the overview describe what the code does, checked against `backend/manuals.py`, the retrieval steps and the System screen.
