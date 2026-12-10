# Design: Flink tab

## Context

On the platform, one Flink session cluster (a FlinkDeployment, REST service `flink-deployment-rest`) runs the
`Core Services` job and one job per BeamSqlStatementSet (the SHACL validation is the statement set
`shacl-validation`; its job is named `iff/shacl-validation` and its id is in the statement set's status).
Kafka is a Strimzi cluster with a plain internal listener; topics are declared as KafkaTopic resources.
XANA runs in its own namespace (`xana-pdt`) and has no ServiceAccount or RBAC yet.

Measured on a platform installation: the bridges and Scorpio commit offsets under consumer groups, the Flink jobs do
not (their Kafka sources keep offsets in checkpoints). Flink reports each source's position as the metric
`<source>.KafkaSourceReader.topic.<topic with . as _>.partition.<n>.currentOffset`.

## Decisions

### 1. One backend module, three readers, one answer per section
`GET /api/streaming/flink` (cluster, jobs, health; statement sets are read only to find the validation job), `GET /api/streaming/flink/jobs/{id}/backpressure`
(vertices of one job) and `GET /api/streaming/kafka/lag` (topics, consumers, lag). Each section loads and fails on
its own, so a down Kafka still shows Flink and the other way round (graceful degradation).
- Alternative: one `/api/streaming` answer. Rejected: one slow source (backpressure of a job with 100+ vertices)
  would hold up everything.
- Alternative: the browser calls Flink directly. Rejected: Flink's REST API is not exposed and has no auth.

### 2. Health rule
`unhealthy` when no job named `FLINK_CORE_JOB_NAME` (default `Core Services`) is RUNNING, or Flink can't be read;
`healthy` when it runs and the job of statement set `FLINK_VALIDATION_STATEMENTSET` (default `shacl-validation`)
is RUNNING; else `degraded`, with the reason (e.g. "SHACL validation is not running"). The validation job is found
by the statement set's `status.job_id`, else by the job name `<namespace>/<statement set>`.
- Alternative: every statement set must run. Rejected for now: the request names exactly these two; other
  statement sets are listed with their state but do not change the health.

### 3. Jobs shown
Jobs that are not finished (RUNNING, CREATED, RESTARTING, FAILING, …) plus, per job name, the latest finished one
when no instance of that name is active, so a stopped Core Services shows as stopped instead of vanishing.
The 30+ cancelled jobs of earlier deploys are only counted.
- Alternative: list every job Flink knows. Rejected: the cancelled jobs of earlier deploys would hide the running ones.

### 4. Backpressure
Per running job, the backend asks Flink for every vertex's backpressure (at most 8 requests at a time) and
returns the vertex level (`ok`, `low`, `high`, or `unknown` while Flink has no sample yet), the backpressured and
busy ratios, and the job's level as the worst vertex. The UI shows the job level in the job list and the vertices
on demand, high first.
- Alternative: Flink's job-level backpressure flag only. Rejected: it doesn't say which vertex is slow.

### 5. Kafka lag
Topics: every KafkaTopic resource in `PLATFORM_NAMESPACE` (`spec.topicName`, else its name). End offsets and
consumer groups come from Kafka's admin API. Consumers per topic:
- each consumer group with committed offsets on the topic: lag = Σ partitions (end − committed);
- each running Flink job whose Kafka sources report `currentOffset` for the topic: lag = Σ (end − (current + 1)),
  because Flink reports the offset of the last record read (measured: 10712434 against an end of 10712435 on an
  idle topic).
  Flink writes the topic with `_` for `.`; a metric is matched to the topic whose name, with `.` as `_`, equals it.
A topic without any consumer is listed as "no consumer". Negative lags (end read before the offset) count as 0.

**Behind, with a grace** (`iff.alerts.bulk` always looked "behind" by a few records). Measured on a platform
installation: the topic's only writer is a heartbeat (`heartbeat-owner`, one record a second), read by Core Services (its
`Kafka Source -> Filter`); no consumer group, no open transaction, no checkpoint. Flink's REST answer for
`currentOffset` changed only every ~12–13 s, and each new value equalled the end offset at that moment: the
JobManager's metric fetcher caches metrics (~10 s) and the backend caches its answer 10 s. So a caught-up reader
shows 10–35 records of lag on a topic written once a second. Not a platform problem. Rule: a consumer is behind when
its lag against the topic's end of `KAFKA_LAG_STALENESS_S` (30 s) ago is at least `KAFKA_LAG_MIN_RECORDS` (100) in
`KAFKA_LAG_SAMPLES` (3) readings in a row. The backend keeps the end offsets it read (only as far back as needed) and
a count per consumer; cached answers are no readings. The lag shown stays the lag against the end now.
- Alternative: a minimum lag alone. Rejected: on a busy topic a stale metric is many records.
- Alternative: Flink's `pendingRecords`. Rejected: not every source reports it, and groups have none.
- Dependency: `aiokafka` (pure Python, asyncio, Apache-2.0) for the admin API. Alternatives: `confluent-kafka`
  (native librdkafka wheel, no asyncio), shelling out to Kafka's CLI (needs Java), Strimzi's Kafka Exporter
  (not deployed on the platform). The design adds `aiokafka` as a runtime dependency.

### 6. Kubernetes API without a client library
The backend reads the API server with `httpx`, the Pod's service-account token and CA
(`/var/run/secrets/kubernetes.io/serviceaccount`), only GET on namespaced lists. Outside a cluster (no token),
the statement sets, topics and pods sections say "not in a cluster". No new dependency.
- Alternative: the official `kubernetes` client. Rejected: large, synchronous, and four GETs need none of it.

### 7. RBAC
Chart values `serviceAccount.create` (default true), `serviceAccount.name`, and
`platformReader.enabled` (default true): a Role in `platformNamespace` with `get`/`list` on `kafkatopics`
(kafka.strimzi.io), `beamsqlstatementsets` (industry-fusion.com), `flinkdeployments` (flink.apache.org) and
`pods`, and a RoleBinding to the backend's ServiceAccount in the release's namespace. Nothing cluster-wide,
no write verb, no Secrets.
- Alternative: a ClusterRole. Rejected: the backend reads only the platform's namespace, so nothing cluster-wide is needed.

### 8. Frontend
A new area `streaming` in the data interface (`getFlinkOverview`, `getJobBackpressure`, `getKafkaLag`) with a
mock (a healthy cluster; DevControls can stop Core Services or the validation, add backpressure and lag) and the
backend source. Page `/flink`, entry "Flink" between Dataspace and System, refreshing every 15 s while open:
Cluster left and Jobs right in one row (stacked below 64rem), then Kafka, then KMS packages. Kafka shows one health
indicator and the consumers behind; the topics and their consumers are in a collapsed "Topics and consumers". Statement sets are not listed.
- Alternative: show it on the System page. Rejected: the System page is the health report. Jobs, backpressure and lag need their own room, and the KMS section goes below them.

### 9. Caching and timeouts
Each answer is cached for `health_cache_s` (default 10 s) and each call to a source uses `health_timeout_s`, the
settings the health report already uses. `?fresh=true` bypasses the cache, as in the health report.
- Alternative: separate cache and timeout settings. Rejected: the health report reads the same sources, so the same bounds apply and no new settings are needed.

## Architecture

No conflict with architecture.md or existing specs:
- the backend stays the browser's only server;
- each source degrades on its own, as in "Key Design Decisions";
- the new RBAC is read-only and limited to the platform's namespace.

## Risks / Trade-offs

- A topic written in transactions (exactly-once sinks) has a commit marker after each transaction, so its end offset
  is ahead of the last record and a caught-up reader shows a small lag (measured: 3 on `iff.alerts.bulk`).

- Backpressure sampling on a job with 100+ vertices costs 100+ requests to the JobManager per refresh: bounded by
  the concurrency limit and the cache; only on demand per job in the UI if it turns out too heavy.
- Flink metric names are not a stable API; if they change, the Flink consumers drop out of the lag table, and the
  page says that no Flink source offsets were found.
- The `.`→`_` matching is ambiguous when two topics differ only in `.` vs `_`; then both are matched and the
  answer marks the consumer as ambiguous.

## Decided

- Other statement sets do not change the health; their jobs are listed with their state.
