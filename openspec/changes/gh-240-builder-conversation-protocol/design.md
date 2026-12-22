## Context

The dataspace's contract is `protocol.md` of the dataspace repository: performatives, validity rules (`close` needs an outcome, `cancel` needs `in_reply_to`), the outcomes `resolved`, `withdrawn`, `rejected`, `failed`, `timed_out`, `superseded`, `escalated`, and the state rules (`OPEN`, `ESCALATING` with the side that escalated, `CLOSED_*`; only the escalating side may de-escalate or close). The backend already sends a support request as the data (`POST /outbox/files`, an `inform`) followed by the incident as a `request` in the same conversation, and maps the gateway's states to `open`, `direct_contact_operator`, `direct_contact_machine_builder` and `closed`. What differed from the protocol is described in proposal.md, "Why".

## Goals / Non-Goals

**Goals:** the operator's acts and outcomes are the protocol's; the incident agent prepares only what the protocol would accept; the messages and the gateway's IDs are readable at any time; the protocol is tested end to end against a gateway that enforces it.

**Non-Goals:** changing the protocol or the gateway; renaming the API, the run states or the internal names (`escalate`, `escalation`, `ESC-…`), which stay as they are; a second implementation of the gateway for anything but tests.

## Decisions

### D1. "Support request" for sending, "direct contact" for escalating

Only the labels change: the dialog, its confirm button, the preflight's reason for another run state, the step label and summary, the waiting panel and the demo's texts say "support request"; the act `escalate` is labelled "Request direct contact". The route, the step's node name and the reference stay.

Alternatives: rename the API and the step (`/support-request`, node `support_request`), which breaks stored runs and every client for a wording; keep "escalate" for both, which is the confusion the change removes.

### D2. The protocol's outcomes, `not_resolved` read as `failed`

The operator's close takes the six outcomes an operator may choose; `superseded` is the machine builder's. `not_resolved` from an earlier client is mapped to `failed` before the check, so the sent outcome, the run's data and the incident's resolution all say `failed`. The same mapping applies when the operator records the machine builder's close, which also takes `superseded`. The UI shows a stored `not_resolved` as "Failed".

Alternatives: refuse `not_resolved`, which breaks a client that still offers it; keep recording `not_resolved` beside a sent `failed`, as before, which leaves two names for one outcome in the history.

### D3. `cancel` withdraws one request

An open request is a `message` step of the operator with act `request` whose message ID no later message names as `in_reply_to`. `cancel` names one of them by `in_reply_to`, or the only one; the conversation and the run's status stay. The UI offers "Withdraw a request" only while one is open, with a choice that preselects the latest.

Alternatives: keep `cancel` as a close with `withdrawn`, which is what "Close with outcome → Withdrawn" already does and isn't the protocol's `cancel`; let the backend pick the latest when several are open, which can withdraw the wrong one.

### D4. The incident agent knows the state

The agent reads the state from the latest message that names one and checks each prepared act against a table of the protocol's state rules for the operator. A refused act returns the reason to the model as data, so it can explain it to the operator. A close's outcome must be one of the six; none means `resolved`. The prompt explains the states, says what each outcome means, and that a call, a meeting or a visit is direct contact.

Alternatives: leave it to the operator, who would get the gateway's `409` only on sending; filter suggestions after the turn, which leaves the model's answer promising a message that never appears.

### D5. One message of a kind per turn

A second prepare of the same act in a turn is answered with a note to answer the operator. When the turn's calls run out, the answer names what was prepared instead of the generic message. The model test suites showed a small model rewording the same message until its calls ended.

Alternatives: deduplicate by text, which a reworded message escapes; lower the call limit, which also cuts multi-step turns that read data first.

### D6. The agent can open the messages

`POST /api/agent/ask/{run_id}` adds `show_messages`: the view of the last of `open_inbox` and `open_outbox` the agent used in the turn, else null. The run view opens the messages dialog on that tab.

Alternatives: a separate route the UI polls, which adds a round trip for one hint; let the agent's text say "see the outbox", which leaves the operator to find it.

### D7. A messages bar and dialog, unseen messages per browser

The bar sits above the run's tabs and in a past incident's detail; its dialog reuses the thread and adds the gateway's IDs, "Answered" and "New" marks. Which of the machine builder's messages were shown is kept in the browser's local storage per conversation reference; the "Incident Agent" tab's count uses the same store.

Alternatives: keep the messages only in the "Incident Agent" tab, which isn't there for a stopped or past run's quick look and hides them behind the agent's chat; store "seen" in the backend per user, which needs a table and a route for a hint.

### D8. Copy without the Clipboard API

`copyText` falls back to a hidden, selected text field and `document.execCommand('copy')`, restoring the focus. The Clipboard API exists only in secure contexts, and installations served over plain HTTP have none.

Alternatives: require HTTPS, which the change can't enforce; show the value in a dialog to copy by hand, which every copy action would need.

### D9. A gateway stub that keeps the protocol

`backend/sample_data/dataspace_stub.py` implements the routes the backend uses and the identity provider's token route, with the protocol's validity rules (`422`) and state rules (`409`, with the protocol's reasons). The machine builder is the test, through `POST /_stub/deliver`; `GET /_stub/sent` lists what the backend sent. It runs under the compose profile `dataspace` and in a new step of the Backend workflow's `integration` job, which restarts the backend against it and runs `e2e/backend/dataspace.spec.js`.

Alternatives: the recorded fixtures the unit tests use, which can't answer as a machine builder or refuse by state; a real dataspace in CI, which needs a second participant and credentials there.

## Decisions confirmed in review

- **Only the machine builder ends its escalation, checked by the backend.** The backend refuses the operator's `close` and `deescalate` while the machine builder has escalated (`conflict`), before anything goes to the gateway; a rule the platform relies on doesn't live only in a remote service. The UI and the agent don't offer either in that state.
- **One message of a kind per turn, in the prompt too.** Requests of different kinds in one question give one message each; two of the same kind (two updates, two questions) go into one message. A small model otherwise rewords the same message until its calls run out.
- **Intended as they are:**
  - **The support request itself can't be withdrawn.** It is stored as the `escalate` step, not as a message, so `cancel` naming it is refused as `invalid`. Ending it is "Close with outcome → Withdrawn".
  - **`cancel` while the machine builder has escalated.** The UI offers "Withdraw a request" in that state and the backend sends it, as the protocol allows; the agent has no tool for `cancel`.
  - **What counts as an answer differs.** The backend and the UI count a request as open until any message names it as `in_reply_to`, the operator's own `cancel` included; the dialog's "Answered" mark counts only the machine builder's replies.
  - **Recorded outcomes change name.** A close with `not_resolved` is now recorded as `failed`; older records keep `not_resolved` and are shown as "Failed".
  - **The stub is lenient where the tests don't look.** It accepts tokens without checking a signature, accepts a `close` on a closed conversation and an `escalate` while escalating without changing anything, and doesn't check that a `cancel`'s `in_reply_to` names an open request. It is bound to the host's loopback and documented for tests only.
  - **`document.execCommand('copy')`** is deprecated in browsers but still supported; it is used only when the Clipboard API fails.
- **Seen is per browser, for now.** The unseen count lives in local storage, per conversation reference and browser, not per user, and its keys are never removed; past incidents count nothing as new. Cleaning up the keys of closed incidents is planned for a later release.

Further behaviours, as the code has them:

- **Suggestions stay after the operator used them.** They go away only when the machine builder writes after them, not when the operator sends.
- **IDs only in the dialog.** The conversation and message IDs are shown in the messages dialog only, not in the "Incident Agent" tab's thread.
- **The agent's state table and the UI's are two copies.** Both follow the protocol's state rules, but differ in `cancel`, which only the UI has.
- **The demo decides "show the messages" by words.** The mock opens the outbox when the question holds "sent" or "outbox" and the inbox for "received" or "inbox"; the backend follows the agent's tool calls.

## Conflicts with architecture.md and existing specs

- **architecture.md, "API Layer":** the rows of `escalate-preflight` ("whether escalation is possible") and `conversation-act` (`cancel` as one of the acts, with no word on what it does) stay true but use the old wording; the `ask` row doesn't name `show_messages`. The tasks update them.
- **architecture.md, "Frontend":** the `awaiting_input` row says the operator "escalates"; it becomes "sends a support request".
- **architecture.md, "Agent Runtime", "Conversation agent":** doesn't say that the agent follows the conversation's state or prepares one message of a kind per turn. The tasks add it.
- **architecture.md, "Key Design Decisions", "Dataspace escalation":** still holds; the tasks add that escalating to direct contact is a separate act.
- **backend/conversation, "Close outcomes":** `not_resolved` as an offered outcome and `withdrawn` as a refused one are replaced.
- **operator-ui/machine-builder-conversation, "Structured acts" and "Message thread":** `cancel` as "Cancel escalation" that stops the run, and the empty thread listing what was sent, are replaced.
- **backend/model-test-suites, "Suites against a real model" and "Incident agent suite":** three suites and 38 cases become four and 41.
- **frontend/docs/data-interface.md** describes `cancel` as a close with `withdrawn`, the outcomes with `not_resolved`, and `askAgent` answering `{ reply }`; it isn't updated on the branch.

## Risks / Trade-offs

- A client that sent `cancel` to end the conversation now gets `invalid` when no request is open. → The refusal says to close instead.
- The agent's state comes from stored messages; a state change the backend hasn't stored yet isn't seen. → The gateway still refuses, and the operator gets the reason.
- The stub can drift from the real gateway. → It follows the routes and reasons the backend's gateway client uses; the close outcome tests against a real dataspace still run.
- The unseen count is lost with the browser's storage. → Then every message counts as seen once the conversation is shown.

## Migration Plan

No data migration. Stored `not_resolved` outcomes stay and are shown as "Failed". Rollback restores the old `cancel` and outcomes; stored runs stay readable either way.
