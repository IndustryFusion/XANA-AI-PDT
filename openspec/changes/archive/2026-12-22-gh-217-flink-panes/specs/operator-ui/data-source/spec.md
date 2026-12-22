## MODIFIED Requirements

### Requirement: Stream processing from the backend
The backend data source SHALL serve the `streaming` area (the Flink overview, a job's backpressure, a job's exceptions
and restarts, Kafka lag) from the backend's `/api/streaming` routes, with the shapes the interface documents.

#### Scenario: Shapes checked
- **WHEN** the data-interface tests run the `streaming` area against a recorded backend
- **THEN** every operation returns the documented shape

#### Scenario: Backend refuses
- **WHEN** the backend answers `unavailable` for Kafka lag
- **THEN** the operation rejects with an `unavailable` error of area `streaming` with the backend's message

#### Scenario: A job's exceptions
- **WHEN** the UI asks for a job's exceptions with `fresh` and a `limit` on the backend data source
- **THEN** the source asks `GET /api/streaming/flink/jobs/{id}/exceptions` with both, and answers in the interface's names; a refusal as `not_found` rejects with area `streaming` and kind `not_found`

### Requirement: Stream processing on the mock source
The mock source SHALL serve the `streaming` area with a healthy cluster, the validation job restarted twice with two
exceptions and Core Services with none, and its development controls SHALL stop the Core Services job or the SHACL
validation, add backpressure and add lag.

#### Scenario: Stop the validation
- **WHEN** the SHACL validation is stopped with the development controls
- **THEN** the Flink area shows the health as degraded

#### Scenario: The validation's exceptions
- **WHEN** the validation job's exceptions are asked for on the mock with `limit` 1
- **THEN** it answers 2 restarts, one exception and `truncated`, in the documented shape; a job it doesn't list is `not_found`, and with Flink taken down `unavailable` with the address tried

### Requirement: KMS packages from the backend and the mock
The data interface SHALL have a `kms` area (state, upload, remove a package, start an action, an action's progress,
the history of KMS actions), served by the backend's `/api/kms` routes and by the mock, whose development controls
turn the role on and off and make a target busy or an action fail. The mock SHALL record deploys, undeploys and
imports in its history as the backend does.

#### Scenario: Shapes
- **WHEN** the data-interface tests run the `kms` area on the mock and on a recorded backend
- **THEN** every operation returns the documented shape

#### Scenario: Mock without the role
- **WHEN** the role is turned off in the development controls
- **THEN** the mock refuses upload and actions as `unauthorized`

#### Scenario: The mock's history
- **WHEN** a deploy is started on the mock and read until it ends, then an undeploy made to fail
- **THEN** the history lists the deploy as `running`, then `ok`, and the undeploy as `failed` with its reason; a `limit` of 0 is `invalid`
