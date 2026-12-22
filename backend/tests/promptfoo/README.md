# The agent with the real language model (promptfoo)

Unit tests run the agent with a scripted model. These suites run it with the real one, to choose and check the
model: which tools the incident agent uses, which queries the retrieval plans, and whether the validation keeps
its scoring rules and the choice of documents gives its reasons.

| Suite | Config | Cases |
|---|---|---|
| Incident agent: tools and prepared messages | `promptfooconfig.yaml` | `tool_selection_cases.yaml` |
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
