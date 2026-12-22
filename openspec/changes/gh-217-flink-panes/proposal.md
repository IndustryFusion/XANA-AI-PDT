Issue: #217

## Why

The Flink area had grown into one long page: the cluster and the jobs side by side, Kafka below, and the KMS packages at the end. An operator who wanted to know whether stream processing runs had to scroll past the deployment controls, and one who deployed had the health in the way. Two questions had no answer at all: why a Flink job restarted (its exceptions were only in Flink's own web interface), and who deployed, undeployed or imported which package and what came of it, including the attempts that were refused or never started. The record of the KMS section lists only actions whose Job was created.

## What Changes

- **Three panes.** The Flink area becomes a tab list of three panes, each with its own address: Health (`/flink#health`, the default: the cluster, headed by the one verdict on stream processing and the time of the reading, beside Kafka; no other section repeats the verdict), Deployment (`/flink#deployment`: the jobs with their backpressure and Undeploy…, and the KMS packages) and Logs (`/flink#logs`). Choosing a pane adds a history entry; Back, Forward and reload keep the pane; arrow keys, Home and End move between the panes; an unknown or missing pane name shows Health. The System screen's panes use the same addresses and keys, unchanged.
- **A job's exceptions and restarts.** The Logs pane shows, for a job chosen from the jobs Flink lists (the validation first), its state, how often Flink restarted it, and its latest 10 exceptions, newest first: when, the exception's class and message, how many came with it, the task, where it ran, and the stack trace on request.
- **The history of KMS actions.** The backend records every deploy, undeploy and import an operator asks for that reaches the KMS area's own checks: refused ones, ones whose Job could not start, and started ones as running until their Job's end is read, then OK or failed with a one-line reason. Each entry names when, who (the operator's username, `xana` without one), the action, target, dry run, package, Job, result and reason; never a token or a request body. A failing write never stops the action. The history keeps at most 1,000 entries and none older than 365 days (settings `KMS_HISTORY_MAX_ENTRIES`, `KMS_HISTORY_MAX_AGE_DAYS`; chart keys `kmsHistoryMaxEntries`, `kmsHistoryMaxAgeDays`), pruned whenever an entry is added. The Logs pane lists the latest 50 under "History of KMS actions"; the KMS packages section's list is named "Deployer runs", each with a one-line explanation, and a success reads "Succeeded" in both.
- **New routes.** `GET /api/streaming/flink/jobs/{job_id}/exceptions?limit=&fresh=` (read class; `limit` 1 to 50, default 10) and `GET /api/kms/history?limit=` (the KMS area's read class; `limit` 1 to 200, default 50). A migration adds the table `kms_history`.
- **Data interface.** `getJobExceptions` in the `streaming` area and `listKmsHistory` in the `kms` area, on the backend source and the mock; the mock's validation job has restarted twice with two exceptions, and its history starts with an earlier dry run and a refused undeploy.
- **Read-only where one may not act.** A role that may not act sees the Deployment pane without upload, deploy, undeploy, remove or prepare, and the Logs pane in full.

No **BREAKING** change: existing routes and their answers stay as they are; the Flink area's address `/flink` shows Health.

## Out of Scope

- Exporting the history of KMS actions.
- Recording uploads, removals and preparing again in the history; they stay in the KMS section's record as before.
- Flink's task manager logs, job manager logs or metrics other than the restart count.
- Changing a job from the Logs pane (restart, cancel, savepoints).
- Merging the KMS section's record and the new history into one list.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `operator-ui/stream-processing`: the Flink area in three panes with addresses; the stream-processing health as one verdict, only in the Cluster section; a job's exceptions and restarts in the Logs pane.
- `operator-ui/kms-packages`: the KMS packages section in the Deployment pane with its list named "Deployer runs"; the history of KMS actions in the Logs pane.
- `backend/stream-processing-api`: the exceptions route and what it answers.
- `backend/kms-deploy-api`: the history route; the history bounded by count and age; every deploy, undeploy and import recorded in the history; a refusal now stores the history's entry.
- `operator-ui/data-source`: `getJobExceptions` and `listKmsHistory` on the backend source and the mock; the mock's restarts and exceptions.

## Impact

- Backend: `backend/app/streaming.py`, `backend/app/api/streaming.py`, `backend/app/kms.py`, `backend/app/api/kms.py`, `backend/app/config.py`, `backend/.env.example`, `backend/migrations/013_kms_history.sql`; tests in `backend/tests/test_streaming.py`, `test_kms.py`, `test_route_classes.py`, `test_user_admin_log.py`.
- Helm: `helm/values.yaml.gotmpl`, `helm/environment/default.yaml`, `helm/test/check_values.py`, `helm/README.md` (the two history settings).
- Frontend: `frontend/src/ui/panes.js` (shared by the System screen and the Flink area), `frontend/src/features/flink/Flink.jsx`, `verdict.js`, `FlinkLogs.jsx`, `KmsPackages.jsx`, `flink.css`, `frontend/src/features/system/System.jsx`, `frontend/src/ui/status.js`, `frontend/src/data/interface.js`, the backend and mock sources of `streaming` and `kms`; unit tests in `frontend/tests/flink/` and `frontend/tests/data/`, two backend fixtures, end-to-end tests `frontend/e2e/flink.spec.js`, `kms.spec.js`, `accessibility.spec.js`.
- API: `GET /api/streaming/flink/jobs/{job_id}/exceptions`, `GET /api/kms/history` (new); `POST /api/kms/actions` writes a history entry; `GET /api/kms` and `GET /api/kms/actions/{job}` complete it.
- Database: the memory database gains `kms_history`.
- Docs: `backend/README.md`, `frontend/README.md`, `frontend/docs/data-interface.md`.
- Affected sections of architecture.md: "Frontend (`frontend/`)" (the Flink row), "API Layer (`app/api/`)" (the rows of `/api/streaming/*` and `/api/kms/*`) and "Memory Layer (`app/memory/`)" (the schema gains `kms_history`). The design names how the change stands to them.
