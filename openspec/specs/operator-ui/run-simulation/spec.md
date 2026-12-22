# operator-ui/run-simulation Specification

## Purpose
Lets the mock data source play realistic diagnostic runs, so that every run state and every path of the incident workflow can be demonstrated and tested without a backend.

## Requirements

### Requirement: Simulated runs
On the mock data source, a started run SHALL progress through agent steps and states with realistic delays and emit the same run events that the UI data interface documents.

#### Scenario: Run progresses on its own
- **WHEN** a run is started on the mock data source
- **THEN** step events and status events arrive over time in the documented order until the run reaches a waiting or final state

### Requirement: Named scenarios
The mock data source SHALL provide named scenarios covering every run state: happy path, low confidence, rejected resolution, escalation within tier, request beyond tier, machine-builder recommendation, machine builder closes, stop and reopen, direct contact, failure, and degraded data.

#### Scenario: Each scenario reaches its documented end
- **WHEN** a run is started with a given scenario and the operator takes that scenario's actions
- **THEN** the run passes through the scenario's documented states and ends in its documented final or waiting state

#### Scenario: Degraded data
- **WHEN** the degraded-data scenario runs
- **THEN** the observe step reports which data source was unavailable and the run continues with partial data

### Requirement: Simulated machine builder
On the mock data source, the machine builder SHALL answer escalations and operator acts according to the running scenario, with realistic delays.

#### Scenario: Machine builder replies
- **WHEN** the operator sends a request in a scenario where the machine builder answers
- **THEN** a machine-builder reply arrives after a delay and the outgoing message's delivery status changes to delivered

### Requirement: Scenario and speed controls
In development builds the mock data controls SHALL let the operator choose the scenario for the next started run and the playback speed.

#### Scenario: Choose scenario
- **WHEN** the operator selects a scenario and starts a run
- **THEN** the run follows that scenario

#### Scenario: Faster playback
- **WHEN** the playback speed is increased
- **THEN** delays between simulated events shrink proportionally

### Requirement: Simulated connection loss
In development builds the mock data controls SHALL be able to interrupt a run's live connection, to demonstrate recovery.

#### Scenario: Interrupt and recover
- **WHEN** the connection of a waiting run is interrupted and the simulated machine builder replies meanwhile
- **THEN** after recovery the run view shows the reply and the run's current state

### Requirement: Document retrieval in simulated runs
Every analysis round of a simulated run SHALL have a retrieve_manuals step after observe, or first in a later round, with the documents chosen, each with its criterion and reason, and a retrieve_evidence step after hypothesize, each with its queries and passages. Its decision SHALL name the document and page of its first evidence passage. A round SHALL have only the agent's steps: observe, retrieve_manuals, hypothesize, retrieve_evidence, validate and decide.

#### Scenario: Round with documents
- **WHEN** a simulated run reaches its proposed resolution
- **THEN** its steps include both retrieval steps in that order, and the resolution names a document with its page

#### Scenario: Memory lookup stays
- **WHEN** a simulated run's first round runs
- **THEN** its steps are observe, retrieve_manuals, hypothesize, retrieve_evidence, validate and decide, in this order, with no step looking up similar incidents; past incidents belong to the decision

### Requirement: Low confidence as the agent answers it
In a simulated round below the threshold, the decide step SHALL hold a tentative root cause and action and the agent's fixed request for more information with the confidence, and the run SHALL wait for input with that request. The simulated observe step SHALL list the entities it read and report 2 hours of history.

#### Scenario: Low-confidence scenario
- **WHEN** the low-confidence scenario reaches `awaiting_input`
- **THEN** the panel shows "I cannot reach a confident conclusion (confidence: …%)" and no decision card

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

### Requirement: Entity data in the demo
On the mock data source, a run's related entities SHALL be the seeded entities one relationship away from its machine, in either direction. Entity data SHALL be previewed, confirmed and refused as on the backend, with the tier `minimal` and the access of the mock's policies; once confirmed, a data step naming the entities and a file message SHALL come before the message, which names them; another act with `entities` SHALL be refused as `invalid`.

#### Scenario: Data in the demo
- **WHEN** in a demo run the operator attaches the machine to an inform and confirms it
- **THEN** the outbox shows "Data sent" naming the machine, and the inform says "With the data of 1 entity"

#### Scenario: Outside the demo's tier
- **WHEN** in a demo run the operator attaches a linked entity
- **THEN** it is refused, saying that the data-sharing tier minimal doesn't include it, and nothing is sent

#### Scenario: Another act
- **WHEN** a demo escalate names entities
- **THEN** it is refused as `invalid`
