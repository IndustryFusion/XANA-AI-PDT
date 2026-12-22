# backend/kms-deploy-api Specification

## Purpose

Backend routes that upload knowledge (KMS) packages, check and build them once through the platform's deployer Job, deploy and undeploy them on the validation and import their model, for the operators allowed to, and keep a record of who did what.

## Requirements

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

### Requirement: Actions per target
The backend SHALL accept only `deploy` and `undeploy` for the validation, only `import` for the model and only
`verify` for a package, and refuse any other pair as `invalid` before creating anything.

#### Scenario: Model deploy refused
- **WHEN** a deploy to the model is posted
- **THEN** it answers `invalid`, and no Job is created

### Requirement: Packages identified as the deployer does
The backend SHALL accept a `.kms.zip` of at most 40 MB only when its `kms.yaml` names a name, a version and a format
of at most 1, every entry but `SHA256SUMS` is listed there with its SHA-256, and every listed entry is in the archive; its digest SHALL be `sha256:` and the SHA-256 of
`SHA256SUMS`.

#### Scenario: Digest
- **WHEN** a valid package is uploaded
- **THEN** its digest is the SHA-256 of its `SHA256SUMS` entry, and uploading it again lists it once

#### Scenario: Tampered
- **WHEN** an entry's content does not match its line in `SHA256SUMS`
- **THEN** the upload is refused as `invalid`, naming the entry

#### Scenario: An entry missing
- **WHEN** `SHA256SUMS` lists an entry that the archive does not hold
- **THEN** the upload is refused as `invalid`, naming the entry

### Requirement: Jobs from the platform's template
An action SHALL create one Job in the platform's namespace from the template ConfigMap, changing only its name and
the env `TARGET`, `ACTION`, `DRY_RUN`, `REQUESTED_BY`, for deploy, import and verify `PACKAGE_SOURCE`, `PACKAGE_URL`,
`PACKAGE_DIGEST`, and for deploy and verify `PREPARED_URL` (where the build is put and fetched); it SHALL be recorded with who, when, target, action, dry run and package.

#### Scenario: Deploy
- **WHEN** a deploy of a package to the validation is started
- **THEN** the Job's env has `TARGET=validation`, `ACTION=deploy`, `PACKAGE_SOURCE=url`, the package's in-cluster URL, its digest and `PREPARED_URL`, and the rest of the template is unchanged

#### Scenario: Import
- **WHEN** an import of a package is started
- **THEN** the Job's env has `TARGET=model`, `ACTION=import` and the package's URL and digest

#### Scenario: Undeploy
- **WHEN** an undeploy of the validation is started
- **THEN** the Job has no `PACKAGE_SOURCE`, and its env has `TARGET=validation`, `ACTION=undeploy`

### Requirement: Progress and result of an action
`GET /api/kms/actions/{job}` SHALL answer with the steps from the Pod's log, the log, and, once the Pod has ended, the
result from its termination message and the outcome from its exit code, and SHALL complete the record.

#### Scenario: Busy
- **WHEN** the Job ended with exit code 4
- **THEN** the outcome is `busy`, with the Lease holder and since when

### Requirement: Verification and preparation at upload
After an upload the backend SHALL start the deployer's `verify` action once (TARGET `package`, no lease, with
`PREPARED_URL`), which checks and builds the package, unless it has a verdict and a build for the deployer's current
build key or a check runs. Each package SHALL carry its `verification` (from XANA's record) and `preparation`;
deploy and import SHALL be refused for a rejected package and before its first verdict.

#### Scenario: Upload
- **WHEN** a new package is uploaded
- **THEN** one verify Job is started and recorded, and the package is `verifying` and `preparing`; the same file again starts none

#### Scenario: Rejected
- **WHEN** the newest verdict in the record rejected the package
- **THEN** its `verification` is `rejected` with the problems, and a deploy or import of it answers `conflict` naming the first problem

#### Scenario: Ready
- **WHEN** the deployer's ConfigMap `kms-deployer-prepared` names the current build key `build` for the package, and XANA holds its build with that key
- **THEN** its `preparation` is `ready`

#### Scenario: The build failed
- **WHEN** the verify Job verified the package but reports `prepared` false with a `prepareMessage`
- **THEN** the package stays verified and deployable, and its `preparation` is `failed` with that message

#### Scenario: The Job can't start
- **WHEN** the platform refuses the verify Job
- **THEN** the upload still succeeds, and the package is `unverified` with the reason

### Requirement: The prepared build is kept for the deployer only
`PUT /internal/kms/packages/{digest}/prepared` SHALL store the deployer's build (at most 64 MiB, with the header
`X-KMS-Build-Key`), replacing an earlier one, and `GET` SHALL return it with that header; both only for the
deployer's token, as the package server. The build SHALL be removed with its package.

#### Scenario: Stored and fetched
- **WHEN** the deployer PUTs a build with its token and then GETs it
- **THEN** it gets 204, then 200 with the same bytes and build key; another token gets 401 or 403; a removed package gets 404

#### Scenario: Too big
- **WHEN** a build has more than 64 MiB
- **THEN** the answer is 413 and nothing is stored

### Requirement: The decision before the click
Each package ready to deploy SHALL carry a `decision`, without any Job: `unchanged` when its build's validation
fingerprint (its `kms-deployer-prepared` entry) equals the running one (`shacl-validation-fingerprint`), `first`
when none runs, else `replace`. A build without a valid fingerprint SHALL not be ready.

#### Scenario: Another package runs
- **WHEN** a ready package's fingerprint differs from the running validation's
- **THEN** its `decision` is `replace`; with the same fingerprint `unchanged`; with no running validation `first`

### Requirement: Preparing again when the deployer's build changes
When the deployer's current build key changes, the backend SHALL prepare the packages not built for it again by
itself, the newest first, one at a time, never while another action runs or a Lease is held, and not again for a
key whose preparation failed. The package's verdict SHALL stay while it is prepared again.

#### Scenario: A new deployer image
- **WHEN** the key changes and nothing runs
- **THEN** one verify Job is started for the newest package, recorded as requested by `xana`; the next starts only after it ended

#### Scenario: A deploy runs
- **WHEN** a deploy Job runs or a Lease is held
- **THEN** no package is prepared again until it has ended

### Requirement: Deployed before the catch-up ends
`GET /api/kms/actions/{job}` SHALL give a deploy the phase `catching_up` from its first `kms-deployer progress:` line
with phase `catching-up` until its Job ends, with that line (`deployed`), the newest progress line and the newest
resync step (`step k/n name: started|done`).

#### Scenario: Catching up
- **WHEN** a deploy's log has the catching-up progress line and its Job still runs
- **THEN** its phase is `catching_up` and `deployed` holds that line; once the Job ends, the phase is `finished` with the outcome

### Requirement: Package server for the deployer only
`GET /internal/kms/packages/{digest}` SHALL serve the package only to a bearer token that a TokenReview with
audience `kms-deployer-package` accepts as the deployer's service account in the platform's namespace.

#### Scenario: The deployer
- **WHEN** the deployer's Job asks with its projected token
- **THEN** it gets 200 and the package's bytes

#### Scenario: Anyone else
- **WHEN** a request has no token, a token of another account, or another audience
- **THEN** it gets 401 or 403 and no bytes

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
