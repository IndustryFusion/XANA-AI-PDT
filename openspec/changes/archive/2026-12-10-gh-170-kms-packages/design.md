# Design: KMS packages

## Decisions

### 1. Driving the deployer's Job contract (contract 1)
XANA reads ConfigMap `kms-deployer-job` (`job.json`), sets `metadata.name`
(`kms-xana-<target>-<action>-<utc yyyymmddhhmmss>-<4 hex>`) and env `TARGET`, `ACTION`, `DRY_RUN`, `REQUESTED_BY`
(the deployer's one way to learn who asked; it ignores annotations) and, for deploy and import,
`PACKAGE_SOURCE=url`, `PACKAGE_URL`, `PACKAGE_DIGEST`. Nothing else of the template changes (the platform's
admission policy refuses it). The pairs: validation `deploy`/`undeploy`, model `import`, package `verify` (the
deployer answers any other pair with exit 2); deploy and verify also get `PREPARED_URL` (decision 8); XANA refuses the others before creating a Job.
Progress comes from the Pod's log (`<ts> kms-deployer: <step> started|completed|failed: <reason>`), the result from
the termination message (≤ 4096 B; else the last log line `kms-deployer result: …`), the exit code 0–5 maps to
`succeeded, failed, invalid, rejected, busy, precondition`.
- Alternative: a XANA-side deploy (calling Flink and the broker itself). Rejected: duplicates the platform's
  recipe, which lives in the platform's Job.

### 2. Package identity
On upload XANA opens the zip: `kms.yaml` gives `name`, `version`, `format` (refused above 1); the digest is
`sha256:` + SHA-256 of the entry `SHA256SUMS`, as the kms-package contract defines; every other entry must be listed
there with its SHA-256. A package that fails is refused with the reason. The Job verifies again (`verify` step).
Packages are kept in the memory database (`kms_packages`, at most 40 MB each: sent as base64 JSON, that stays below the proxy's body limit of 64 MB), so a backend
restart keeps them.
- Alternative: take name and version from the file name. Rejected: the deployer checks the digest, and XANA must name a package the way the deployer does.

### 3. Package server
`GET /internal/kms/packages/{digest}` on the backend's port. Not under `/api`, so the frontend's proxy and the
Ingress never reach it. It answers 200 with the zip only for `Authorization: Bearer <token>` that a TokenReview
with audience `kms-deployer-package` accepts as `system:serviceaccount:<platform ns>:<KMS_DEPLOYER_SERVICE_ACCOUNT>`;
else 401/403, unknown digest 404. `PACKAGE_URL` = `KMS_PACKAGE_BASE_URL` (the chart sets
`http://<release>-backend.<namespace>.svc.cluster.local:8000`) + that path.
TokenReview is cluster-scoped: the chart adds a ClusterRole with only `create` on `tokenreviews`.
- Alternative: hand the package over in a ConfigMap, or by a link reachable from outside the cluster. Rejected: a ConfigMap holds at most 1 MiB, and an outside link would expose the package. The TokenReview binds the fetch to the deployer's service account.

### 4. Dry run, then confirm
Undeploy… and an import first start the same action with `DRY_RUN=true`; the dialog shows the decision (undeploy) or
the counts (import) and what the validation holds now, from its state ConfigMap (`shacl-validation-fingerprint`).
Confirm starts the real action. A deploy shows its decision at once instead (decision 8), and its dry run is an
option with the same dialog. A busy target (exit 4) shows the Lease holder and since when. Undeploy… is an action on
the validation job in the Jobs section: the operator acts on what runs, and the KMS section keeps upload and Deploy
to Validation….
- Alternative: start the real action without a dry run. Rejected for undeploy and import: the dry run shows what goes, or how many entities change, before anything happens. For a deploy, the prepared fingerprint gives the same answer at once.

### 5. Who may
`kms-admin` (setting `KMS_ADMIN_ROLE`) deploys and undeploys the validation; `Factory-Admin` (`KMS_IMPORT_ROLE`,
whoever may change data) or `kms-admin` uploads and imports. Each as a realm role or a role on the platform's client,
from the signed-in operator's token. Otherwise upload and actions answer `unauthorized` and the UI shows no buttons.
With sign-in off, nobody may.
- Alternative: one role for everything. Rejected: replacing the validation raises its alerts again platform-wide, while importing data is what `Factory-Admin` already may do in the Data Explorer.

### 6. The record
`kms_actions` (job, target, action, dry_run, package name/version/digest, requested_by, requested_at, outcome,
exit_code, result JSON, finished_at), written when an action starts and completed when its result is read: by the
dialog's progress, and by `GET /api/kms` for every listed action still open (a dialog closed while the Job ran
would otherwise leave the action without an outcome). A Job older than its 24 h is gone and its action
stays open. The section lists the latest 50. Uploads are recorded in `kms_packages` (uploaded_by, uploaded_at).
Imports are recorded too: it is XANA's audit of who did what, not a deployment state; the deployer keeps none for
the model, and there is nothing to undeploy.
- Alternative: the deployer's Jobs as the record. Rejected: they are gone after 24 h, and they don't hold uploads or removals.

### 7. Import in the Data Explorer, not a model target
The Data Explorer's existing import takes a `.kms.zip` beside JSON: XANA uploads it (it then lists with the uploaded
packages, so one can be imported again from there), runs the deployer's `import` as a dry run (entities, create,
update), and on confirm the import with its progress. The deployer unpacks the package and upserts the main model,
the latest value per attribute and datasetId, merging into existing entities; importing again only updates.
- Alternative: unpack in XANA's backend and reuse the JSON import. Rejected: the deployer already knows the
  package format (main model vs. submodules, several timestamps per attribute), one source of truth.

### 8. Prepare at upload, deployed early (a deploy in about a minute)

- The upload's `verify` Job also builds the package and PUTs the build (a tgz of about 2 MB) to
  `/internal/kms/packages/{digest}/prepared` (`PREPARED_URL`, the deployer's projected token as for the package);
  XANA stores it next to the package (table `kms_builds`, gone with the package). Deploy Jobs get the same URL and
  fetch it; the deployer checks its integrity against its entry in `kms-deployer-prepared` and builds itself when it
  is not usable. A failed build does not reject the package.
- No verdict ConfigMap: XANA's record is the verdict. A verdict stays while a package is
  checked again, so a re-prepare never blocks a deploy.
- `kms-deployer-prepared` holds the current build key `build` (written by the deployer's post-upgrade hook and by
  every deployer Job at its start, since the image can change under the same tag) and one entry per package. XANA
  looks every `KMS_PREPARE_INTERVAL_S` (60 s) and prepares the packages not built for the key, the newest first, one
  Job at a time, never beside another action or a held Lease; a failure for a key is retried by hand only.
- A deploy logs `kms-deployer progress: {phase, validation, job, step, steps}`; the first `catching-up` line means the
  validation runs the new package. XANA shows "Deployed, catching up" with the resync's `step k/n name` lines; the
  Job, its Lease and its outcome go on to the end (a failure afterwards: "Deployed, catch-up failed").
- No waiting before the click: each `kms-deployer-prepared` entry carries its build's validation
  `fingerprint`; compared with `shacl-validation-fingerprint` it gives the decision (unchanged, replace, first) at
  once, so the deploy dialog needs no dry-run Job; the dry run stays an option. The watch's first round waits one
  interval (at startup the memory database may not be migrated yet).
- Alternative: build at deploy time only. Rejected: a big package's build takes minutes, and the deploy's effect would be known only after a dry run of the same length.

## Architecture

No conflict with architecture.md. One conflict with an existing spec: `operator-ui/data-explorer` *Import replaces*
says an import replaces entities and removes attributes not in the file, while a package import merges. The delta
modifies it: a JSON file or URL import still replaces; a package import says that it merges. Otherwise:
- the backend drives the platform's deployer through its published Job contract;
- its only new route outside `/api` (the package server) is reachable inside the cluster only, never through the frontend's proxy or the Ingress.

## Risks / Trade-offs
- The deployer's Job reads the package within its 600 s token lifetime; a backend restart in between only fails
  that Job (`rejected`, nothing changed).
- Job and Pod are kept by the deployer for 24 h (`ttlSecondsAfterFinished`); an action older than that shows the
  stored result only.
