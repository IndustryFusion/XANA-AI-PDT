## Context

The Flink area (`operator-ui/stream-processing`, `operator-ui/kms-packages`) was one page: Cluster and Jobs side by side, Kafka below, KMS packages last. The System screen already has panes with addresses (`/system#health` … `#documents`), Back and Forward, and keyboard moves between tabs (`operator-ui/system-health`, "Panes of the System screen"). The backend reads Flink's REST interface for the overview and a job's backpressure (`backend/stream-processing-api`), and keeps the KMS section's record of deployer Jobs (`backend/kms-deploy-api`): an entry is written only once a Job was created, and completed when its progress is read, through `GET /api/kms/actions/{job}` or, for the latest 50 actions younger than 24 hours, through `GET /api/kms`. What was missing is described in proposal.md, "Why".

## Goals / Non-Goals

**Goals:** health, deployment and logs each on a pane of its own, reachable by address; a job's failures readable without Flink's own web interface; an account of every deploy, undeploy and import asked for, including those that never started a Job.

**Non-Goals:** a log viewer for Flink's processes; changing anything in Flink from the Logs pane; replacing the KMS section's record (the deployer runs).

## Decisions

### D1. One pane hook for the System screen and the Flink area

The System screen's address reader and its hook move into a shared module: a reader maps `#<id>` (case-insensitive, with aliases) to a known pane or the first, and the hook follows `hashchange` and `popstate` and pushes a history entry when a pane is chosen. The Flink area uses it with `health`, `deployment`, `logs`; the System screen keeps its five panes and the alias `manuals`. Keyboard moves come from the existing tab list component.

Alternatives: a second copy of the hook in the Flink area, which lets the two screens drift apart in how they read an address; routes per pane (`/flink/logs`), which the router would need for one area only and which differ from the System screen's addresses.

### D2. What goes on which pane

Health holds the Cluster section, which now shows the one verdict on stream processing and the time of the reading, beside Kafka. Deployment holds the Jobs section (with backpressure and Undeploy…) and the KMS packages. Logs holds a job's exceptions and the history of KMS actions. The overview is read once by the area and passed to the panes, so switching panes doesn't read Flink's overview again; a section that mounts with its pane (Kafka, KMS packages, the logs) reads its own source when shown.

Alternatives: keep the health only in Jobs, which leaves the Health pane without the one answer it is for; show it in both, which gave two verdicts that disagreed while Flink was down; put the jobs on the Health pane, which brings Undeploy… back next to the health.

### D3. A job's exceptions from Flink's exception history

`GET /api/streaming/flink/jobs/{id}/exceptions` asks Flink for the job (`/jobs/{id}`), its exceptions (`/jobs/{id}/exceptions?maxExceptions=<limit>`) and its restart count (`/jobs/{id}/metrics?get=numRestarts`). It uses `exceptionHistory` when Flink gives one, each entry one failure, newest first by its timestamp; a Flink without it gives `all-exceptions`, else its `root-exception`. Each entry keeps time, class (`exceptionName`; in the older form the first line's text before the colon), message (the first line's text after the colon), stack trace cut to 8,000 characters, task, location, TaskManager and the number of concurrent exceptions; class and message are cut to 500 characters. The task and location are read under both names Flink has used (`taskName`/`task`, `endpoint`/`location`). A restart count Flink doesn't give, or that can't be read, is null with a problem, not an error. The answer is cached per job and limit like the other readings, `fresh=true` bypasses it.

Alternatives: proxy Flink's answer as it is, which leaves the UI to know two formats and sends stack traces of any length; read the JobManager's log, which needs the Kubernetes API's log access and holds every job's lines.

### D4. A job id that is not one is `not_found`

An id that is not 32 lowercase hexadecimal digits is answered `not_found` before Flink is asked, as the backpressure route does; an id with a slash or `..` may not reach the route at all (404 or 422 from routing).

Alternatives: `invalid`, which is more exact but differs from the backpressure route and the UI's handling of both.

### D5. The history where the action starts

`KmsService.start` wraps the start of a deploy, undeploy or import: a refusal of kind `unavailable` or any other exception is written as `failed` (the reason the refusal's message, or for an unexpected error its type name), any other refusal as `refused`, a started Job as `running` with its name. When the Job's end is read (the same place that completes the KMS section's record), the entry becomes `ok` for `succeeded`, else `failed` with `<outcome>: <message>`; only an entry not yet ended is changed. Reasons are put on one line and cut to 300 characters. The operator is the token's `preferred_username`, `xana` when there is none. The package is the uploaded package's name, version and digest; for an unknown digest only the digest; for an undeploy the package the validation's state ConfigMap names, when it can be read. Each entry is also logged (`kms_history {json}`, `kms_history_finished {json}`). A failing write is logged as a warning and the action goes on.

Alternatives: extend the KMS section's record with refused entries, which would put attempts without a Job among the Jobs the record completes and counts for "latest 50", and change what "Every action recorded" means; a middleware on `POST /api/kms/actions`, which can't tell a refusal from a failed start or learn the Job's end.

### D6. A table of its own

Migration `013_kms_history.sql` adds `kms_history` (id, at, operator, action, target, dry_run, package name, version and digest, job, result, reason, finished_at) with indexes on time (`at DESC, id DESC`) and Job; no column for a token or a body. The in-memory store keeps the same entries for a backend without the memory database.

Alternatives: a log line only, which is gone with the Pod and can't be listed in the UI; a JSON column per entry, which makes the "no token, no body" rule a matter of discipline instead of schema.

### D7. The history's route uses the KMS area's read class

`GET /api/kms/history` is read with the class of `GET /api/kms` (a read role, or `kms-admin`), and changes nothing. With KMS deployment off it answers `enabled: false`, no entries and the reason, as the state does.

Alternatives: the plain read class, which would refuse the KMS deployer's role the history of its own actions; the KMS change class, which would hide from readers who may see the record.

## Decisions confirmed in review

- **Behaviour 1, two KMS records: both stay, named apart.** The KMS packages section's list (the deployer's Jobs, verify, remove and the build digests included) is called **Deployer runs**; the Logs pane's is **History of KMS actions**. Each has a one-line explanation under its heading, and `docs/data-interface.md` names both. A success reads "Succeeded" in both: the history's `ok` is labelled from the deployer runs' `succeeded` (`KMS_HISTORY_RESULT.ok` takes `KMS_OUTCOME.succeeded.label`); the values in the API stay `ok` and `succeeded`. Merging the two lists stays out of scope.
- **Behaviour 4, the stream-processing health: one verdict, shown once.** `streamVerdict` (`frontend/src/features/flink/verdict.js`) computes it once from the overview's reading: the overview's `health` while Flink is read, `unhealthy` with the error's message as the reason and `details.probe` as the address while it is refused, nothing before the first answer. Only the Cluster section of the Health pane shows it, with a Retry while Flink can't be read. The Jobs section shows no verdict, only a link to `#health`, and the error when Flink can't be read. Unhealthy rather than "unknown" while Flink can't be read, as before in the Jobs section and as the Kafka section says for Kafka: without Flink no job runs that anyone can see.
- **Behaviour 8, not every attempt is in the history: intended.** A signed-in operator with neither KMS role is refused by the route's class before the KMS area runs, and a body with an unknown target or action fails validation first; neither is recorded (scenario "Neither role"). Refused entries for lacking `kms-admin` therefore come from operators with `Factory-Admin`. The audit record (`audit {json}`) still logs every refused change.
- **Behaviour 12, the history is bounded.** At most `KMS_HISTORY_MAX_ENTRIES` entries (default 1,000) and none older than `KMS_HISTORY_MAX_AGE_DAYS` days (default 365), settings of the backend (`app/config.py`, `.env.example`) and of the chart (`kmsHistoryMaxEntries`, `kmsHistoryMaxAgeDays` in `helm/environment/default.yaml`, checked by `helm/test/check_values.py`). They are applied when an entry is added: the memory store keeps the newest within the age; the memory database deletes in the same transaction `WHERE at < now() - make_interval(days => <age>) OR id IN (SELECT id FROM kms_history ORDER BY at DESC, id DESC OFFSET <count>)`, both walking the index `kms_history_newest (at DESC, id DESC)`, which replaces the index on `at` in `013_kms_history.sql` and also serves the newest-first read. A `running` entry pruned before its Job ends is simply gone; its Job stays in the deployer runs.

## Behaviours to weigh in review

1. **Only deploy, undeploy and import.** Upload, removal and preparing again (verify, also XANA's own) are not in the history; they stay only in the deployer runs.
2. **A `running` entry can stay running.** Its end is learnt only when the Job's progress is read, through the action's route or `GET /api/kms` for the latest 50 actions younger than 24 hours. A Job that disappears before that leaves its entry `running` for good (until the history's limits delete it).
3. **Checked against a Flink stand-in only.** The exceptions route is tested against a stand-in of Flink's REST interface that answers in the `exceptionHistory` and `numRestarts` format Flink 1.20 and 2.x share, and in the older `root-exception` form; no running cluster of either version was asked.
4. **A non-hex job id is `not_found`, not `invalid`,** consistent with the backpressure route (D4).
5. **The two backend fixtures were generated, not recorded.** `streaming.getJobExceptions.json` and `kms.listKmsHistory.json` were produced from the backend's routes with test stand-ins for Flink and the deployer; each says so in its `note`.
6. **Refusals while KMS deployment is off are stored but not shown.** The refusal is written to the history; the route answers `enabled: false` until deployment is turned on, then lists them.
7. **The answer waits for the history.** A failed write never stops the action, but the request waits for the write, and for a refused undeploy also for reading which package the validation holds.
8. **Usernames for every reader.** Each reader of the KMS area sees who deployed, undeployed or imported, and who was refused, with the refusal's message.
9. **Only listed jobs in the Logs pane.** The job selector lists the jobs the overview lists (unfinished ones and the last of a name); exceptions of an earlier, finished instance can't be chosen. While the overview can't be read, the card shows that error, not the exceptions route's.
10. **The mock is simpler.** It names a signed-in operator `operator`, refuses a job it doesn't list as `not_found` without a hex check, and keeps its history in memory, like the rest of its KMS state, without the backend's limits.

## Conflicts with architecture.md and existing specs

- **architecture.md, "Frontend (`frontend/`)", the Flink row:** described one page with the KMS section; the branch rewrites it for the three panes and the Logs pane.
- **architecture.md, "API Layer (`app/api/`)":** the `/api/streaming/*` row lacked the exceptions route and the `/api/kms/*` row the history; both are updated on the branch.
- **architecture.md, "Memory Layer (`app/memory/`)":** the schema gains `kms_history`; added on the branch.
- **operator-ui/stream-processing, "Flink area":** "The Cluster section SHALL be left of the Jobs section … with Kafka below" is replaced: Cluster beside Kafka in the Health pane, Jobs in the Deployment pane. "Stream-processing health" moves from the Jobs section to the Cluster section, computed once; the Jobs section links to it.
- **operator-ui/kms-packages, "Every action recorded":** the list is named "Deployer runs" with a one-line explanation and lists verify and removals by name; the requirement is modified.
- **backend/kms-deploy-api, "Who may change anything":** "refused … with nothing stored or created" no longer holds; a refused deploy, undeploy or import stores its history entry. The requirement is modified.
- **operator-ui/system-health, "Panes of the System screen":** unchanged in behaviour; its implementation is shared with the Flink area.
- **backend/authentication, "Each route's role":** unchanged; both new routes have a declared class, checked by the route-table test.

## Risks / Trade-offs

- [Flink changes the exception format again] → the route reads both known key names and falls back to the root exception; an unknown shape gives fewer fields, not an error.
- [The history table grows] → bounded by count and age, pruned on every write through the index `(at DESC, id DESC)` (Decisions confirmed in review, behaviour 12).
- [A stale `running` entry misleads] → the reason and the KMS section's record still show the Job; see behaviour 2.
- [Stack traces may hold internal addresses] → they are shown only to readers, as Flink's own interface shows them, and cut to 8,000 characters.

## Migration Plan

Migration `013_kms_history.sql` creates the table with `IF NOT EXISTS`; the history starts empty, earlier actions stay only in the record. Rolling back leaves the table unused. `/flink` without a pane shows Health; older links to `/flink` keep working.
