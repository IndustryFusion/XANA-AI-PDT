# backend/conversation Specification

## Purpose
Receives the machine builder's messages, routes them by performative, and sends replies only with the operator's confirmation, through to the close of the conversation.

## Requirements

### Requirement: Receiving
The backend SHALL poll the inbox every `INBOX_POLL_INTERVAL_S`, store what arrives, and acknowledge it only after it is stored. It SHALL handle a message once.

#### Scenario: Received
- **WHEN** a message for a run's conversation is received
- **THEN** it appears as a `message` step with sender, act, text and conversation state, and is acknowledged

#### Scenario: Processing fails
- **WHEN** storing, reading the conversation or the download fails
- **THEN** the message is not acknowledged, and is handled at the next poll

#### Scenario: Restart before acknowledging
- **WHEN** the backend stops after storing a message and before acknowledging it
- **THEN** after the restart it is acknowledged, and appears once

#### Scenario: Unknown conversation
- **WHEN** a message belongs to no run or incident
- **THEN** it isn't acknowledged, and nothing fails

#### Scenario: After archiving
- **WHEN** a message arrives for an archived incident
- **THEN** it is added to the incident's record and acknowledged

#### Scenario: Text that can't be stored
- **WHEN** a peer's message holds a NUL or a lone surrogate
- **THEN** those are left out, and the message is stored and acknowledged

#### Scenario: Files after archiving or reopening
- **WHEN** an incident was archived or reopened, or a message arrives after archiving
- **THEN** its files can still be downloaded, by the message's identifier

#### Scenario: Archived while a message is in hand
- **WHEN** a run is archived while a message for it is being handled
- **THEN** the message goes on the incident's record, and the run stays archived

#### Scenario: Files
- **WHEN** a message has files
- **THEN** they are downloaded and stored, and the operator can get them

### Requirement: Routing by performative
Each performative received SHALL have its effect, with the state from `GET /conversations/{id}`.

#### Scenario: request naming a capability
- **WHEN** `request` names a capability
- **THEN** the run moves to `awaiting_operator_approval`, showing what is within the tier and what needs approval, and nothing is sent

#### Scenario: request in free text
- **WHEN** `request` names no capability
- **THEN** it shows as a request, and the run keeps waiting

#### Scenario: inform
- **WHEN** `inform` has no recommendation
- **THEN** it is shown, and the run keeps waiting

#### Scenario: inform with a recommendation
- **WHEN** `inform` has `recommendation` in its payload, as a text or with `summary` and `actions`
- **THEN** the run moves to `awaiting_recommendation_review` with them

#### Scenario: grant and deny
- **WHEN** `grant` or `deny` answers the operator's request
- **THEN** it is shown, with the capability, and the run keeps waiting

#### Scenario: cancel
- **WHEN** `cancel` names a data request that is waiting
- **THEN** that request is no longer waiting

#### Scenario: close
- **WHEN** `close` arrives
- **THEN** the run moves to `mb_closed` with the outcome and reason, and isn't reopenable after `escalated` or `superseded`

#### Scenario: escalate and deescalate
- **WHEN** `escalate` or `deescalate` arrives
- **THEN** the conversation shows direct contact by the machine builder, or open again

#### Scenario: reopen
- **WHEN** `reopen` arrives for a closed run
- **THEN** the run waits for the machine builder again

### Requirement: Sending with the operator's confirmation
Nothing SHALL be sent to a peer except by an operator's request.

#### Scenario: Acts
- **WHEN** an operator sends `inform`, `request`, `escalate`, `deescalate` or `close`
- **THEN** that performative is sent in the conversation, appears as a message step, and its delivery is shown

#### Scenario: A refused send stays unsent
- **WHEN** the gateway lists a send as `applied: false` or `rejected`
- **THEN** no check of the conversation, restart or refresh takes it for sent, and a refused `grant` doesn't count as granted

#### Scenario: Refused by the conversation's rules
- **WHEN** the gateway refuses with `409` or `422`
- **THEN** the operator gets a `conflict` or `invalid` with the reason, and no step says it was sent

#### Scenario: Grant
- **WHEN** an operator approves a data request
- **THEN** access is approved, `grant` is sent with an authorization, and then only that capability's data, in reply, with a policy check; for `twin:history` that is what the `timeseries` tier sends

#### Scenario: A decision on what was shown
- **WHEN** a decision or an answer names a request or recommendation that is no longer the one waiting
- **THEN** it is refused as `conflict`, and nothing is sent

#### Scenario: A grant of history
- **WHEN** a grant of `twin:history` goes out, whatever the tier and the access to `twin:adjacents`
- **THEN** it sends the machine's entity data, related entities, and the machine's own stored values of the last 24 hours, numbers and text alike, without the signals of related entities such as its sensors, and the policy check gives the number of signals, saying `0 signals` when there are none

#### Scenario: A request that names attributes
- **WHEN** a request for `twin:history` names attributes in its payload's `attributes`
- **THEN** the history granted holds only those attributes

#### Scenario: Declined after the grant went out
- **WHEN** the grant went out and its data failed, and the operator declines
- **THEN** it is refused as `conflict`, and approving again sends the data

#### Scenario: A grant that never arrived
- **WHEN** the delivery of a grant failed
- **THEN** the operator can decline, and access this backend approved goes back, or approve, and a new grant goes

#### Scenario: A half-finished escalation reopened by the builder
- **WHEN** a run whose escalation never finished receives a request or recommendation, and the operator approves or answers
- **THEN** it is refused as `conflict`, and nothing is sent

#### Scenario: A message that can't be handled
- **WHEN** handling one received message fails in any way
- **THEN** it stays unacknowledged, and the following messages are handled

#### Scenario: Declined after a failed grant
- **WHEN** a grant's message failed after this backend had approved the access, and the operator declines
- **THEN** that approval is reset. Access approved before it stays

#### Scenario: Grant fails after the message
- **WHEN** `grant` was sent and the files fail
- **THEN** the failure is shown, and approving again sends only the files

#### Scenario: Deny
- **WHEN** an operator declines
- **THEN** `deny` is sent, and no data

#### Scenario: Recommendation answered
- **WHEN** an operator answers `resolved`, `still_failing` or `escalate`
- **THEN** `resolved` closes as `resolved` and completes the run, `still_failing` sends `inform` and waits, and `escalate` sends `escalate` and waits

### Requirement: Status of a conversation
The operator SHALL be able to check the conversation's state, and record a close communicated elsewhere.

#### Scenario: Check finds it closed
- **WHEN** the conversation is closed at the gateway and the operator checks
- **THEN** the run moves to `mb_closed`

#### Scenario: Record a close
- **WHEN** the operator records a close with outcome and reason
- **THEN** the run moves to `mb_closed`, noted as recorded by the operator, and nothing is sent

#### Scenario: Record a close as not resolved
- **WHEN** the operator records a close with the outcome `not_resolved`
- **THEN** the close is recorded with the outcome `failed`

### Requirement: Restart
A restart SHALL lose nothing.

#### Scenario: Mid-conversation
- **WHEN** the backend restarts in mid-conversation
- **THEN** the run has every step and status, what arrived meanwhile is handled, and nothing is handled twice

#### Scenario: Status after what was missing is added
- **WHEN** a close or deny accepted before a restart is added
- **THEN** the run's status follows: closed if the conversation is, otherwise from its steps

#### Scenario: A send in progress
- **WHEN** a check of the conversation meets a send in progress
- **THEN** it adds nothing, and a first check after a start is done again later

#### Scenario: Sent, and stopped before storing
- **WHEN** a message was accepted by the gateway, and the backend stopped before storing it
- **THEN** after the restart it appears in the run from `GET /conversations/{id}`

### Requirement: Close outcomes
An operator's close SHALL offer the dataspace protocol's outcomes `resolved`, `withdrawn`, `rejected`, `failed`, `timed_out` and `escalated` (`protocol.md` of the dataspace repository), in an open conversation and in one this side escalated, and SHALL record the outcome in the run and the incident. `not_resolved`, which earlier clients offered, SHALL be accepted and sent and recorded as `failed`. `superseded` SHALL not be the operator's to choose.

#### Scenario: Each outcome on a real dataspace
- **WHEN** the operator closes conversations with each of `resolved`, `withdrawn`, `rejected`, `failed`, `timed_out` and `escalated`
- **THEN** the dataspace accepts each close, both sides read the closed state for that outcome, and the archived incident holds the outcome

#### Scenario: An earlier client's outcome
- **WHEN** a close names `not_resolved`
- **THEN** `close` is sent with outcome `failed`, the run stops, and its data and the reason name `failed`

#### Scenario: Superseded
- **WHEN** a close names `superseded`
- **THEN** it is refused as `invalid`, and nothing is sent

#### Scenario: Unknown outcome
- **WHEN** a close names another outcome, or none
- **THEN** it is refused as `invalid`, and nothing is sent

#### Scenario: Machine builder escalated
- **WHEN** the operator closes while the machine builder has escalated the conversation
- **THEN** it is refused as `conflict`, and nothing is sent

### Requirement: Escalated close from an open conversation
When the operator closes an open conversation as `escalated`, the backend SHALL send `escalate` first, and SHALL send `close` with outcome `escalated` only once the machine builder's side has accepted the `escalate`.

#### Scenario: From OPEN on a real dataspace
- **WHEN** the operator closes an `OPEN` conversation as `escalated`
- **THEN** `escalate` and then `close` are sent, each appears as a message step, both sides reach `CLOSED_ESCALATED`, and the run is stopped and not reopenable

#### Scenario: Already escalating
- **WHEN** this side escalated the conversation earlier and the operator closes as `escalated`
- **THEN** only `close` is sent

#### Scenario: Escalate refused
- **WHEN** the gateway refuses the `escalate`
- **THEN** no `close` is sent, and the operator gets the refusal's reason

#### Scenario: Escalate not delivered
- **WHEN** the `escalate` is accepted, and its notification ends as `error` or `rejected`
- **THEN** no `close` is sent, the operator is told that the machine builder did not get the escalation, and closing again sends the `escalate` again first

#### Scenario: Escalate still on its way
- **WHEN** the `escalate` has not been notified after 60 seconds
- **THEN** no `close` is sent, and the operator is told to close again once it has arrived

#### Scenario: Escalations crossing
- **WHEN** the machine builder's `escalate` crosses this side's and wins
- **THEN** no `close` is sent, and the conversation shows that the machine builder escalated

#### Scenario: Nothing in between
- **WHEN** the operator sends another act while an escalated close is under way
- **THEN** it is refused as `conflict`

### Requirement: Only the machine builder ends its escalation
While the machine builder has escalated the conversation, the backend SHALL refuse the operator's `close` and `deescalate` with `conflict` before sending anything to the gateway, saying that only the machine builder can end it. Once the machine builder has de-escalated, both SHALL be sent again as before.

#### Scenario: De-escalating while the machine builder has escalated
- **WHEN** the machine builder has escalated and the operator sends `deescalate`
- **THEN** the backend answers `409` with "The machine builder has escalated this conversation, so only it can end the direct contact.", and nothing reaches the gateway

#### Scenario: After the machine builder de-escalated
- **WHEN** the machine builder has de-escalated, and the operator escalates and then de-escalates
- **THEN** both acts are sent to the gateway

### Requirement: Withdrawing a request
The operator's `cancel` SHALL withdraw one of the operator's own requests that has no reply and wasn't withdrawn: the one `in_reply_to` names, or the only one when there is exactly one and none is named. It SHALL be sent naming that request, and the conversation and the run's status SHALL stay as they are. When no such request exists, or the one named isn't among them, it SHALL be refused as `invalid` and nothing sent.

#### Scenario: A named request
- **WHEN** the operator sent a request that has no reply, and sends `cancel` naming it
- **THEN** `cancel` is sent with `in_reply_to` naming that request, the conversation stays `open`, and the run is not stopped

#### Scenario: The only open request
- **WHEN** the operator has exactly one open request and sends `cancel` without naming one
- **THEN** `cancel` is sent naming that request

#### Scenario: Several and none named
- **WHEN** the operator has two open requests and sends `cancel` without naming one
- **THEN** it is refused as `invalid`, saying to choose which, and nothing is sent

#### Scenario: Not an open request
- **WHEN** `cancel` names a message that is not an open request of the operator, such as an unknown ID, a request already answered or withdrawn, or the support request that opened the conversation
- **THEN** it is refused as `invalid`, and nothing is sent

#### Scenario: Nothing to withdraw
- **WHEN** the operator has no open request and sends `cancel`
- **THEN** it is refused as `invalid`, saying that there is no open request to withdraw and that closing ends the conversation, and nothing is sent

#### Scenario: While the machine builder escalated
- **WHEN** the machine builder has escalated the conversation and the operator withdraws an open request
- **THEN** `cancel` is sent, and the conversation stays escalated by the machine builder

### Requirement: Entity data with a message
An operator's inform or request SHALL be able to name, in `entities` (at most 50, each once), the run's machine and entities linked to it. Once confirmed, their data, all values and active alerts read when sending, SHALL go first as one file message in the conversation, under `twin:direct` for the machine alone and `twin:adjacents` otherwise, then the text. Anything else, or entities with another act, SHALL be refused as `invalid` before anything is sent.

#### Scenario: Data, then the text
- **WHEN** the operator sends a confirmed inform naming a linked entity, twice
- **THEN** a file message `entities.json` holding that entity once with all its values and its active alerts goes under `twin:adjacents`, then the inform with its text only, in the same conversation; the run shows a `policy_check` step naming the entity and "1 entity", and the message step names it too

#### Scenario: The machine alone
- **WHEN** the operator sends a confirmed inform naming only the run's machine
- **THEN** its data goes under `twin:direct`

#### Scenario: An ID in the text
- **WHEN** the operator sends an inform whose text names a linked entity, without `entities`
- **THEN** only the message is sent

#### Scenario: Not linked
- **WHEN** `entities` names a machine that isn't linked to the run's machine
- **THEN** it is refused as `invalid`, saying that only the machine and the entities linked to it can be sent, and nothing is sent

#### Scenario: Another act
- **WHEN** an escalate names entities
- **THEN** it is refused as `invalid`, saying that only an inform or a request can carry the data of entities, and nothing is sent

#### Scenario: The text fails after the data
- **WHEN** the data was accepted and the gateway refuses the text
- **THEN** the operator's error begins with "The data was sent, but the text was not:" and says to send it without data, and the data's step stays in the run

### Requirement: Entity data only as the operator confirmed it
A message with `entities` but no `confirmation` SHALL be refused with HTTP 428, sending nothing and changing no policy, and SHALL answer in `details.preview` what would go: the machine builder's ID and name, the capability, the tier, the entities, the file names, the access, whether an approval is needed, and a `digest` of it. A `confirmation.digest` that doesn't match what would go now SHALL be refused the same way as `conflict`.

#### Scenario: Not confirmed
- **WHEN** the operator's inform names a linked entity without a confirmation
- **THEN** the answer is `428` with the preview naming the machine builder, `twin:adjacents`, the tier, the entity and `entities.json`; nothing is sent and no policy is set

#### Scenario: Confirmed for other data
- **WHEN** the confirmation's digest is that of a preview of other entities, of another machine builder, or of another access than the gateway reports now
- **THEN** it is refused as `conflict` with the current preview, and nothing is sent and no policy is set

#### Scenario: A suggestion of the agent
- **WHEN** the incident agent prepared an inform with entities and the suggestion is sent as it is, without the operator's confirmation
- **THEN** the agent's turn sent nothing to the gateway, and the send is refused with the preview

### Requirement: Entity data within the tier and never past a denial
Before anything is sent or approved, with or without a confirmation, entity data SHALL be refused as `conflict` when the deployment's `DATA_SHARING_POLICY` tier doesn't include its capability, saying so and naming the tier (`details.refused` `tier`), or when the gateway reports the machine builder's access to it as `denied` (`details.refused` `denied`). A denial SHALL never be overridden.

#### Scenario: Outside the tier
- **WHEN** the tier is `minimal` and the operator sends a linked entity's data
- **THEN** it is refused, the reason says that the data-sharing tier minimal doesn't include it, and nothing is sent and no policy is set

#### Scenario: Denied
- **WHEN** the machine builder's access to the capability is `denied` and the operator sends that data with a confirmation, also one asking to keep the approval
- **THEN** it is refused, saying that the machine builder is denied access to it, and nothing is sent and no policy is set

### Requirement: An approval for one send
When the access is neither `auto` nor `approved`, a confirmed send SHALL set the policy to `approve` first and reset it after the files and the text, unless the confirmation's `carry_over` is true: then the approval SHALL stay for later support requests to that machine builder. When the files or the text fail, an approval this send set SHALL be reset. `auto` and `approved` access SHALL be left untouched. The data step SHALL say which happened.

#### Scenario: For this send only
- **WHEN** the access to `twin:direct` is `on-request` and the operator sends the machine's data confirmed, without carry-over
- **THEN** the policy is set to `approve`, the data and the text are sent, the policy is reset, and the step says the approval was taken back

#### Scenario: Kept for later requests
- **WHEN** the same send is confirmed with `carry_over`
- **THEN** the policy is set to `approve` and stays, and the step says it is kept for later support requests to that machine builder

#### Scenario: The files fail
- **WHEN** an approval was set for the send and the gateway refuses the files
- **THEN** the policy is reset, nothing else is sent, and the error says the approval was taken back

#### Scenario: The text fails
- **WHEN** an approval was set for the send, also with `carry_over`, and the gateway refuses the text after the data
- **THEN** the policy is reset and the error says the data was sent but not the text, and that the approval was taken back

#### Scenario: Allowed already
- **WHEN** the access to the capability is `auto` or `approved`
- **THEN** no policy is set, with or without carry-over, also when the text fails

### Requirement: A copy of what was sent
The files of a grant and the entity data of a message SHALL be kept as a ZIP of exactly the files sent, and their `policy_check` step SHALL hold the file message's ID and the address of that copy under `GET /api/agent/message-files/{run_id}/{message_id}`. A copy above 50 MB, the limit of a received file, SHALL NOT be kept; the step SHALL then say so instead. A grant of related entities SHALL name the entities sent, or say the file is empty because nothing is linked.

#### Scenario: A grant's copy
- **WHEN** the operator grants a request for related entities
- **THEN** the step's copy holds exactly the related-entities file sent, its message ID is the file message's, and the decision says how many related entities' data went

#### Scenario: A message's copy
- **WHEN** an inform went with entity data
- **THEN** the copy from the step's address holds exactly the `entities.json` sent, and the run's delivery list holds both the file message and the inform

#### Scenario: A copy too large to keep
- **WHEN** the ZIP of the data sent with an inform is larger than 50 MB
- **THEN** the data and the inform are sent, the step lists the files sent with no copy address and says "The copy of what was sent is larger than 50 MB and was not kept.", and the copy's address answers `404`

#### Scenario: Nothing linked
- **WHEN** a request for related entities is granted and no entity is linked to the machine
- **THEN** the step names no entity, and the decision says that the file sent is empty
