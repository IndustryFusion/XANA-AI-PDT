Issue: #240

## Why

The conversation with the machine builder used the dataspace protocol's words loosely. "Escalate" meant two things: sending the incident to the machine builder at all, and the protocol's escalation to direct contact. The operator's `cancel` closed the whole conversation as withdrawn, while the protocol's `cancel` withdraws one request and the conversation goes on. The close outcomes offered `not_resolved`, which the protocol doesn't know, and not `withdrawn` or `failed`, which it does. The incident agent didn't know the conversation's state, so it prepared acts the protocol refuses. And the messages could be read only in the "Incident Agent" tab while the run waited for the machine builder. Nothing tested the conversation end to end against a gateway that keeps the protocol's rules.

## What Changes

- **A support request, not an escalation.** Contacting the machine builder is a support request: the data goes out first, then the request, in one normal (open) conversation. The dialog is "Send a support request to the machine builder" with "Send request"; the step is "Support request"; the waiting panel says "Support request ESC-… sent". Escalating is the separate act "Request direct contact". The preflight's reason for a run in another state speaks of a support request.
- **The protocol's close outcomes.** The operator closes with `resolved`, `withdrawn`, `rejected`, `failed`, `timed_out` or `escalated`. `not_resolved` is still accepted from earlier clients and is sent and recorded as `failed`; a stored `not_resolved` is shown as "Failed". A close recorded for the machine builder can also be `superseded`.
- **cancel withdraws a request.** `cancel` withdraws one of the operator's own open requests (chosen by `in_reply_to`, implied when there is exactly one); the conversation goes on. Without an open request it is refused. The UI offers it as "Withdraw a request", with a choice of the request, only while one is open.
- **Only the machine builder ends its escalation.** While the machine builder has escalated, the backend itself refuses the operator's close and de-escalation (`conflict`), before anything goes to the gateway.
- **The incident agent keeps the protocol.** It prepares only the acts the conversation's state allows and only the protocol's close outcomes, and is told why when it tries another. It prepares at most one message of a kind per turn. A call, a meeting or a visit is direct contact. When its calls run out, its answer names what it prepared. Asking it for the received or sent messages opens them on screen (`show_messages` in the answer of `POST /api/agent/ask/{run_id}`).
- **The gateway's IDs.** The support request's step holds the conversation ID, the request's message ID and the data message's ID. The UI shows the conversation and message IDs in the messages dialog, each with a copy button.
- **The messages at any time.** A bar "Messages with <machine builder>" with Inbox, Outbox and History opens the messages from every tab and in every state of an escalated run, and in a past incident's detail. The machine builder's messages not yet seen in this browser are counted per conversation and remembered across reloads. The thread starts with the support request and the data sent with it. Suggestions of the incident agent go away once the machine builder writes after them.
- **Copying.** A peer's name or ID can be copied from the Dataspace page (context menu on the card and on the selected peer's heading). Copying works without the Clipboard API, as on a platform served over plain HTTP.
- **Long machine IDs** stay inside their card on the dashboard's incidents tile and in the run header, also in a past incident's detail.
- **Model test suite.** A fourth suite checks that the incident agent fills out the message when asked and only then (11 cases); the incident agent suite gains three cases for a conversation the machine builder escalated (41 cases). The gate runs all four.
- **A dataspace stub for tests.** A stub of the gateway and its identity provider keeps the protocol's validity and state rules; the local environment starts it with the profile `dataspace`. An end-to-end test runs a support request over it in the Backend workflow.
- **BREAKING** for a client of `POST /api/agent/conversation-act/{run_id}`: `cancel` no longer closes the conversation; it needs an open request of the operator. The close outcome `withdrawn` is accepted and `not_resolved` is recorded as `failed`. For a reader of the conversation's labels in the UI: the dialog, step, panel and act labels change.

## Out of Scope

- Any change to the dataspace's message protocol or gateway API; the change follows `protocol.md` of the dataspace repository as it is.
- Using the dataspace stub for anything but tests.
- Running the model test suites in CI: they need a reachable model and run on request.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `backend/conversation`: the protocol's close outcomes, `not_resolved` read as `failed`, `cancel` as the withdrawal of a request, recording a close as `failed`.
- `backend/escalation`: the preflight's reason speaks of a support request; the step holds the gateway's IDs.
- `backend/conversation-agent`: acts by the conversation's state, one message of a kind per turn, direct contact, the outcomes, the answer when its calls run out, opening the messages.
- `backend/model-test-suites`: four suites, 41 incident agent cases, the message preparation suite.
- `backend/local-environment`: the optional dataspace stub.
- `operator-ui/machine-builder-conversation`: unseen messages per conversation, the thread from the support request, the act labels and withdrawing a request, suggestions that follow the conversation, the agent opening the messages, the outcomes, the messages dialog with its IDs.
- `operator-ui/run-view`: the support request dialog, step and waiting panel; a long machine ID in the header.
- `operator-ui/incident-history`: the messages of a past incident; a long machine ID in the detail's header.
- `operator-ui/dashboard`: a long machine ID in the incidents tile.
- `operator-ui/dataspace`: copying a peer's name or ID.
- `operator-ui/visual-system`: copying without the Clipboard API.
- `operator-ui/run-simulation`: the simulated support request and withdrawal, opening the messages.
- `operator-ui/data-source`: the unavailable support request on a backend without a dataspace; `askAgent` answers `showMessages`.

## Impact

- `backend/app/runs/conversation.py` (outcomes, `cancel`, `show_messages`), `backend/app/runs/manager.py` (the step's IDs), `backend/app/runs/escalation.py` (reason), `backend/app/api/runs.py`, `backend/agent/xana_agent/conversation/` and its prompt, `backend/sample_data/dataspace_stub.py`, `backend/compose.yaml`, `backend/promptfooconfig_prepare.yaml`, `backend/tests/promptfoo/`, `backend/tests/test_promptfoo.py`, backend unit tests, `.github/workflows/backend.yml` (a step in the `integration` job), `frontend/src` (conversation, mailbox, escalation dialog, run view, step feed, panels, history, dataspace peers, clipboard, dashboard and run header styles, mock source, interface shapes), frontend unit and end-to-end tests, `backend/README.md`, `frontend/README.md`, `backend/tests/promptfoo/README.md`.
- API: `POST /api/agent/conversation-act/{run_id}` (`cancel`, outcomes), `POST /api/agent/record-close/{run_id}` (`not_resolved` as `failed`), `POST /api/agent/ask/{run_id}` (`show_messages`), the `escalate` step (`message_id`, `files_message_id`).
- Affected sections of architecture.md: "Frontend (`frontend/`)" (the `awaiting_input` row says the operator "escalates"), "API Layer (`app/api/`)" (the rows of `escalate-preflight`, `conversation-act` and `ask`), "Agent Runtime (`agent/xana_agent/`)" ("Conversation agent") and "Key Design Decisions" ("Dataspace escalation"). The design names where the change departs from them.
- `frontend/docs/data-interface.md` still describes `cancel` as a close with `withdrawn`, the old outcomes and `askAgent` answering `{ reply }`; the tasks update it.
