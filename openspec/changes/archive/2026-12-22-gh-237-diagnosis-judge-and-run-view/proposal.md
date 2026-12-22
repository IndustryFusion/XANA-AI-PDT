Issue: #237

## Why

With documents in a round, the diagnosis still has gaps that a real language model exposes. Validation is too generous: a hypothesis can be confirmed by its own evidence field, absence of evidence can raise a score, and nothing ties a score to the data checked. Observe passes every current value, also those that didn't change, and an alert's weight mixes age and severity. Below the threshold, decide asks a free-form question, and past incidents of other machines of the same type are mixed in. Unit tests use scripted answers only, so a prompt change that a real model misreads goes unnoticed. And the run view puts the operator's panel between the steps, so what the operator must do is easy to miss.

## What Changes

- **Validation as a critical judge.** Four phases: a baseline of the last 2 hours in 5-minute buckets of the attributes that changed; planned checks, at most 2 history queries and 1 entity lookup per hypothesis (6 and 3 per round), each with what would confirm and what would refute it; their execution; a judgment by fixed scoring rules (contradicting data at most 0.10, no related evidence 0.30, weak 0.50, a corroborating trend 0.75, independent confirmation 0.90). A hypothesis's own evidence field never counts, absence of contradiction earns nothing, and the judge lists the values it relied on. The caps of the verdicts also hold on the model's answer; without any collected evidence nothing rises above 0.30. A hypothesis below 0.20 is removed and listed.
- **The semantic model's limits go to the judge.** The limits and allowed values of the observed attributes, read from the ontology as the run reads everything else, next to the signals and the passages.
- **Documents chosen for a reason.** Each document chosen for retrieval records its criterion (machine or issue) and the matching words; the run view shows them.
- **Observe weighs what changed.** Up to 12 entities, 2 hours of history in the backend's rounds, only the signals that changed (all current values when none changed). Alerts of the machine and four related entities are weighted by age alone: 1.0 under an hour, 0.7 under a day, 0.3 under a week, 0.1 older.
- **Decide in the model's words.** The model always names the root cause in its own words, the action and the reasoning, given the past incidents of this machine only and the diagnoses the operator rejected. The run's confidence stays the highest validated one. Below the threshold the run asks, with a fixed text, for more information or for a support request; the separate question prompt is gone.
- **Incident agent.** A repeated tool call with the same arguments isn't run again. Its prompt names the close outcomes, says when to prepare a message at once and when to ask first, and keeps the diagnosis out of other answers.
- **Model test suites.** Three suites run the agent against a real model with faked data sources: the incident agent's tool choice and prepared messages (38 cases), retrieval queries with error codes verbatim (6 cases), and the diagnosis judgments with the choice of documents (13 cases). A gate runs them with `XANA_PROMPTFOO=1` and requires a pass rate, `XANA_PROMPTFOO_RATE`, 0.99 by default.
- **Run view.** One card per run with its header on one line; the steps as coloured badges with a one-line summary and "Show details"; the hypotheses as cards with a confidence bar; the decision with its root cause and highlighted action, hidden while the run asks for more information; and the operator's panel last, with "Your input is needed" in the header, which scrolls to it and moves the focus there. New panels: "Insufficient confidence" (Provide more info, Contact machine builder, Close) and "Did this solve the problem?" (Yes: an optional note, then Confirm & close incident; No: what is still wrong and files, then Analyse again or Contact machine builder). Escalated runs show the tabs "AI Diagnostics" and "Incident Agent".
- **Look and lists.** XANA starts in the dark theme; a choice, "system" included, is kept. A long IRI in an issue stays inside its card in the lists of open runs and past incidents.
- **Demo.** The mock source plays the agent's real step sequence, without a similar-incidents step, and its low-confidence run answers as the agent does.
- **BREAKING** for a reader of the decide step: a decide step below the threshold now holds a root cause, an action and the reasoning too, and its hypothesis ID is empty when the root cause matches no hypothesis's title. The run view's panel titles and button labels change.

## Out of Scope

- The conversation with the machine builder by the dataspace protocol: a later change.
- The incident agent's rework: a later change. This change only adds the guard against repeated calls and the prompt fixes the suites found.
- Running the model test suites in CI: they need a reachable model and run on request.

## Capabilities

### New Capabilities

- `backend/model-test-suites`: the suites that run the agent against a real language model, and their gate.

### Modified Capabilities

- `backend/diagnostic-workflow`: observe with changed values and age-weighted alerts, the validation's phases, scoring rules, caps and limits, documents chosen for a reason, decide in the model's words with this machine's past incidents, the rejection round.
- `backend/conversation-agent`: a repeated call isn't run again; how the agent acts on a request.
- `operator-ui/run-view`: header, step feed, hypotheses, decision, panels, the operator's input last, why documents were chosen, removed hypotheses.
- `operator-ui/machine-builder-conversation`: the tab names.
- `operator-ui/run-simulation`: the agent's real steps and its low-confidence answer.
- `operator-ui/visual-system`: dark by default.
- `operator-ui/active-incidents`: long issues in the list.
- `operator-ui/incident-history`: long issues in the list and the detail.

## Impact

- `backend/agent` (observe, validate, decide, retrieve, schemas, prompts, the incident agent, the scripted model), `backend/app/main.py` (2-hour window, the ontology as the limit source), `backend/tests/promptfoo` and three suite configs, `backend/tests/test_promptfoo.py`, `frontend/src` (run view, step feed, analysis, panels, lists, theme, mock scenarios), frontend unit and end-to-end tests.
- Affected sections of architecture.md: "Frontend (`frontend/`)" (Active incidents row, run states table, themes in `src/ui/`), "Agent Runtime (`agent/xana_agent/`)" (the node table for observe, validate and decide, "Confidence gate", "Rounds", "Conversation agent"), "Memory Layer (`app/memory/`)" (what the decision reads of `similar()`), and "Key Design Decisions" ("Confidence-gated decisions"). The design names where the change departs from them.
