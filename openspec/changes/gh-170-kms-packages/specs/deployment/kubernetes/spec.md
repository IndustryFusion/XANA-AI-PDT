## ADDED Requirements

### Requirement: KMS deployment in the chart
The chart SHALL leave KMS deployment off by default; with `kmsDeploy.enabled: true` it SHALL pass the KMS settings,
with the package server's in-cluster address of the backend, and bind the backend's ServiceAccount to a ClusterRole
that only creates TokenReviews.

#### Scenario: Default
- **WHEN** the chart is rendered with default values
- **THEN** there is no ClusterRole, and `KMS_DEPLOY_ENABLED` is not on

#### Scenario: Enabled
- **WHEN** the chart is rendered with `kmsDeploy.enabled: true`
- **THEN** `KMS_DEPLOY_ENABLED` is `true`, `KMS_PACKAGE_BASE_URL` is `http://<release>-backend.<namespace>.svc.cluster.local:8000`, and a ClusterRole with only `create` on `tokenreviews` is bound to the backend's ServiceAccount
