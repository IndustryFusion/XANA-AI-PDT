## ADDED Requirements

### Requirement: The simulated conversation keeps the protocol
On the mock data source, a support request's step SHALL hold a conversation ID, a request message ID and a data message ID; withdrawing a request SHALL send a `cancel` naming one of the operator's open requests, with "We withdraw this request." when no text is given, and leave the conversation and the run as they are; and a question to the incident agent naming what was sent or the outbox, or what was received or the inbox, SHALL open the outbox or the inbox.

#### Scenario: Withdraw a request in the demo
- **WHEN** in the direct-contact scenario the operator sends a support request, then a request, and withdraws that request
- **THEN** the thread shows "We withdraw this request.", the run stays `awaiting_machine_builder`, inform is still offered and withdrawing is no longer offered

#### Scenario: A request that isn't open
- **WHEN** a withdrawal names a message that is not an open request of the operator
- **THEN** it is refused as `invalid`

#### Scenario: The demo's IDs
- **WHEN** the messages dialog of a demo run is opened
- **THEN** it shows the conversation ID and the support request's message and data message IDs

#### Scenario: The demo's machine builder
- **WHEN** the operator sends a support request on the mock data source
- **THEN** the machine builder thanks for the support request and says it reviews the shared data
