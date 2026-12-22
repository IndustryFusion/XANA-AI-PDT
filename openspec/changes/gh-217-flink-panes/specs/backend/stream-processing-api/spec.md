## ADDED Requirements

### Requirement: A job's exceptions and restarts
`GET /api/streaming/flink/jobs/{id}/exceptions` SHALL answer with the job's name and state, its restarts (Flink's
restart count, or null with a problem naming why), up to `limit` (1 to 50, default 10) exceptions newest first, each
with time, class, message, stack trace (cut to 8,000 characters), task, location, TaskManager and the number of
concurrent exceptions, and whether Flink holds more. A Flink without an exception history SHALL give its root exception.

#### Scenario: Two failures
- **WHEN** the exceptions of a job that Flink restarted twice after two failures are asked for
- **THEN** it answers `restarts` 2 and both exceptions, the newest first, each with its class, the message from the first line of its stack trace, task, location, TaskManager and concurrent count, `truncated` false and no problem; Flink is asked for at most 10

#### Scenario: Bounded
- **WHEN** `limit=1` is given for a job with two exceptions
- **THEN** one exception is answered with `truncated` true; a `limit` of 0, 51 or not a number answers `invalid`

#### Scenario: No exception
- **WHEN** a running job without exceptions is asked for
- **THEN** it answers no exceptions, `restarts` 0 and `truncated` false

#### Scenario: No restart count
- **WHEN** Flink gives no restart count for the job, or the count can't be read
- **THEN** it answers 200 with the exceptions, `restarts` null and a problem saying so

#### Scenario: Older Flink
- **WHEN** Flink answers with a root exception and no exception history
- **THEN** the root exception is answered, with the class and message of its first line

#### Scenario: Not a job id
- **WHEN** the job id is not 32 lowercase hexadecimal digits
- **THEN** it answers `not_found` (or the route is not matched), and Flink is not asked

#### Scenario: Unknown job
- **WHEN** the exceptions of a job id Flink doesn't know are asked for
- **THEN** it answers `not_found`

#### Scenario: Flink down
- **WHEN** Flink does not answer
- **THEN** it answers `unavailable` with the address it tried

#### Scenario: Cached
- **WHEN** the same job's exceptions are asked for twice within the health cache time, then with `fresh=true`
- **THEN** Flink is read for the first and the third request only

## MODIFIED Requirements

### Requirement: Stream-processing routes
The backend SHALL offer, read-only under `/api/streaming`, the Flink overview, one running job's backpressure, one
job's exceptions and restarts, and Kafka consumer lag, from the configured Flink, Kafka and platform namespace.
Callers SHALL NOT be able to name a server or a namespace.

#### Scenario: Overview
- **WHEN** `GET /api/streaming/flink` is called
- **THEN** it answers with the version, TaskManagers with slots and memory, the jobs, the number of earlier finished jobs, and the health with its reason; the statement sets only find the validation job and are not listed

#### Scenario: Backpressure
- **WHEN** `GET /api/streaming/flink/jobs/{id}/backpressure` is called for a running job
- **THEN** it answers with every vertex's level, backpressured and busy shares, and the job's level as the worst one

#### Scenario: Unknown job
- **WHEN** the backpressure of a job id Flink doesn't know is asked for
- **THEN** it answers `not_found`

#### Scenario: Lag
- **WHEN** `GET /api/streaming/kafka/lag` is called
- **THEN** it answers per KafkaTopic resource with partitions, end offsets and per consumer group and Flink job the lag and whether it is behind; Kafka's health (`healthy`, or `degraded` with the consumers behind); and the grace rule's settings

#### Scenario: Only GET
- **WHEN** any other method is used on these routes, the exceptions route included
- **THEN** it is refused, and nothing is changed anywhere
