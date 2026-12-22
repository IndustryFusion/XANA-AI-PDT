## ADDED Requirements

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
