## 1. Backend

- [x] 1.1 Tests first (`tests/test_kms.py`). Verified: the tests fail before 1.2 and pass after.
  - package identity: valid, digest, missing `kms.yaml`, tampered, an entry `SHA256SUMS` lists but the archive lacks, format 2, the size limit;
  - roles, for deploy and for upload, import, verify and remove; the `package`/`verify` pair and `PREPARED_URL`;
  - upload and dedupe;
  - the Job body: deploy, undeploy and import env, `REQUESTED_BY`, nothing else changed; any other pair `invalid`;
  - progress from the logs and the termination message, exit codes;
  - the record, also completed by `GET /api/kms` for actions nobody watched;
  - the package server: token ok, wrong user, wrong audience, none, unknown digest;
  - disabled.
- [x] 1.2 `app/kms.py`, `app/api/kms.py`, migration `009_kms.sql`, settings. Verified: 1.1, ruff, `test_config`.
- [x] 1.3 Tests first, then: verification and preparation at upload (one verify Job, `verification` and `preparation` per package, deploy and import refused while rejected or verifying, verify again, an upload that survives a refused Job), the build store (migration `011_kms_prepared.sql`, PUT/GET with the deployer's token, the size limit), preparing again for a new build key (`KMS_PREPARE_INTERVAL_S`, one Job at a time, never beside another action or a held Lease), the `decision` from the prepared fingerprint, and a deploy's `phase`, `deployed`, `progress` and `resync`. Verified: `tests/test_kms.py`, also against PostgreSQL.
- [x] 1.4 Tests first, then: `DELETE /api/kms/packages/{digest}` for the upload role, refused for the running package or while an action with it has not ended, recorded and logged. Verified: `tests/test_kms.py`, also against PostgreSQL.

## 2. Frontend

- [x] 2.1 Tests first: the `kms` area shapes (mock and recorded backend) and the section. Verified: the tests fail before 2.2 and pass after.
  - state, without a role, upload, the status column (incl. a check the platform refused to start);
  - the deploy dialog with its decision and the optional dry run;
  - undeploy on the validation job;
  - progress, catching up, failed, busy;
  - a running action's time, step and log;
  - remove, the record.
- [x] 2.2 Interface, docs, backend source, mock with dev controls (reject, fail verify, fail prepare, new build, fail catch-up), the section and the shared action dialog (`features/kms/KmsAction.jsx`, each action started once). Verified: `tests/flink/kms.test.jsx`, `tests/flink/kmsRunning.test.jsx`, lint, coverage > 80 %.
- [x] 2.3 The Data Explorer's import takes a `.kms.zip` or an uploaded package: it waits for the verification, says that a package import merges, then the dry run counts, import, progress. Verified: `tests/explorer/kmsImport.test.jsx`.
- [x] 2.4 The `kms.*` fixtures recorded from the public `example` package on a running platform. Verified: `tests/data/backendShapes.test.js`.
- [x] 2.5 End-to-end on the mock source (`e2e/kms.spec.js`): upload, deploy with its decision and with a dry run, undeploy, remove, a rejected package, the Data Explorer's import. Verified: the Playwright run passes.

## 3. Chart

- [x] 3.1 `kmsDeploy` values, settings, the TokenReview ClusterRole and its binding; render checks for off and on. Verified: the repository's helm checks pass.

## 4. Verification

- [x] 4.1 On a platform with the deployer, XANA's backend listed in its `kmsDeployer.callers`: upload the public `example` package (verified, ready), import its model twice (dry run, import, again only updates), deploy to the validation and undeploy, and see a new deployer build prepare the packages again. Verified: the outcomes in the record. Done on a platform installation with the deployer of DigitalTwin #1334: `example 1.0.0` uploaded, verified and ready; its model imported (dry run 8 create, import 8 create, again 0 create and 8 update); deployed to the validation from its prepared build without a dry run (decision unchanged, shown before the click; succeeded in 13 s; the running job kept); a real undeploy and deploy with an earlier build of this change, before the preparation at upload; three uploaded packages prepared again one at a time after a new deployer build; the `kms.*` fixtures recorded from it. "Deployed, catching up" needs a deploy that replaces the validation and is covered by `tests/test_kms.py`, `tests/flink/kms.test.jsx` and `e2e/kms.spec.js`.
- [x] 4.2 Each scenario of the deltas listed in the pull request with the test or check that verifies it. Verified: the pull request's table.
