# Flink tab: stream processing and Kafka at a glance

Issue: #170

## Why

Validation and the platform's state run in Flink jobs that read Kafka topics. Nobody watches them today: when
the Core Services job or the SHACL validation job stops, falls behind or is backpressured, alerts stop arriving
and nothing in XANA says why. Operators need one read-only page that shows whether stream processing runs and
keeps up.

## What Changes

- A new **Flink** area in the operator UI (`/flink`, between Dataspace and System) with:
  - the Flink cluster: version, TaskManagers with slots (total/free) and memory;
  - the jobs (statement sets are not listed), with an overall stream-processing health:
    **unhealthy** while the Core Services job does not run, **healthy** when Core Services and the SHACL
    validation job both run, otherwise **degraded**;
  - backpressure per running job and per vertex;
  - Kafka's health as one indicator (degraded while a consumer is behind beyond a configurable grace), and on
    request the lag for every topic declared as a KafkaTopic resource in the platform's namespace: per consumer
    group (committed offsets) and per Flink job (the offsets its Kafka sources have read), against the topics'
    end offsets;
  - the cluster left of the jobs.
- New backend routes under `/api/streaming` that read Flink's REST API, the Kubernetes API (KafkaTopic,
  BeamSqlStatementSet, FlinkDeployment, Pods) with the backend's own service account, and Kafka's admin API.
- A new data-interface area `streaming`, with mock data and the backend source.
- The chart gets a ServiceAccount for the backend and, configurable, a read-only Role and RoleBinding in the
  platform's namespace; new settings for Flink's and Kafka's addresses.
- Room in the page's layout below Kafka for the KMS packages section, which the sibling change
  `gh-170-kms-packages` of the same issue adds.

## Capabilities

### New Capabilities
- `operator-ui/stream-processing`: the Flink area: cluster, jobs and health, backpressure, Kafka lag.
- `backend/stream-processing-api`: the backend routes that read Flink, Kubernetes and Kafka.

### Modified Capabilities
- `operator-ui/app-shell`: the main navigation gets the Flink entry.
- `operator-ui/data-source`: the backend source serves the `streaming` area; the mock has it too.
- `deployment/kubernetes`: ServiceAccount, read-only Role in the platform's namespace, the new settings.

## Out of Scope

- Any action on Flink, Kafka or Kubernetes: no cancel, restart, savepoint, rescale, offset reset or deploy.
  Deploying knowledge (KMS) packages is the sibling change `gh-170-kms-packages`; this one only keeps room for
  it in the layout.
- History or charts of lag and backpressure over time; alerting on them.
- Kafka over TLS or with authentication (the platform's internal listener is plain); a later change if needed.
- Flink clusters other than the one configured; more than one platform namespace.

## Impact

- Backend: new module and routes, new settings (`FLINK_REST_URL`, `KAFKA_BOOTSTRAP_SERVERS`,
  `PLATFORM_NAMESPACE`, `FLINK_CORE_JOB_NAME`, `FLINK_VALIDATION_STATEMENTSET`), a new runtime dependency for
  Kafka's admin API (see design).
- Frontend: new area, route, navigation entry, mock and backend source.
- Chart: ServiceAccount, Role, RoleBinding, values; the backend Pod mounts its service-account token.
- architecture.md: "Key Design Decisions" (graceful degradation) applies: each source fails on its own and the
  page shows what it could read. The Frontend areas, the API table and the data layer list the new area and routes.
  No conflict with architecture.md.
