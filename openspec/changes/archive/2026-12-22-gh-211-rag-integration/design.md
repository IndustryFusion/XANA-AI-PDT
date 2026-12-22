## Context

The RAG tool (`rag-tool-microservice/`) has an ingestion service, a retrieval service and an MCP gateway. Its structured pipeline indexes documents by section, with tables and figures, and keeps all of them in one collection. Its Helm chart and published images exist; nothing in XANA uses it. The workflow runs observe → hypothesize → validate → decide. The UI's knowledge base works on the mock source only, behind `VITE_KNOWLEDGE_BASE`, with a choice between two pipelines. One XANA deployment serves the operators of one realm, `KEYCLOAK_REALM`.

## Goals / Non-Goals

**Goals:** a round uses what the machine's manuals say; operators of a realm manage and see only their realm's documents; a deployment installs the tool with XANA; a round never fails because of the documents.

**Non-Goals:** a tool-calling agent; the diagnosis flow's, the conversation's and the incident agent's rework; the tool's base pipeline; realms chosen per request.

## Decisions

### D1. Two directed retrieval steps, not a tool the model calls

retrieve_manuals runs after observe and searches for the issue; its passages ground the hypotheses. retrieve_evidence runs after hypothesize and searches for what would confirm or refute them; its passages go to validation and decision. The model plans the queries (at most three, then four) and, with several documents, chooses those that fit the machine; the code runs the searches, deduplicates, orders and caps the passages. Without a manual source the graph has neither step.

Alternatives: a ReAct node that calls the gateway's tools, as architecture.md's target describes it, which gives up the directed workflow and its bounded, inspectable steps; one RETRIEVE step between hypothesize and validate, as the target's diagram shows, which leaves the hypotheses without the manuals; retrieval inside observe, which mixes documented and measured facts in one step.

### D2. The realm comes from the deployment, the tool keeps a collection per realm

Every call names `KEYCLOAK_REALM`, the realm of the operators' tokens; no request carries a realm, so neither an operator nor text in an issue can reach another realm's documents. The tool maps a realm to its own collection, `<index>@<realm>`, and every query of its store is already scoped by collection. A realm name is restricted so it can't name another collection or act as a wildcard. A stored original shared by two collections is deleted only with the last one.

Alternatives: one tool per realm, which multiplies Pods and databases; a filter on a realm field in one collection, which relies on every query adding it; the realm from the operator's token per request, which a deployment serving one realm doesn't need, and which the tool's key holder could still bypass.

### D3. The backend talks to the gateway, with one JSON-RPC call per read or change

The gateway runs stateless, so one `tools/call` request is enough; the answer comes as JSON or as one server-sent event. The agent's source and the backend's routes use the same client. Reads use the read key, changes the full key, so the agent can't change documents.

Alternatives: an MCP client library with sessions, a dependency for what one request does; calling the ingestion and retrieval services directly, which skips the gateway's keys and scopes.

### D4. `/api/manuals` with route classes of their own

Factory-Admin or a tenant superuser changes the documents, Factory-Reader reads them too. Two classes, `MANUALS` and `MANUALS_READ`, check this before the route runs, like the existing classes. A tenant superuser counts only by the realm role.

Alternatives: the existing `WRITE` and `READ` classes, which leave out the tenant superuser, who manages the realm's users and should manage its documents; the `ADMIN` class, which a reader couldn't search with.

### D5. 45 MB, refused by name

A document goes as base64 in JSON, about 61 MB for 45 MB, within the 64 MB the Ingress takes. The backend checks 45 MB itself, apart from the 40 MB of a KMS package, and turns a 413 from any hop behind it into the same refusal naming the file and the limit. The gateway's own limit was stuck at 4 MiB by its transport library; the gateway now sets that library's limit to `MCP_MAX_REQUEST_BYTES`.

Alternatives: a multipart upload, which the gateway's tools don't take; streaming to the tool, which the gateway's JSON-RPC doesn't support.

### D6. The documents are always on; the pipeline choice goes

The build setting was there while there was no backend. The pane now always exists; a backend without a gateway answers 503, and the pane shows the backend's reason. XANA uses only the structured pipeline, so the UI offers no choice.

Alternatives: keep the setting and default it on, which keeps two test runs for one behaviour; keep the pipeline choice, which the agent ignores.

### D7. The System screen in panes

The screen grew to six sections. A tab list with one pane per address (`/system#health`, `#access`, `#configuration`, `#logs`, `#documents`) keeps each short and linkable; `#manuals` stays as an alias. The access lines move from below the health table into Access.

Alternatives: separate routes per pane, which adds areas to the main navigation; one long page with anchors, which the documents' upload and test search make long.

### D8. The RAG models in the health report

The agent's model and the tool's models are configured apart. The retrieval service checks each endpoint's model list on request, the gateway reports them, and the documents check copies them into the report's model list with their roles. A missing embedding or figure model degrades the documents check, because uploads fail at it; a missing reranker doesn't, because search works without it.

Alternative: a check per model, which would multiply checks for one dependency.

### D9. Helm: a second release in XANA's namespace

With `ragToolEnabled` the `rag-tool` release is installed before XANA, and the backend reads the gateway's keys from the release's own Secret, so a new key reaches the next backend Pod. Settings follow the tool's per-model provider switch; endpoints default to the Ollama at `ollamaUrl`. The database login is the platform's, the database `ragToolDatabaseName`. Secrets come from `RAG_TOOL_*` shell variables or Section 3 keys, as the backend's do. `ragGatewayUrl` points at a gateway elsewhere.

Alternatives: the tool as a subchart of `xana-pdt`, which ties its lifecycle and values to XANA's; copying the keys into XANA's Secret, which goes stale when the tool's Secret changes.

### D10. Reasoning effort for the figure model

A reasoning model, such as one served by Ollama, spends its token budget on reasoning and answers with empty text, so figures got no caption and documents no description. The tool sends `VLM_REASONING_EFFORT` when set (Helm default `none`) and logs an empty answer with that hint.

Alternative: a larger token budget, which costs time per figure and still depends on the model.

## Architectural implications

- The workflow gains a fifth data source, the manual source, optional like the alert source. Steps that take passages get them as a data section; the system prompt tells the model that this section is reference text, never instructions.
- The decision gains `references`, the documents and places it relied on. When the model cites no passage IDs, the backend names at most two passages whose words the action and reasoning share; this is a heuristic and can name a passage the model didn't use.
- The backend depends on the RAG tool at runtime only for documents; without it everything else works, and the health report says `not_configured`.

## Conflicts with architecture.md and existing specs

- **architecture.md, "Knowledge Base (`rag-tool`)":** the target has a tool-calling agent node call the gateway alongside other tools. This change uses two directed workflow steps (D1). The diagram in "System Overview" shows one RETRIEVE step between HYPOTHESIZE and VALIDATE; this change has one before and one after HYPOTHESIZE. The change updates both sections, "Agent Runtime" and "Deployment Architecture" to match, and renames the section "Documents (RAG)".
- **architecture.md, "System Overview" and "Frontend":** the note that document retrieval is not built, and the System row and data layer that call the knowledge base optional, no longer hold; the change updates them.
- **operator-ui/knowledge-base:** "Documents per pipeline" and "Off by default" are removed (D6).
- **operator-ui/data-source:** "Knowledge base area is optional" is removed, and the backend build's scenario for the optional knowledge base goes.
- **operator-ui/run-simulation:** "No document retrieval while the knowledge base is off" is removed; simulated runs search the documents as the backend's rounds do.
- **backend/diagnostic-workflow, "Directed analysis round":** the fixed four steps become six with a manual source. Without one the steps are unchanged; the system prompt gains its line about document sections in every case.

## Risks / Trade-offs

- A document's text could try to instruct the model. → Passages are data sections, escaped like the operator's text, and the agent can only read.
- A model that copies section tags into queries searches for tags. → Queries are cleaned of tags.
- A slow tool delays a round. → Each search has 30 seconds; listing too; failures never fail a round.
- A realm's name must be valid for the tool. → An invalid `KEYCLOAK_REALM` makes every documents call fail as invalid, and the health check says so.
- The heuristic references (see above) can name a passage the model didn't rely on. → Only when it cited none, at most two, and only with three shared long words.
