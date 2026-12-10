## ADDED Requirements

### Requirement: Stream processing from the backend
The backend data source SHALL serve the `streaming` area (the Flink overview, a job's backpressure, Kafka lag) from
the backend's `/api/streaming` routes, with the shapes the interface documents.

#### Scenario: Shapes checked
- **WHEN** the data-interface tests run the `streaming` area against a recorded backend
- **THEN** every operation returns the documented shape

#### Scenario: Backend refuses
- **WHEN** the backend answers `unavailable` for Kafka lag
- **THEN** the operation rejects with an `unavailable` error of area `streaming` with the backend's message

### Requirement: Stream processing on the mock source
The mock source SHALL serve the `streaming` area with a healthy cluster, and its development controls SHALL stop
the Core Services job or the SHACL validation, add backpressure and add lag.

#### Scenario: Stop the validation
- **WHEN** the SHACL validation is stopped with the development controls
- **THEN** the Flink area shows the health as degraded
