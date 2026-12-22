## MODIFIED Requirements

### Requirement: Acting on the operator's requests
The agent SHALL be told to prepare a message at once when the operator asks to tell, ask, escalate, de-escalate, close or send something, with the operator's facts verbatim and one message per kind of request; that a call, a meeting, a visit or direct contact is an escalation; to ask first when the operator only states something; to read the data before answering about it; what each of the protocol's close outcomes means; and to use the diagnosis only when asked what XANA diagnosed.

#### Scenario: A request for a message
- **WHEN** the operator writes "tell the machine builder the machine is back online"
- **THEN** the turn prepares an inform (model test case)

#### Scenario: A statement only
- **WHEN** the operator writes "maybe we should let the machine builder know about the vibration reading?"
- **THEN** the turn prepares no message (model test case)

#### Scenario: Giving up
- **WHEN** the operator writes "I'm giving up, please close this as withdrawn"
- **THEN** the close is prepared with the outcome `withdrawn` (model test case)

#### Scenario: The machine builder can't fix it
- **WHEN** the operator writes that the machine builder can't fix the machine and asks to close the conversation
- **THEN** the close is prepared with the outcome `failed` (model test case)

#### Scenario: A call
- **WHEN** the operator asks for a call with the machine builder's service engineer and gives a phone number
- **THEN** an escalate is prepared with the phone number in its text (model test case)

## ADDED Requirements

### Requirement: Acts by the conversation's state
The agent SHALL prepare only the acts the dataspace protocol's state rules allow the operator in the conversation's state, taken from the latest message that names a state, `open` before any: inform, request, escalate and close in `open`; inform, request, deescalate and close after the operator escalated; inform and request after the machine builder escalated; nothing once closed. A refused act SHALL not be prepared, and the model SHALL be told why.

#### Scenario: The machine builder escalated
- **WHEN** the machine builder has escalated, and the model prepares a close, a de-escalation and a request
- **THEN** only the request is prepared

#### Scenario: Told why
- **WHEN** the model prepares a close while the machine builder has escalated
- **THEN** nothing is prepared, and the tool's answer says that only the machine builder can de-escalate or close and that the operator can still inform or request

#### Scenario: The operator escalated
- **WHEN** the operator has escalated, and the model prepares an escalation, a de-escalation and a close as `withdrawn`
- **THEN** the de-escalation and the close are prepared, and the escalation isn't

#### Scenario: Nothing to de-escalate
- **WHEN** the conversation is open and the model prepares a de-escalation
- **THEN** it isn't prepared, and the tool's answer says that nothing is escalated

#### Scenario: Closed
- **WHEN** the conversation is closed and the model prepares any act
- **THEN** nothing is prepared, and the tool's answer says that the conversation is closed and the operator can reopen the run first

### Requirement: The agent's close outcomes
A close the agent prepares SHALL carry one of the protocol's outcomes `resolved`, `withdrawn`, `rejected`, `failed`, `timed_out` or `escalated`, `resolved` when the model names none. A close with another outcome SHALL not be prepared, and the model SHALL be told the outcomes.

#### Scenario: Outside the protocol
- **WHEN** the model prepares a close with the outcome `not_resolved`, `superseded` or `done`
- **THEN** nothing is prepared, and the tool's answer lists the six outcomes

#### Scenario: No outcome named
- **WHEN** the model prepares a close without an outcome in an open conversation
- **THEN** the close is prepared with the outcome `resolved`

### Requirement: One message of a kind per turn
The agent SHALL prepare at most one message of each act in a turn; a further one of the same act SHALL not be prepared, and the model SHALL be told to answer the operator. When the turn's calls run out, the answer SHALL name how many messages were prepared and their acts, or ask for a narrower question when none was.

#### Scenario: The same act again
- **WHEN** the model prepares an inform, then keeps preparing informs in other words until its calls run out
- **THEN** only the first inform is prepared, and the answer is "I prepared 1 message (inform) for you to review and send."

#### Scenario: Nothing prepared
- **WHEN** the calls run out and nothing was prepared
- **THEN** the answer says that it couldn't finish within its calls and asks for a narrower question

### Requirement: Showing the messages
The answer of `POST /api/agent/ask/{run_id}` SHALL hold `show_messages`: `inbox` when the agent opened the received messages in the turn, `outbox` when it opened the sent ones, the later of the two when it opened both, and null otherwise.

#### Scenario: Asked for the sent messages
- **WHEN** the agent opens the sent messages and answers
- **THEN** the answer holds its reply and `show_messages` `outbox`

#### Scenario: Asked for the received messages
- **WHEN** the agent opens the received messages and answers
- **THEN** the answer holds `show_messages` `inbox`

#### Scenario: Neither
- **WHEN** the agent answers without opening either
- **THEN** `show_messages` is null, and nothing is sent
