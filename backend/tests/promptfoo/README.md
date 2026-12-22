# The agent with the real language model (promptfoo)

Unit tests run the agent with a scripted model. These suites run it with the real one, to choose and check the
model: which tools the incident agent uses and which messages it prepares, whether it fills out a message to the
machine builder when asked and only then, which queries the retrieval plans, and whether the validation keeps its
scoring rules and the choice of documents gives its reasons.

| Suite | Config | Cases |
|---|---|---|
| Incident agent: tools and prepared messages | `promptfooconfig.yaml` | `tool_selection_cases.yaml` (41) |
| Incident agent: fills out the message to the machine builder when asked, and only then | `promptfooconfig_prepare.yaml` | `prepare_cases.yaml` (11) |
| Retrieval: queries from an issue, codes verbatim | `promptfooconfig_rag.yaml` | `rag_query_cases.yaml` |
| Diagnosis: validation scoring, choice of documents | `promptfooconfig_diagnosis.yaml` | `diagnosis_cases.yaml` |

From `backend/`, with the model reachable (the configs name gemma4 on Ollama; set `OLLAMA_URL`):

```bash
PROMPTFOO_PYTHON=.venv/bin/python PROMPTFOO_DISABLE_TELEMETRY=1 npx promptfoo eval -c promptfooconfig_rag.yaml
```

To compare models, add a provider entry with another `config` (`llm_provider`, `llm_model`, `ollama_url`) to a
config. As a gate: `XANA_PROMPTFOO=1 .venv/bin/pytest -m model tests/test_promptfoo.py` (pass rate
`XANA_PROMPTFOO_RATE`, default 0.99).

The providers build the model as the backend does (`app.config.get_llm`) and fake every data source; nothing
leaves the machine but the model calls. Cases are YAML; add them freely.

The two incident agent suites run one turn per case and report, as JSON, the tools used, the messages prepared
with their act and close outcome, the entities and alerts read, the reply, the messages opened on screen and
`sent`, always 0. Each earlier message of a case is passed with the conversation state it leaves, as the backend
passes it; a case with `conv_state: direct_contact_machine_builder` gets the machine builder's escalation as its
last message, so the agent may prepare only inform and request. The gate runs all four suites.
