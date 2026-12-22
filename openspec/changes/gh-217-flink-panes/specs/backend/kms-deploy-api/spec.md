## ADDED Requirements

### Requirement: Every deploy, undeploy and import in the history
Each deploy, undeploy and import that `POST /api/kms/actions` passes to the KMS area's checks SHALL be recorded in the
history with time, operator (username, `xana` without one), action, target, dry run, package and Job: `refused`
before any Job, `failed` when the Job can't start, else `running` until its Job's end is read, then `ok` or `failed`.
A reason SHALL be one line of at most 300 characters. No token or body SHALL be stored; a failed write SHALL not stop the action.

#### Scenario: A deploy
- **WHEN** `alex` deploys a package, and its Job's success is read through its progress
- **THEN** the history holds one entry by `alex` for the deploy with the package's name, version and digest, the Job and `running`; afterwards `ok` with no reason and the time it finished

#### Scenario: A failure nobody watched
- **WHEN** a deploy's Job fails and only `GET /api/kms` is read afterwards
- **THEN** its entry is `failed`, with the deployer's outcome and message as the reason

#### Scenario: Refused
- **WHEN** an undeploy is refused to an operator for lacking `kms-admin`
- **THEN** the history holds it as `refused` with the operator, the refusal's message, no Job, and the package the validation holds

#### Scenario: Unknown package
- **WHEN** a deploy names a digest no uploaded package has
- **THEN** it answers `not_found`, and the entry is `refused` with that digest, no name and no version

#### Scenario: The Job can't start
- **WHEN** the platform refuses to create an undeploy's Job
- **THEN** it answers `unavailable`, and the entry is `failed` with the reason

#### Scenario: A long reason
- **WHEN** an import ends `busy` with a message of several lines longer than the limit
- **THEN** its reason starts with `busy: `, is on one line and is cut to 300 characters

#### Scenario: Without sign-in
- **WHEN** an action is posted with sign-in off
- **THEN** its entry names `xana` as the operator

#### Scenario: The history can't be written
- **WHEN** writing the history's entry fails
- **THEN** the action is started all the same, and a warning names the error's type

#### Scenario: Ended once
- **WHEN** an entry's end has been recorded and the Job's end is read again
- **THEN** the entry keeps its first result

### Requirement: A bounded history
The history SHALL keep at most `KMS_HISTORY_MAX_ENTRIES` entries (default 1,000) and none older than
`KMS_HISTORY_MAX_AGE_DAYS` days (default 365), both settings of at least 1. Whenever an entry is added, the entries
beyond either limit SHALL be deleted, the oldest first, in the memory database in the same transaction as the write.

#### Scenario: Pruned by count
- **WHEN** a fourth entry is added while `KMS_HISTORY_MAX_ENTRIES` is 3
- **THEN** the history holds the newest three, in memory and in the memory database

#### Scenario: Pruned by age
- **WHEN** an entry is added while another is older than `KMS_HISTORY_MAX_AGE_DAYS`
- **THEN** the older one is deleted, whatever the count

#### Scenario: Defaults and settings
- **WHEN** neither setting is given, then both are set in the environment
- **THEN** the history keeps 1,000 entries and 365 days, then the values set; 0 for either is refused at start

### Requirement: Reading the history
`GET /api/kms/history` SHALL answer, for a caller of the KMS area's read class, up to `limit` (1 to 200, default 50)
entries of the history, newest first, each with id, time, operator, action, target, dry run, package (name, version,
digest, or null), Job, result, reason and when it ended; with KMS deployment off, `enabled` false, no entries and the reason.

#### Scenario: Newest first
- **WHEN** three undeploys were asked for and the history is read with `limit=2`
- **THEN** the latest two are answered, the newest first; a `limit` of 0, 201 or not a number answers `invalid`

#### Scenario: Disabled
- **WHEN** the history is read with KMS deployment off
- **THEN** it answers `enabled: false`, no actions, and that KMS deployment is off in this XANA

#### Scenario: Kept in the memory database
- **WHEN** the backend keeps its record in the memory database and entries are written, one ended twice
- **THEN** they are read back newest first, the ended one with its first result, and the table has no column for a token or a body

## MODIFIED Requirements

### Requirement: KMS routes
When KMS deployment is enabled, the backend SHALL offer under `/api/kms` the targets' state, the packages and the
record (`GET /api/kms`), upload (`POST /api/kms/packages`), removal (`DELETE /api/kms/packages/{digest}`), starting an
action (`POST /api/kms/actions`), an action's progress (`GET /api/kms/actions/{job}`) and the history
(`GET /api/kms/history`); when disabled, these SHALL answer that KMS deployment is off.

#### Scenario: Disabled
- **WHEN** `GET /api/kms` is called with KMS deployment off
- **THEN** it answers with `enabled: false` and nothing else is read

#### Scenario: State
- **WHEN** `GET /api/kms` is called
- **THEN** it answers with the package the validation's state ConfigMap records, the uploaded packages, the latest 50 actions (each ended one completed from its Pod, whether or not its progress was read), and whether the caller may deploy and may import

#### Scenario: Remove a package
- **WHEN** an operator with the upload role calls `DELETE /api/kms/packages/{digest}` for a package the validation does not run and no unended action uses
- **THEN** the package's file is deleted, its actions stay in the record, the removal is recorded as an ended action (`target` `package`, `action` `remove`) and logged (`kms_package_removed {json}`); for the package the validation runs, or while an action with it other than its verification has not ended, it answers `conflict`; when the validation's state can't be read, `unavailable`

### Requirement: Who may change anything
Deploying and undeploying the validation SHALL require the signed-in operator's role `kms-admin`; uploading,
removing, verifying (Prepare again) and importing the model SHALL require `Factory-Admin` (setting
`KMS_IMPORT_ROLE`) or `kms-admin`; each a realm or client role. XANA's own preparing again needs no operator's role.
Otherwise they SHALL be refused as `unauthorized`, with no Job created and nothing stored but a history entry
(see "Every deploy, undeploy and import in the history").

#### Scenario: Refused
- **WHEN** an operator with `Factory-Admin` but not `kms-admin` posts an action on the validation
- **THEN** it answers `unauthorized`, no Job is created, and the history holds the action as `refused`

#### Scenario: Neither role
- **WHEN** a signed-in operator with neither role posts an action
- **THEN** it answers `unauthorized`, no Job is created, and nothing is stored, not even in the history

#### Scenario: Factory-Admin imports
- **WHEN** an operator with `Factory-Admin` uploads a package and starts its import
- **THEN** both are accepted
