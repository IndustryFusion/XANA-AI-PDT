# operator-ui/kms-packages Specification

## Purpose

The KMS packages section of the Flink area: operators upload a package, see whether it is checked and ready, see what a deploy would change before they start it, and deploy, undeploy or remove packages and follow each action to its end.

## Requirements

### Requirement: What the validation holds
The Flink area SHALL have a KMS packages section, in its Deployment pane, that shows the package the validation
(Flink) holds by name, version and digest, or that it holds none, and whether an action holds it busy. The model is
not a deployed target: the Data Explorer imports a package's main model (see "Import a KMS package into the Data
Explorer").

#### Scenario: Deployed
- **WHEN** the validation holds `example 0.9.0`
- **THEN** the section shows `example 0.9.0` with its digest

#### Scenario: Nothing deployed
- **WHEN** the validation holds no package
- **THEN** the section says that no package is deployed

### Requirement: Who may act
Upload SHALL be offered to an operator with the role `Factory-Admin` or `kms-admin`; Deploy to Validation… and
Undeploy… of the validation only to one with `kms-admin`. Others SHALL see the state and the record, and which role
may act.

#### Scenario: Neither role
- **WHEN** an operator with neither role opens the section
- **THEN** there is no upload and no Deploy…, and it says "Only an operator with the role Factory-Admin or kms-admin can upload packages."

#### Scenario: Factory-Admin only
- **WHEN** an operator with `Factory-Admin` but not `kms-admin` opens the section
- **THEN** upload is offered, Deploy… and Undeploy… are not, and it says that only `kms-admin` can deploy to the validation

### Requirement: Upload a package
An operator who may upload SHALL be able to upload a `.kms.zip`, which is then listed with its name, version,
digest, who uploaded it and when; a file that is not a valid package SHALL be refused with the reason.

#### Scenario: Valid
- **WHEN** the operator uploads `example-1.0.0.kms.zip`
- **THEN** `example 1.0.0` is listed with its digest

#### Scenario: Not a package
- **WHEN** the operator uploads a zip without `kms.yaml`
- **THEN** it is refused, saying that `kms.yaml` is missing

### Requirement: A package is checked and built once, at upload
An uploaded package SHALL be checked and built once; the list SHALL show its status (Preparing…, Ready to deploy,
Rejected with the problems, Not prepared, Prepare failed with the reason and Prepare again) and offer Deploy only for
a package neither rejected nor without a first verdict. Every check SHALL be in the record.

#### Scenario: Ready
- **WHEN** the operator uploads `example 1.1.0`
- **THEN** it shows Preparing…, its Deploy is disabled, then it shows Ready to deploy and Deploy is enabled, and the record lists Verify `example 1.1.0` succeeded

#### Scenario: Rejected
- **WHEN** the verification rejects the uploaded package
- **THEN** it shows Rejected with each problem (severity, message, file), Deploy stays disabled saying the verification rejected it, and Remove… is offered

#### Scenario: The check or the build failed
- **WHEN** the verify Job ran but failed, or verified the package but could not build it
- **THEN** the package shows Prepare failed with the reason and Prepare again, and it can still be deployed

#### Scenario: The check could not start
- **WHEN** the platform refuses to start the verify Job
- **THEN** the upload is kept, the package shows Not prepared with Prepare again, and it can still be deployed

#### Scenario: A new deployer build
- **WHEN** the deployer's build key changes
- **THEN** the packages that are not rejected show Preparing… one after the other, stay deployable meanwhile, and the record lists each check as requested by xana

### Requirement: Deploy without waiting
The deploy dialog SHALL show at once what a deploy of a ready package does (Unchanged, Replaces the running validation,
or First deploy) and enable Deploy without a dry run, which SHALL stay an option; for a package not prepared it SHALL
say that the deploy takes longer, and enable Deploy too.

#### Scenario: Ready
- **WHEN** the operator opens Deploy for a ready package while another package runs
- **THEN** the dialog says it replaces the running validation, and Deploy starts the deploy without a dry-run Job

#### Scenario: Not prepared
- **WHEN** the operator opens Deploy for a package whose preparation failed
- **THEN** the dialog says the deployer checks and builds it first, so the deploy takes longer, and Deploy is enabled

### Requirement: Deployed, catching up
A deploy's progress SHALL show "Deployed, catching up" with the resync's step (Step k of n: name) once the validation
runs the new package, and at its end "Deployed and caught up" or "Deployed, catch-up failed" with the outcome.

#### Scenario: Catching up
- **WHEN** the operator confirms a deploy and the deployer reports the new validation running
- **THEN** the dialog shows Deployed, catching up with the current step, while other actions on the validation answer busy, then Deployed and caught up and Succeeded

### Requirement: The Data Explorer's import waits for the verification
The Data Explorer's import of a `.kms.zip` SHALL show the package's verification, start its dry run only once the
package is not being verified, and offer no import for a rejected package.

#### Scenario: Rejected in the Data Explorer
- **WHEN** the operator imports a `.kms.zip` that the verification rejects
- **THEN** the dialog shows Verifying…, then Rejected with the problems, and no dry run or Import

### Requirement: Remove a package from the list
An operator who may upload SHALL be able to remove an uploaded package from the list after a confirmation that says
only the uploaded file goes: the validation, the imported entities and the record stay as they are. The package the
validation runs SHALL NOT be removable (its Remove… is disabled, saying why), nor one an action with it other than its
verification has not ended. The removal SHALL be recorded: who, when, which package.

#### Scenario: Remove
- **WHEN** the operator chooses Remove… of `example 1.2.0` and confirms
- **THEN** `example 1.2.0` is no longer listed and the record's latest entry is "Removed from the list", `example 1.2.0`, by the operator

#### Scenario: The running package
- **WHEN** the validation runs `example 1.0.0`
- **THEN** its Remove… is disabled, and a removal requested anyway is refused as a conflict

### Requirement: A dry run before undeploy and import
Undeploy… and a package import SHALL first run the action as a dry run and show its result: for the undeploy what the
validation holds now, which it removes; for an import the counts entities, create and update. A deploy's dry run,
chosen in its dialog, SHALL show whether the running job stays (unchanged) or is replaced, and what it replaces. Only
confirming SHALL start the real action.

#### Scenario: A deploy's dry run
- **WHEN** the operator chooses Dry run in the deploy dialog of `example 1.0.0` while the validation holds `example 0.9.0`
- **THEN** the dialog shows "Replaces example 0.9.0" and the dry run's decision, and nothing is deployed until the operator confirms

#### Scenario: Cancel
- **WHEN** the operator closes the dialog after the dry run
- **THEN** no further action is started

#### Scenario: Busy
- **WHEN** the dry run finds the target busy with another action
- **THEN** the dialog says so, naming the holder and since when, and offers no confirm

### Requirement: Undeploy the validation from its job
The Jobs section SHALL offer Undeploy… on the validation job to an operator with `kms-admin` while a package is
recorded as deployed to the validation, with the dry run first and a confirmation; when the validation is recorded
but Flink runs no job of it, the Jobs section SHALL say so and offer Undeploy… there.

#### Scenario: Undeploy
- **WHEN** an operator with `kms-admin` chooses Undeploy… on the job `iff/shacl-validation` and confirms after the dry run
- **THEN** the validation is undeployed, and the KMS packages section shows that no package is deployed

#### Scenario: Without the role
- **WHEN** an operator without `kms-admin` looks at the Jobs section
- **THEN** no job offers Undeploy…

### Requirement: Progress and result
After confirming, the dialog SHALL show the action's steps as they start, complete or fail, the step log, and the
result with its outcome; a failed action SHALL name the step and the reason.

#### Scenario: Succeeds
- **WHEN** the confirmed deploy completes
- **THEN** the dialog shows each step completed and the outcome succeeded, and the validation shows the new package

#### Scenario: Fails
- **WHEN** the deploy fails in step `deploy`
- **THEN** the dialog shows that step failed with its reason, and the outcome failed

### Requirement: A running action shows that it moves
While a dry run or action has not ended, the dialog SHALL show how long it runs (or waits for the deployer to start),
its current step, and the newest lines of the Job's log, read again on every poll.

#### Scenario: A long build
- **WHEN** the dry run of a big package runs the shacl2flink build for minutes in its deploy step
- **THEN** the dialog shows "Running for <n> min <s> s", "Step deploy" and the build's newest log lines, which follow the log as the Job writes it

### Requirement: Every action recorded
The KMS packages section SHALL list, as "Deployer runs" with a one-line explanation, the latest actions with who, when,
what (verify, deploy to or undeploy from the validation, import into the Data Explorer, a removal), dry run or not,
package, digest and outcome; a success reads Succeeded, as in the history of KMS actions. An action SHALL get its
outcome also when nobody watched its progress.

#### Scenario: After a deploy
- **WHEN** `alex` ran a dry run of the deploy of `example 1.0.0`, then deployed it to the validation
- **THEN** the deployer runs list the dry run and the deploy by `alex`, with the time, the digest and their outcomes

#### Scenario: Dialog closed while running
- **WHEN** the operator closed the dialog while the deploy's Job ran, and the Job has succeeded since
- **THEN** the deployer runs show the deploy as Succeeded

#### Scenario: Two lists named apart
- **WHEN** the operator opens the Deployment pane, then the Logs pane
- **THEN** the KMS packages section names its list "Deployer runs" and the Logs pane "History of KMS actions", each with a one-line explanation of what it holds

### Requirement: Import a KMS package into the Data Explorer
The Data Explorer's import SHALL also take a `.kms.zip`, or a package uploaded before, from an operator with
`Factory-Admin` or `kms-admin`: it imports the package's main model through the platform's deployer (create the
entities that don't exist, update the others, keep their other attributes, remove nothing), idempotently, with no
deployment state and nothing to undeploy. The upload SHALL be listed with the uploaded packages.

#### Scenario: A .kms.zip
- **WHEN** the operator picks `example-1.1.0.kms.zip` as the import file
- **THEN** it is uploaded, the dry run shows how many entities are created and updated, and confirming imports them with the progress and result

#### Scenario: Again
- **WHEN** the operator imports a package already imported
- **THEN** the dry run counts only updates and no creates

#### Scenario: Without the role
- **WHEN** an operator with neither role picks a `.kms.zip`
- **THEN** it is refused with the roles that may import

### Requirement: The history of KMS actions
The Logs pane SHALL have a section "History of KMS actions", with a one-line explanation, listing its latest 50
entries newest first: when, who, the action (marked when a dry run), the package's name (else its digest), its version,
and the result (Running, Succeeded, Failed or Refused) with its reason. It SHALL be shown to every operator who may
read the KMS area, with no action in it.

#### Scenario: After a deploy
- **WHEN** the operator deploys `example 1.0.0` to the validation and the deploy succeeds, then opens the Logs pane
- **THEN** the newest entry names the operator, Deploy to Validation (Flink), `example`, `1.0.0` and Succeeded, as the deployer runs name the deploy's outcome

#### Scenario: A refusal
- **WHEN** an undeploy was refused to `kim` for lacking `kms-admin`
- **THEN** the history lists it with `kim`, Undeploy from Validation (Flink), the package the validation held, Refused and the reason

#### Scenario: A role that may not act
- **WHEN** an operator without `Factory-Admin` and `kms-admin` opens the Logs pane
- **THEN** the history is listed in full, and the pane offers no button

#### Scenario: Off
- **WHEN** KMS deployment is off
- **THEN** the KMS actions say that KMS deployment is off in this XANA
