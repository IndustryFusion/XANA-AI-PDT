# operator-ui/stream-processing Specification

## Purpose

The Flink area of the operator UI: a read-only page that shows whether the platform's stream processing runs and keeps up, so that operators can see why alerts stop arriving.

## Requirements

### Requirement: Flink area
The UI SHALL have a Flink area that shows, read-only, the Flink cluster, the stream-processing jobs with an
overall health, backpressure, and Kafka's health with its consumers' lag, each section loading and failing on its
own, and refreshing while the area is open. The Cluster section SHALL be left of the Jobs section, side by side on
a wide screen, with Kafka below.

#### Scenario: Open
- **WHEN** the operator opens the Flink area and every source answers
- **THEN** the sections Cluster and Jobs (side by side) and Kafka are shown, with the time of the reading

#### Scenario: One source down
- **WHEN** Kafka can't be read but Flink can
- **THEN** the Kafka section shows Kafka as unhealthy, the error and what was tried, and Cluster and Jobs are still shown

#### Scenario: Refresh
- **WHEN** the area stays open
- **THEN** it reads again every 15 seconds without losing what it shows meanwhile, and the operator can read again at once

#### Scenario: Read-only
- **WHEN** the operator looks at the Flink area
- **THEN** it offers no action that changes a job, a topic, an offset or a resource, except the KMS deployer's actions for an operator allowed to (change kms-packages)

### Requirement: Flink cluster
The Cluster section SHALL show the Flink version, the number of TaskManagers, the slots in total and free, per
TaskManager its slots and memory, and, when they can be read, the FlinkDeployment's state and Flink's Pods with
their readiness and restarts.

#### Scenario: One TaskManager
- **WHEN** Flink 1.20.4 runs one TaskManager with 3 slots, 1 of them free, and 2.5 GB of process memory
- **THEN** the section shows version 1.20.4, 1 TaskManager, 3 slots with 1 free, and that TaskManager with 3 slots, 1 free and its memory

#### Scenario: A restarted TaskManager
- **WHEN** a TaskManager Pod has restarted twice
- **THEN** that Pod is listed as ready with 2 restarts

#### Scenario: No TaskManager
- **WHEN** Flink runs without a TaskManager
- **THEN** the section shows 0 TaskManagers and 0 slots, marked as a problem

### Requirement: Stream-processing health
The Jobs section SHALL show an overall health: unhealthy while the Core Services job is not running, healthy when the
Core Services job and the SHACL validation job both run, and degraded otherwise, with the reason.

#### Scenario: Both run
- **WHEN** the Core Services job and the SHACL validation job are running
- **THEN** the health is healthy

#### Scenario: Only Core Services
- **WHEN** the Core Services job runs and the SHACL validation job does not
- **THEN** the health is degraded, with the reason that the SHACL validation is not running

#### Scenario: Core Services stopped
- **WHEN** the Core Services job is not running, whatever else runs
- **THEN** the health is unhealthy, with the reason that Core Services is not running

#### Scenario: Running again
- **WHEN** the Core Services job and the SHACL validation job run again after one of them had stopped
- **THEN** after the next refresh the health is healthy, and the reason is gone

#### Scenario: Flink not reachable
- **WHEN** Flink can't be read
- **THEN** the health is unhealthy, with the reason that Flink can't be reached

### Requirement: Jobs
The Jobs section SHALL list the jobs that are not finished, and the last instance of a job name that has none
active, each with name, state, start time and running time, and the number of earlier finished jobs. Statement sets
SHALL NOT be listed: the jobs' states are enough. Jobs other than Core Services and the SHACL validation are shown
with their state and do not change the health.

#### Scenario: Earlier deploys
- **WHEN** Flink holds 30 cancelled jobs of earlier deploys and 2 running ones
- **THEN** the 2 running jobs are listed and the cancelled ones are only counted

#### Scenario: A stopped job stays visible
- **WHEN** the only instance of the Core Services job was cancelled
- **THEN** it is listed as cancelled

#### Scenario: No statement sets
- **WHEN** the statement set `shacl-validation` runs the validation job
- **THEN** the job is listed, and no statement set

### Requirement: Backpressure
The Jobs section SHALL show each running job's backpressure as the worst level of its vertices, and on request the
vertices with their level and their backpressured and busy shares, the most backpressured first.

#### Scenario: High backpressure
- **WHEN** one vertex of a running job is highly backpressured
- **THEN** the job shows high backpressure, and its vertices list that vertex first

#### Scenario: No sample yet
- **WHEN** Flink has not sampled a vertex yet
- **THEN** that vertex shows unknown, and the job's level is taken from the others

### Requirement: Kafka health
The Kafka section SHALL show one health indicator: healthy while no consumer is behind, degraded while one is (each
named with its topic and lag), unhealthy when Kafka can't be read. On request it SHALL list every topic declared as
a KafkaTopic resource in the platform's namespace, with its partitions and end offsets, and per consumer (a consumer
group, or a Flink job reading it) the lag and whether it is behind, consumers with lag first, and the rule for
behind.

#### Scenario: Kafka back
- **WHEN** Kafka can be read again after it could not
- **THEN** after the next refresh the indicator shows healthy or degraded from the new reading

#### Scenario: Details on request
- **WHEN** the operator opens the Flink area and every consumer keeps up
- **THEN** Kafka shows healthy, and the topics and consumers only once the operator expands them

#### Scenario: A consumer group behind
- **WHEN** consumer group `alertakafkabridge` stays 1,250 records behind the end of `iff.alerts` in 3 readings in a row
- **THEN** Kafka is degraded, naming `alertakafkabridge` on `iff.alerts` with 1,250 records, marked as behind in the details

#### Scenario: A small lag that keeps up
- **WHEN** Core Services reads the heartbeat on `iff.alerts.bulk` (one record a second) and its offset metric is ~13 s old
- **THEN** it shows a lag of about 13, up to date, and Kafka stays healthy

#### Scenario: A Flink job reading
- **WHEN** a running Flink job's Kafka source has read `iff.ngsild.attributes` up to its end
- **THEN** that topic lists the job as a Flink consumer with a lag of 0

#### Scenario: Nobody reads
- **WHEN** no group and no Flink job reads a topic
- **THEN** the topic is listed with no consumer
