## MODIFIED Requirements

### Requirement: Main navigation
The header SHALL show the product name and a navigation entry for each area: Dashboard, Active incidents, Data explorer, Alerts, Incident history, Dataspace, Flink and System, with the current area marked.

#### Scenario: Navigate between areas
- **WHEN** the operator selects a navigation entry
- **THEN** that area is shown and its entry is marked as current, both visually and for assistive technology

#### Scenario: Flink entry
- **WHEN** the operator selects Flink
- **THEN** the Flink area is shown at `/flink`
