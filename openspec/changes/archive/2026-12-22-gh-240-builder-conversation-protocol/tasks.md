## 1. Close outcomes and withdrawing a request (backend)

- [x] 1.1 The operator's close takes `resolved`, `withdrawn`, `rejected`, `failed`, `timed_out` and `escalated`; `not_resolved` is sent and recorded as `failed`; `superseded` and other outcomes are refused. Verified by `backend/tests/test_conversation.py` (`test_close_with_an_outcome_stops_the_run` for each outcome and `not_resolved`, `test_superseded_is_not_the_operators_to_choose`) and `backend/tests/test_close_outcomes.py` (`test_the_new_outcomes_are_sent_and_recorded` with `withdrawn` and `failed`, `test_other_outcomes_are_refused_before_sending`) for "Each outcome on a real dataspace", "An earlier client's outcome", "Superseded" and "Unknown outcome"; `test_closing_while_the_builder_escalated_is_refused` in `test_close_outcomes.py` covers "Machine builder escalated". The close as `escalated` is checked by `backend/tests/test_close_outcomes.py::test_escalated_from_open_sends_escalate_then_close`, as `test_close_with_an_outcome_stops_the_run` covers the other five.
- [x] 1.2 Recording the machine builder's close maps `not_resolved` to `failed`. Verified by a test that is added to `backend/tests/test_conversation.py` for "Record a close as not resolved".
- [x] 1.3 `cancel` withdraws one of the operator's open requests and the conversation goes on. Verified by `test_cancel_withdraws_an_open_request_and_the_conversation_goes_on` ("A named request", an unknown ID for "Not an open request") and `test_cancel_without_an_open_request_is_refused` ("Nothing to withdraw") in `backend/tests/test_conversation.py`; tests are added for "The only open request", "Several and none named", the support request and an answered request under "Not an open request", and "While the machine builder escalated".

## 2. Support request (backend)

- [x] 2.1 The preflight's reason for another run state speaks of a support request. Verified by `backend/tests/test_escalation.py::test_reason_in_another_state`.
- [x] 2.2 The `escalate` step holds `conversation_id`, `message_id` and `files_message_id`. Verified by `backend/tests/test_escalation.py::test_a_retry_records_what_the_first_attempt_sent` ("The gateway's IDs", after a retry); a test is added for a first attempt that succeeds.

## 3. Incident agent

- [x] 3.1 Acts by the conversation's state, the refusal told to the model. Verified by `backend/agent/tests/test_conversation.py` (`test_while_the_machine_builder_escalated_only_inform_and_request_are_prepared`, `test_a_refusal_tells_the_model_why`, `test_the_operator_who_escalated_may_deescalate_and_close_but_not_escalate_again`, and `test_protocol_tools_only_suggest` for "Nothing to de-escalate"); a test is added for "Closed".
- [x] 3.2 Only the protocol's outcomes, `resolved` when none is named. Verified by `test_a_close_with_an_outcome_outside_the_protocol_is_refused` in `backend/agent/tests/test_conversation.py`; a test is added for "No outcome named".
- [x] 3.3 One message of a kind per turn and the answer when the calls run out. Verified by `test_one_message_of_a_kind_per_turn_and_the_answer_names_what_was_prepared` and `test_the_same_send_inform_twice_gives_one_suggestion` in `backend/agent/tests/test_conversation.py`; a test is added for "Nothing prepared".
- [x] 3.4 `show_messages` in the answer of `POST /api/agent/ask/{run_id}`. Verified by `backend/tests/test_conversation.py` (`test_the_agent_can_have_the_messages_shown` for inbox and outbox, `test_asking_sends_nothing_and_is_kept` for "Neither"); a test is added for a turn that opens both, the later one winning.
- [x] 3.5 The prompt explains the states, the outcomes and direct contact. Verified by the incident agent suite's cases for "Giving up", "The machine builder can't fix it" and the three cases in `direct_contact_machine_builder`, and the message preparation suite's case for "A call", run once against the configured model with the measured results in the Pull Request. Measured with gemma4 on Ollama: the three `direct_contact_machine_builder` cases and "A call" pass; "Giving up" and "The machine builder can't fix it" fail, the model answering without preparing the close.

## 4. Model test suites

- [x] 4.1 The incident agent suite passes the conversation state with each message and adds the machine builder's escalation for `direct_contact_machine_builder`; 41 cases; `sent` in the result. Verified by reading `backend/tests/promptfoo/conversation.py` and `tool_selection_cases.yaml`, and by a test added to `backend/tests/` that a case in that state gets the escalation as its last message.
- [x] 4.2 The message preparation suite `backend/promptfooconfig_prepare.yaml` with `backend/tests/promptfoo/prepare_cases.yaml` (11 cases), listed in `backend/tests/promptfoo/README.md`. Verified by running it once against the configured model, with the result in the Pull Request. Measured with gemma4 on Ollama: 10 of 11 ("Closing on request" failed); the incident agent suite 29 of 41, retrieval 6 of 6, diagnosis 13 of 13.
- [x] 4.3 The gate runs all four suites. Verified by `backend/tests/test_promptfoo_gate.py::test_every_suite_is_run`.

## 5. Dataspace stub and the end-to-end test

- [x] 5.1 The stub keeps the protocol's validity and state rules and lets the test answer as the machine builder. Verified by `backend/tests/test_dataspace_stub.py` (`test_a_wrong_secret_gets_no_token`, `test_a_support_request_opens_a_conversation_and_the_builder_answers`, `test_while_the_builder_escalated_only_it_closes_or_deescalates`, `test_the_validity_and_state_rules`, `test_a_closed_conversation_refuses_more`, `test_the_builder_cannot_answer_before_anything_was_sent`).
- [x] 5.2 The compose profile `dataspace`, documented in `backend/README.md` and `frontend/README.md`. Verified by `docker compose -f backend/compose.yaml config --profiles` listing `dataspace`, and by "Without the profile": `docker compose -f backend/compose.yaml config --services` without it doesn't list the stub.
- [x] 5.3 The step "A support request over the dataspace, the machine builder answering by the protocol" in the Backend workflow's `integration` job runs `frontend/e2e/backend/dataspace.spec.js` ("a support request goes out as inform and request; the machine builder answers, escalates and closes by the protocol"), and `backend.spec.js` skips its no-dataspace test there. Verified by the job passing in the Pull Request.

## 6. Conversation in the UI

- [x] 6.1 The thread starts with the support request. Verified by `frontend/tests/incidents/conversation.test.jsx` ("a conversation nobody answered yet shows the support request and the data that went with it", and the escalation test that checks the support request comes before the policy check).
- [x] 6.2 Act labels, "Withdraw a request" only with an open request, its choice, and the acts while the machine builder escalated. Verified by `conversation.test.jsx` ("an open conversation offers inform, request, direct contact and close; withdrawing only with an open request of yours; grant and deny only with a pending request") and `frontend/e2e/scenarios.spec.js` ("support request, then a request of the operator withdrawn: the protocol's cancel, the conversation goes on").
- [x] 6.3 The close outcomes with their explanations, the recorded close's outcomes with superseded, a stored `not_resolved` as "Failed". Verified by `conversation.test.jsx` (the outcome options and the close tests with "Escalated" and "Failed"); tests are added for "Outcomes of a recorded close" and "An earlier outcome".
- [x] 6.4 Suggestions until the machine builder writes. Verified by `conversation.test.jsx` ("the latest suggestions show until the machine builder writes again").
- [x] 6.5 The agent opens the messages. Verified by `frontend/tests/incidents/mailbox.test.jsx` ("asking the incident agent for the sent messages opens the outbox"); a unit test of the backend data source is added for "The agent shows the messages".

## 7. Messages bar, dialog and IDs

- [x] 7.1 The bar and dialog from every tab and after the run stopped, by direction, without the agent's chat. Verified by `mailbox.test.jsx` ("messages are sorted by direction; the support request is the first sent; the agent chat is neither", "the whole conversation is readable from the diagnostics tab and after the run was stopped") and `frontend/e2e/scenarios.spec.js` ("the messages with the machine builder open from every tab and fit a narrow window").
- [x] 7.2 New messages per conversation, kept across reloads, and the tab's unread count. Verified by `mailbox.test.jsx` ("a new message is counted until it is read, and stays read after a reload"); a test is added for "Answered".
- [x] 7.3 The dataspace's IDs with copy buttons, the delivery list's request ID, none for a recorded close. Verified by `mailbox.test.jsx` ("the whole conversation is readable …" for the IDs and the copy, "a request sent before its ID was kept shows the one of the delivery list; a recorded close has no ID").
- [x] 7.4 The messages of a past incident. Verified by `frontend/tests/history/history.test.jsx` (the outbox of an escalated incident); a test is added for "Never escalated".
- [x] 7.5 Keyboard and contrast of the dialog. Verified by `frontend/e2e/accessibility.spec.js` ("messages with the machine builder").

## 8. Run view, dashboard, Dataspace page and copying

- [x] 8.1 The support request dialog, step and waiting panel. Verified by `frontend/tests/incidents/runView.test.jsx` (the escalation tests with "Send a support request to the machine builder", "Send request", "A support request is not possible." and "Support request ESC-… sent"), `frontend/e2e/backend/backend.spec.js` ("a support request is not offered without a dataspace: the dialog gives the backend reason") and `frontend/e2e/accessibility.spec.js`; a test is added for the step's label and summary.
- [x] 8.2 Long machine IDs on the dashboard, in the run header and in a past incident's header. Verified by `frontend/e2e/layout.spec.js` ("a long machine ID stays inside its card and clear of the status badge: dashboard, active and past incidents").
- [x] 8.3 Copy a peer's name or ID. Verified by `frontend/tests/dataspace/dataspace.test.jsx` ("a peer's name and ID can be copied from its card and its heading (right click), and the ID selected") and `frontend/e2e/dataspace.spec.js` ("right click on a peer card copies its ID; the selected peer's ID can be selected as text").
- [x] 8.4 Copying without the Clipboard API. Verified by `frontend/tests/ui/clipboard.test.js` ("copies with the Clipboard API where there is one", "without the Clipboard API (plain HTTP) it copies a selected hidden field, and focus goes back", "when neither works it says so") and `frontend/e2e/dataspace.spec.js` ("without the Clipboard API, as on a platform served over plain HTTP, copying still works").

## 9. Demo

- [x] 9.1 The demo's support request IDs, withdrawal, opening the messages and wording. Verified by `frontend/e2e/scenarios.spec.js` ("support request, then a request of the operator withdrawn …"), `mailbox.test.jsx` (the demo's IDs, the outbox opened by a question) and `conversation.test.jsx` (the agent's "Support request ESC-2047 went to …"); a test is added that the mock refuses a withdrawal naming a message that isn't an open request.

## 10. Documentation

- [x] 10.1 `frontend/docs/data-interface.md` (`cancel`, the outcomes, `askAgent`'s `showMessages`, the outbox's `kind`) and the architecture.md sections named in the proposal describe the behaviour of the delta specs. Verified by reading them against the specs and grepping both for `not_resolved`, "Cancel escalation" and "Escalation is possible".

## 11. Decisions confirmed in review

- [x] 11.1 The backend refuses the operator's `deescalate` while the machine builder has escalated, before the gateway. Verified by `backend/tests/test_conversation.py::test_while_the_machine_builder_has_escalated_the_operator_cannot_deescalate` (409, the message, nothing sent; allowed again after the machine builder de-escalated), which fails without the check.
- [x] 11.2 The prompt and the code agree on one message of a kind per turn. Verified by the case "Two updates in one question go into one inform" in `backend/tests/promptfoo/prepare_cases.yaml`, run against the configured model with the result in the Pull Request, and by `test_one_message_of_a_kind_per_turn_and_the_answer_names_what_was_prepared`. Measured with gemma4 on Ollama: the case passes in each of 5 runs.
- [x] 11.3 The per-browser unseen count's keys are cleaned up in a later release: an issue is filed for 1.1.
