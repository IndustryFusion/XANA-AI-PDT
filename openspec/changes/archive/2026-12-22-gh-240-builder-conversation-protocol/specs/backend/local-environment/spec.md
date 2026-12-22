## ADDED Requirements

### Requirement: Optional dataspace stub
The local environment SHALL offer, under the profile `dataspace` and for tests only, a stub of the dataspace gateway and its identity provider. It SHALL keep one factory owner's side of its conversations by the protocol's validity and state rules (`protocol.md` of the dataspace repository), refuse what they refuse, let a test deliver the machine builder's messages, and list what the backend sent.

#### Scenario: A support request over the stub
- **WHEN** the backend uses the stub with its documented client and secret and sends a support request
- **THEN** the stub opens an `OPEN` conversation, a message the test delivers in reply arrives in the backend's inbox, and the conversation lists no outstanding request

#### Scenario: Wrong secret
- **WHEN** a client asks for a token with another secret
- **THEN** the stub refuses with `401`

#### Scenario: The machine builder escalated
- **WHEN** the test delivers the machine builder's `escalate`
- **THEN** the factory owner's `close` and `deescalate` are refused with `409` and the reason `not_escalator`, its `inform` is accepted, and the machine builder's `close` closes the conversation

#### Scenario: Validity and state rules
- **WHEN** the backend sends a `close` without an outcome, a `cancel` without `in_reply_to`, a `deescalate` in an `OPEN` conversation, or a `close` as `escalated` before an `escalate`
- **THEN** the first two are refused with `422`, and the others with `409`

#### Scenario: Closed
- **WHEN** a conversation is closed and the backend sends an `inform`
- **THEN** it is refused with `409` and the reason `conversation_closed`, and a `reopen` is accepted

#### Scenario: Nothing to answer
- **WHEN** the test delivers a machine builder's message before the backend has sent anything
- **THEN** the stub refuses with `409`

#### Scenario: Without the profile
- **WHEN** the environment is started without the profile
- **THEN** no stub runs
