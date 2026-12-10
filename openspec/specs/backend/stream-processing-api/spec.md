# backend/stream-processing-api Specification

## Purpose

Read-only backend routes that report the platform's stream processing for the operator UI: the Flink cluster, its jobs and their backpressure, and how far Kafka consumers lag behind their topics.

## Requirements

### Requirement: Stream-processing routes
The backend SHALL offer, read-only under `/api/streaming`, the Flink overview, one running job's backpressure, and
Kafka consumer lag, from the configured Flink, Kafka and platform namespace. Callers SHALL NOT be able to name a
server or a namespace.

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
- **WHEN** any other method is used on these routes
- **THEN** it is refused, and nothing is changed anywhere

### Requirement: Sources fail on their own
Each route SHALL answer with what it could read, and name what it could not read, where it looked and what to check.

#### Scenario: Flink down
- **WHEN** Flink does not answer
- **THEN** the overview answers `unavailable` with the address it tried, and the lag route still answers from Kafka

#### Scenario: Flink back
- **WHEN** Flink answers again after it did not
- **THEN** the overview answers from Flink again, at the latest once the cached answer has expired

#### Scenario: Not in a cluster
- **WHEN** the backend runs without a service-account token
- **THEN** the overview still answers from Flink (the validation job then found by its name), and says that statement sets can't be read outside a cluster

#### Scenario: Not allowed
- **WHEN** the Kubernetes API refuses to list KafkaTopic resources
- **THEN** the lag route answers `unavailable`, naming the missing permission

#### Scenario: Not configured
- **WHEN** no Flink address is configured
- **THEN** the overview answers `unavailable`, saying that Flink is not configured

### Requirement: Behind only after a grace
A consumer SHALL count as behind only when its lag against the topic's end of `KAFKA_LAG_STALENESS_S` (default 30)
seconds ago is at least `KAFKA_LAG_MIN_RECORDS` (default 100) in `KAFKA_LAG_SAMPLES` (default 3) readings in a row;
a reading with no end that old neither counts nor resets, a cached answer is no reading, and a reading under the
minimum starts the count again.

#### Scenario: Keeps up with a stale offset
- **WHEN** a Flink job reads a topic written at one record a second and its offset metric is always 13 s old
- **THEN** its lag is 13 and it is never behind

#### Scenario: Stuck
- **WHEN** a group's committed offset stays while the topic grows by 500 records every 15 s
- **THEN** it is behind from the fifth reading on (two without an end 30 s old, then three over the minimum)

#### Scenario: Catches up
- **WHEN** a consumer behind reads up to the end
- **THEN** it is no longer behind, and counts from zero again

### Requirement: Readings are cached briefly
The backend SHALL answer repeated requests within the health cache time from its last reading, unless asked for a
fresh one.

#### Scenario: Two readers
- **WHEN** two operators open the Flink area within 10 seconds
- **THEN** Flink, Kafka and Kubernetes are read once

#### Scenario: Fresh
- **WHEN** a route is called with `fresh=true`
- **THEN** the sources are read again
