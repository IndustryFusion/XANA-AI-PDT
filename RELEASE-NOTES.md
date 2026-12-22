# Release Notes

## v1.0.0-rc1

> **Needs DigitalTwin `v1.0.0-rc1`.** Install the platform from DigitalTwin's
> candidate first, then this candidate next to it. XANA is always released
> after the DigitalTwin release it needs, never before.

This is the first candidate of XANA-AI-PDT 1.0.0. XANA is the operator
interface of the IndustryFusion platform and a diagnostic agent: it observes
machine and process state through the platform's NGSI-LD context broker,
reasons over alerts with a structured language-model loop, and leads the
operator from an incident to a confirmed resolution, with the machine builder
when needed.

[`docs/digitaltwin-release`](docs/digitaltwin-release) says `v1.0.0`: the
DigitalTwin release this state of XANA needs. A tag of XANA is published only
if DigitalTwin has that release or, for a candidate like this one, one of its
candidates. DigitalTwin's project manual pairs each DigitalTwin release with
the newest XANA release whose file names a DigitalTwin release not newer than
it.

### What XANA does

- **Diagnosis as a critical judge.** A run observes what changed, plans checks
  for each hypothesis, runs them against the history and the entities, and
  judges by fixed scoring rules, with the semantic model's limits. The run view
  shows the steps, the hypotheses with their confidence and the decision, and
  leads to the operator's input.
- **Documents per realm (RAG).** Machine manuals and other documents are
  uploaded per realm to the RAG tool ("Documents (RAG)"). A diagnosis round
  retrieves passages from them, and the decision names the documents and pages
  it relied on.
- **The machine-builder conversation by the dataspace protocol.** A support
  request, messages at any time with an inbox, an outbox and a history, the
  protocol's close outcomes, and direct contact as an act of its own.
- **The incident agent.** It reads what the operator can read, of any
  machine. Models with tool calls use their own tool calls. It only prepares messages: the operator reviews, changes or discards
  them, and entity data goes out only after the operator confirms in a dialog
  which data goes to which machine builder.
- **The Flink area.** Panes for health, deployment and logs; a job's
  exceptions and restarts; KMS packages deployed from XANA, with the history of
  every KMS action.
- **Sign-in and user management.** Operators sign in on the platform's
  Keycloak page (Keycloak 26 in DigitalTwin 1.0), with one session per
  operator and roles checked on every route. A tenant superuser manages the
  realm's users and their roles in XANA.
- **Data and alerts.** The data explorer with the entities that refer to an
  entity, the platform's alerts, incidents and their history, and the
  dataspace connection.

### Images

A version tag publishes five images to `ghcr.io/industryfusion`, tagged with
the version: `xana-ai-pdt-backend`, `xana-ai-pdt-frontend`,
`rag-tool-ingestion-service`, `rag-tool-retrieval-service` and
`rag-tool-mcp`.

### Installation

[`helm/README.md`](helm/README.md#quick-start) describes the installation next
to the platform. Check out the tag `v1.0.0-rc1`: the charts `xana-pdt` and
`rag-tool` and the `production` environment name the images of that tag.
Every setting is described in
[`helm/environment/default.yaml`](helm/environment/default.yaml).

### Known limitation: answers of the language model

XANA's diagnosis and its incident agent use a local language model, gemma4 on Ollama, by default. Four test suites run the agent against a real model, with every data source faked (`backend/tests/promptfoo`, run on request with `XANA_PROMPTFOO=1`, not in CI). Measured for 1.0 with gemma4:

| Suite | Passed |
|---|---|
| Diagnosis judgments (validation, decision, documents) | 13 of 13 |
| Retrieval queries for the documents | 6 of 6 |
| Message preparation for the machine builder | 11 of 11 |
| Incident agent (reading data, preparing messages, the conversation's rules) | 58 of 62 |

The incident agent's four misses fall into three kinds:
- **The wrong close outcome (two misses):** it prepares a close, but with another outcome than the operator meant. For example, "the machine builder can't fix it" should be closed as failed, and a casual withdrawal as withdrawn.
- **Preparing when asked to wait:** a hedged suggestion ("maybe we should tell them…") gets a prepared message instead of a question back.
- **An indirect read:** it reads an adjacent machine through the links of the run's machine instead of directly. The answer is right; the suite counts it as a miss.

The agent never sends anything itself: every message is prepared for the operator, who reviews, changes or discards it, and entity data goes out only after the operator confirms in a dialog what goes to which machine builder. A larger or differently tuned model can be configured; the suites measure any configured model the same way.
