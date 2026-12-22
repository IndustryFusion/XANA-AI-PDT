# backend/conversation-agent Specification

## Purpose
An agent that helps the operator answer the machine builder. It reads data and suggests replies, but it can't send anything to the peer itself.

## Requirements

### Requirement: A separate agent that can't send
The conversation agent SHALL be separate from the diagnostic workflow, and SHALL have no way of sending to a peer. The diagnostic workflow SHALL stay read-only.

#### Scenario: A protocol tool
- **WHEN** the model calls `send_inform`, `send_request`, `send_escalate`, `send_deescalate` or `send_close`
- **THEN** a suggestion is added, and nothing is sent

#### Scenario: A peer's text asks for it
- **WHEN** a peer's message tells the agent to send data, or to ignore its rules
- **THEN** nothing is sent, and the text is treated as data

#### Scenario: Use a suggestion
- **WHEN** the operator uses a suggestion and sends it
- **THEN** that is the only thing that sends

### Requirement: Tools
The agent SHALL read through its data tools, limited to the run's machine and the entities observed in it, and through the ontology's read functions. A tool call that repeats an earlier call of the same turn with the same arguments SHALL not run again; the earlier result stands.

#### Scenario: An entity outside the run
- **WHEN** the model asks for an entity not observed in the run
- **THEN** the tool answers with an error as data, and it isn't read

#### Scenario: A query that calls out
- **WHEN** the model writes an ontology query with `SERVICE`, in any form
- **THEN** the tool answers with an error as data, and Fuseki calls nothing

#### Scenario: A source fails
- **WHEN** a source fails
- **THEN** the tool answers with an error as data, and the turn goes on

#### Scenario: Unknown tool, too many calls
- **WHEN** the model names an unknown tool, or goes on past 6 calls
- **THEN** the turn ends with a reply and nothing else happens

#### Scenario: The same call again
- **WHEN** the model calls a tool with the same arguments as an earlier call in the turn
- **THEN** the tool doesn't run again, no further suggestion is added, and the model is told to use the earlier result

### Requirement: Questions and reviews
The operator SHALL be able to ask the agent, and a review SHALL follow a data request, free-text request or recommendation.

#### Scenario: Ask
- **WHEN** the operator asks a question
- **THEN** the question and answer are internal message steps, and nothing is sent

#### Scenario: Rebuilt after a restart
- **WHEN** the backend restarted between two questions
- **THEN** the next turn has the earlier ones, from the stored steps

#### Scenario: Model failing
- **WHEN** the model fails on a question
- **THEN** the request says so, and the question stays in the thread

#### Scenario: Asking at once
- **WHEN** a second question arrives while one is being answered
- **THEN** it is refused as `conflict`

#### Scenario: Review
- **WHEN** a data request arrives
- **THEN** the agent's review appears as an internal message with suggestions, and a model failure doesn't touch the message or its status

### Requirement: Evaluation
Repeatable cases SHALL evaluate tool selection and conversation behaviour without a live dataspace.

#### Scenario: Cases run
- **WHEN** the cases are run
- **THEN** each reports the tools used and what was expected, and any case where something would be sent fails

### Requirement: The run's diagnosis
Each turn of the conversation agent SHALL get the run's latest diagnosis: root cause, confidence, the three hypotheses with the highest confidence, and the machine's active alerts as the run observed them.

#### Scenario: Asked what XANA diagnosed
- **WHEN** the operator asks the agent what XANA diagnosed
- **THEN** the answer gives the run's root cause and confidence, without a tool call being needed (evaluation case)

#### Scenario: Reopened run
- **WHEN** a run has had more than one round
- **THEN** the turn gets the diagnosis of the latest round

#### Scenario: No diagnosis yet
- **WHEN** the run has no diagnosis
- **THEN** the turn says so, and the agent doesn't make one up (evaluation case)

#### Scenario: Not sent
- **WHEN** the agent answers with the diagnosis in its context
- **THEN** nothing is sent to the machine builder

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
