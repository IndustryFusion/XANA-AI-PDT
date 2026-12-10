# KMS packages: deploy the validation in the Flink area, import the model in the Data Explorer

Issue: #170

## Why

Deploying a knowledge (KMS) package to the platform's validation (Flink), or importing its model into the Data Explorer's NGSI-LD data, is a manual `make` run today.

The platform now has a deployer Job with a fixed contract (DigitalTwin #1334, change gh-1328):
- the Job template ConfigMap `kms-deployer-job`, and a caller Role;
- the package is fetched from an in-cluster URL, with a required digest and an audience-bound token;
- the deployer prepares (builds) a package ahead and keeps the build key and the per-package fingerprints in `kms-deployer-prepared`;
- the result comes in the termination message.

XANA should drive it for the operators who are allowed to. It checks and builds a package once, at upload, so that a deploy takes about a minute and its effect is known before the click. It also keeps a record of who did what.

## What Changes

**The KMS packages section** in the Flink area, below Kafka (the sibling change `gh-170-flink-page` adds the area):
- It shows what the **Validation (Flink)** holds now, by package name, version and digest.
- **Upload** of a `.kms.zip`. XANA reads its name, version and digest the way the deployer does.
  - One deployer Job verifies and builds the package. The list shows its status: Preparing…, Ready to deploy, Rejected with the problems, Not prepared, Prepare failed, with Prepare again.
  - When the deployer's build key changes, XANA prepares the packages again, one at a time.
- **Deploy to Validation…** per package (it replaces what the validation holds):
  - the dialog states at once what the deploy does (unchanged, replaces the running validation, first deploy), from the prepared fingerprint;
  - Deploy needs no dry run, which stays an option;
  - after confirming: progress by step, the step log and the result. The progress shows "Deployed, catching up" once the validation runs the new package, until the resync ends.
- **Remove…** an uploaded package from the list, after a confirmation. This is not possible for the package the validation runs, nor while an action with the package has not ended.
- **Every action recorded**: who, when, what, dry run or not, package, digest, outcome. An action also gets its outcome when nobody watched its progress.

**Elsewhere:**
- **Undeploy…** of the validation is an action on the validation job in the Jobs section, with a dry run first and a confirmation.
- The **Data Explorer's import** also takes a `.kms.zip`, or a package uploaded before.
  - The deployer's `import` upserts the package's main model, idempotently, with no deployment state and nothing to undeploy.
  - The import waits for the verification, and shows the dry run's counts (entities, create, update) first.
- A running dry run or action shows how long it runs, its current step and the newest lines of the Job's log.

**Who may:** deploy and undeploy the validation with `kms-admin`; upload, import and remove with `Factory-Admin` or `kms-admin`.

**Backend:**
- routes under `/api/kms`;
- the packages, their builds and the record in the memory database;
- a package server reachable only inside the cluster. It serves the package and stores and serves its build, and checks the deployer's token with a TokenReview;
- Jobs created from the template.

**Chart:**
- off by default (`kmsDeploy.enabled`);
- when on, the settings, and a ClusterRole that only creates TokenReviews, bound to the backend's ServiceAccount;
- the Job-creating permissions come from the platform's chart (`kmsDeployer.callers`), not from XANA's.

## Capabilities

### New Capabilities
- `operator-ui/kms-packages`: the KMS packages section, the undeploy on the validation job, the Data Explorer's package import.
- `backend/kms-deploy-api`: packages, verification and preparation, actions, the record, the package server.

### Modified Capabilities
- `operator-ui/data-source`: the `kms` area, mock and backend.
- `deployment/kubernetes`: the `kmsDeploy.*` values and the TokenReview ClusterRole.
- `operator-ui/data-explorer`: *Import replaces* says what a package import does instead (it merges).

## Out of Scope

- Building, testing or publishing packages, or editing them; more than one package per target.
- Queueing: a target that is busy is reported as busy, not queued.
- Deploy options of the deployer (SPARQL engine, shared joins, …): the platform's defaults apply.
- Cancelling a running Job.

## Impact

- **Backend:**
  - a new module and routes;
  - migrations `009_kms.sql` and `011_kms_prepared.sql`;
  - settings `KMS_DEPLOY_ENABLED`, `KMS_ADMIN_ROLE`, `KMS_IMPORT_ROLE`, `KMS_PACKAGE_BASE_URL`, `KMS_DEPLOYER_SERVICE_ACCOUNT`, `KMS_JOB_TEMPLATE`, `KMS_PREPARE_INTERVAL_S`;
  - PyYAML declared (already installed).
- **Frontend:** a new area `kms`, the section, a shared action dialog, and the `.kms.zip` path of the Data Explorer's import.
- **Chart:** values, a ClusterRole and ClusterRoleBinding (TokenReview only), settings.
- **Dependencies:** the platform's deployer (DigitalTwin gh-1328), and its `kmsDeployer.callers` listing XANA's backend.
- **architecture.md:** the Flink area's row, the API table (`/api/kms/*`, the cluster-internal package server) and the schema (`009_kms.sql`, `011_kms_prepared.sql`). No conflict with architecture.md; the one conflict with an existing spec (*Import replaces*) is resolved by this change's delta.
