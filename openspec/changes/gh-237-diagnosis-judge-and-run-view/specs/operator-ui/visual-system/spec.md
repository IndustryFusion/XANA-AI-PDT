## MODIFIED Requirements

### Requirement: Dark and light themes
The UI SHALL offer a dark and a light theme and the system preference, SHALL be dark until the operator chooses, and SHALL keep the operator's choice, "system" included.

#### Scenario: System preference
- **WHEN** the operator has chosen "system"
- **THEN** the UI uses the theme matching the system colour-scheme preference, also after a reload

#### Scenario: Operator choice persists
- **WHEN** the operator chooses a theme
- **THEN** the UI switches immediately and keeps the choice after a reload

#### Scenario: No choice yet
- **WHEN** the operator has not chosen a theme
- **THEN** the UI is dark, whatever the system preference
