## 1. Observe

- [x] 1.1 Up to 12 entities, only the signals that changed in the window (all current values when none changed), the backend's 2-hour window. Verified by `backend/agent/tests/test_workflow.py` (`test_observe_machine_with_components`, `test_a_declared_double_is_a_signal_with_its_unit` for "Only what changed" and "Nothing changed"); a test is added for the 12-entity bound and one in `backend/tests/` that a backend round's observe step reports 2 h of history ("Backend window").
- [x] 1.2 Alerts of the machine and 4 related entities, weighted by age alone, the weights explained to hypothesize. Verified by `backend/agent/tests/test_workflow.py` (`test_weight_is_the_alerts_age_bucket` for "Age" and "Unknown age", `test_alerts_are_read_for_the_first_five_entities_only` for "Many related entities") and the existing alert tests for the other scenarios of "Active alerts as evidence".

## 2. Validation

- [x] 2.1 Baseline, plan with rationale and what was collected, per-hypothesis and per-round bounds. Verified by `backend/agent/tests/test_validation.py` (`test_the_judge_sees_the_baseline_the_rationale_the_limits_and_the_rules`, `test_the_plan_is_told_what_was_collected_already`) and `backend/agent/tests/test_workflow.py` (`test_validation_checks_are_bounded`, `test_validation_gives_verdicts_and_notes_in_order`); a test is added for "Baseline cannot be read".
- [x] 2.2 Scoring rules in the prompt, cited evidence replacing the proposal's, an empty citation staying empty. Verified by `test_the_judge_sees_the_baseline_the_rationale_the_limits_and_the_rules` and `test_the_judges_cited_data_replaces_the_proposed_evidence` in `test_validation.py`; a test is added for "Nothing cited".
- [x] 2.3 Caps on the answer, 0.30 without any evidence, unassessed hypotheses inconclusive, removal below 0.20. Verified by `test_the_caps_of_the_scoring_rules`, `test_a_model_above_its_verdicts_cap_is_held_to_it_and_a_weak_hypothesis_is_dropped` and `test_without_any_evidence_no_hypothesis_rises_above_030` in `test_validation.py`; a test is added for "Not assessed".
- [x] 2.4 The semantic model's limits for up to 12 pairs, 5 seconds each, the backend's ontology as the source. Verified by `test_the_judge_sees_the_baseline_the_rationale_the_limits_and_the_rules` ("A range") and `test_an_unreachable_semantic_model_leaves_the_limits_empty` in `test_validation.py`; a backend test is added that a round's judge gets the limits the ontology gives for the run's operator.

## 3. Retrieval

- [x] 3.1 Each searched document with its criterion and reason, `only` and `all`. Verified by `backend/agent/tests/test_retrieve.py` (`test_the_chosen_documents_restrict_both_searches`, `test_a_choice_of_no_known_document_searches_all`, `test_one_document_is_searched_without_asking_the_model_which`), with assertions on the selection added to the last two.

## 4. Decision

- [x] 4.1 The model's root cause, action and reasoning in every round, the highest validated confidence, the fixed request below the threshold, the hypothesis ID only for a matching title, nothing validated. Verified by `backend/agent/tests/test_workflow.py` (`test_low_confidence_still_decides_and_asks_for_more_information`, `test_sufficient_confidence_proposes_a_resolution`, `test_the_model_names_the_root_cause_and_the_confidence_is_the_highest_validated`) and `backend/tests/test_restart.py`; tests are added for "Root cause of a hypothesis" and "Nothing validated".
- [x] 4.2 Past incidents of this machine only. Verified by `backend/tests/test_incidents.py` (`test_the_decision_names_the_past_incidents_of_this_machine_only`) in the backend CI job with the database.
- [x] 4.3 Rejected diagnoses in the decision prompt. Verified by `test_rejected_diagnoses_reach_the_decision_and_another_cause_is_chosen` and `test_rejected_twice_keeps_both` in `test_workflow.py`, with an assertion added that the decision prompt lists the rejected root cause and its reason.

## 5. Incident agent

- [x] 5.1 A repeated call with the same arguments isn't run again. Verified by a test added to `backend/agent/tests/test_conversation.py` that a scripted model calling `send_inform` twice with the same text gets one suggestion.
- [x] 5.2 The prompt's rules for acting on requests. Verified by the incident agent suite (`backend/tests/promptfoo/tool_selection_cases.yaml`), which has cases for each rule (prepare at once, data first, two messages in one question, the close outcomes, a statement without a request), run once against the configured model with the measured results in the Pull Request.

## 6. Model test suites

- [x] 6.1 Three suites with their providers and cases: `backend/promptfooconfig.yaml` with `tool_selection_cases.yaml` (38 cases), `backend/promptfooconfig_rag.yaml` with `rag_query_cases.yaml` (6), `backend/promptfooconfig_diagnosis.yaml` with `diagnosis_cases.yaml` (13), all data sources faked. Verified by reading the providers in `backend/tests/promptfoo/` and by running each suite once against the configured model (gemma4 on Ollama): incident agent 26 of 38, retrieval 6 of 6, diagnosis 12 of 13, in the Pull Request.
- [x] 6.2 The gate `backend/tests/test_promptfoo.py`: skipped without `XANA_PROMPTFOO`, a suite below `XANA_PROMPTFOO_RATE` (default 0.99) fails with the count, errors count as failures. Verified in CI, without a model, by `backend/tests/test_promptfoo_gate.py` with a fake promptfoo (skip, default and set rate, an error counts as a failure, 37 of 38 fails with the count, no result fails). The real-model results of `XANA_PROMPTFOO=1 pytest -m model tests/test_promptfoo.py` are reported in the Pull Request as measured, without a claim to the rate; the incident agent suite reaching it is a goal of the incident agent's rework. Measured with gemma4: the gate fails the incident agent suite (24 of 38) and the diagnosis suite (12 of 13) with their counts, and passes retrieval (6 of 6).

## 7. Run view

- [x] 7.1 Header on one line, long issue cut with its tooltip, the meta line. Verified by `frontend/tests/incidents/runView.test.jsx` ("run header") and `frontend/e2e/layout.spec.js` ("an issue with a long IRI stays inside its card in the list and in the run view, at any width").
- [x] 7.2 Step badges, one-line summaries, details with the step's lists, why documents were chosen, removed hypotheses, documents of a decision. Verified by `runView.test.jsx` ("live step feed" and "the manuals in the feed": `the documents step says which documents were chosen and why`, `the validation names the hypotheses it removed`, `a decision names the places in the manuals it relied on`); a test is added for the summaries of observe, hypothesize, validate and decide and for "No steps yet".
- [x] 7.3 Hypothesis cards with bar and colour, the decision card with highlighted action and documents, hidden while asking for more information. Verified by `runView.test.jsx` ("hypotheses and decision").
- [x] 7.4 The panels "Insufficient confidence" and "Did this solve the problem?", the operator's input last, "Your input is needed". Verified by `runView.test.jsx` ("operator input at the end of the run", "state panels") and `frontend/e2e/scenarios.spec.js` (happy path, low confidence, "the input panel comes last, below the decision, and the header button scrolls to it", rejected resolution, "when a proposed resolution did not help, the machine builder can be contacted"); tests are added for "Confirm with a note" (the note reaches the data source) and "Close without a resolution".
- [x] 7.5 The tabs "AI Diagnostics" and "Incident Agent". Verified by `frontend/tests/incidents/conversation.test.jsx` and `frontend/e2e/incidents.spec.js`.
- [x] 7.6 Keyboard and contrast of the new panels. Verified by `frontend/e2e/accessibility.spec.js` (run states and the keyboard-only test).

## 8. Lists, theme and demo

- [x] 8.1 Long issues in the lists of open runs and past incidents, long values in the detail. Verified by `frontend/e2e/layout.spec.js` for the open runs list; a test is added for the history list and the detail.
- [x] 8.2 Dark by default, "system" kept. Verified by `frontend/tests/ui/theme.test.jsx` and `frontend/e2e/accessibility.spec.js` ("theme choice applies immediately and survives reload").
- [x] 8.3 The mock plays the agent's steps, the chosen documents and the low-confidence answer. Verified by `frontend/tests/data/runEngine.test.js` and `frontend/e2e/scenarios.spec.js` (low confidence) and `frontend/e2e/incidents.spec.js` (a run searches the documents).

## 9. End-to-end through the backend

- [x] 9.1 `frontend/e2e/backend/backend.spec.js` follows the new panels (it still uses "The agent needs more information", "Your clarification", "Submit clarification", "Confirm the proposed resolution", "Reject…" and "Escalate to machine builder…"), and checks that a backend round below the threshold shows "Insufficient confidence" without a decision card. Verified by the Backend workflow's `integration` job.

## 10. Documentation

- [x] 10.1 architecture.md's sections named in the proposal, `backend/README.md` (alert weights), `backend/agent/README.md`, `frontend/README.md` and `backend/tests/promptfoo/README.md` describe the behaviour of the delta specs. Verified by reading them against the specs and grepping for "half", "similar incidents" and "Escalate to machine builder".

## 11. Decisions confirmed in review

- [x] 11.1 The decide step refuses a root cause the operator rejected, after the model's answer, matched as shown to the operator. Verified by `backend/agent/tests/test_workflow.py::test_a_decision_that_names_a_rejected_root_cause_is_not_committed` (a scripted model that repeats it, at confidence 0.9) and `test_a_new_root_cause_after_a_rejection_is_proposed`.
- [x] 11.2 The intended behaviour at the default threshold and of the 0.30 cap is covered by tests. Verified by the decide and caps tests in `backend/agent/tests/test_workflow.py` and `test_validation.py` for the two scenarios added.
