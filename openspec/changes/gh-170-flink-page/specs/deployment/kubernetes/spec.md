## ADDED Requirements

### Requirement: Read access to stream processing
The chart SHALL give the backend its own ServiceAccount and, unless turned off, a Role in the platform's namespace
that only gets and lists KafkaTopic, BeamSqlStatementSet and FlinkDeployment resources and Pods, bound to that
ServiceAccount, and SHALL pass the Flink and Kafka addresses and the platform namespace as configuration.

#### Scenario: Rendered
- **WHEN** the chart is rendered with default values
- **THEN** it has a ServiceAccount used by the backend, a Role in namespace `iff` with only `get` and `list` on those resources, a RoleBinding to the ServiceAccount, and `FLINK_REST_URL`, `KAFKA_BOOTSTRAP_SERVERS` and `PLATFORM_NAMESPACE` in the configuration

#### Scenario: Turned off
- **WHEN** the chart is rendered with `platformReader.enabled: false`
- **THEN** it has no Role and no RoleBinding, and the backend still starts

#### Scenario: An existing ServiceAccount
- **WHEN** the chart is rendered with `serviceAccount.create: false` and a name
- **THEN** it creates no ServiceAccount, and the backend and the RoleBinding use that name
