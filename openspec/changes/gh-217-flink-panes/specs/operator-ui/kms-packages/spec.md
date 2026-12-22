## ADDED Requirements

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

## MODIFIED Requirements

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
