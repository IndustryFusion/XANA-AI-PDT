## MODIFIED Requirements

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

## ADDED Requirements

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
