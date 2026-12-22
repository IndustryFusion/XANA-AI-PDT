## MODIFIED Requirements

### Requirement: Conversation view after escalation
Once a run is escalated, the run view SHALL offer two views as tabs, "AI Diagnostics" and "Incident Agent", the latter holding the conversation with the machine builder, and SHALL switch to the conversation when escalation starts.

#### Scenario: Escalation opens the conversation
- **WHEN** a run is escalated
- **THEN** the "Incident Agent" tab with the conversation is shown, and the "AI Diagnostics" tab remains available

#### Scenario: Unread messages
- **WHEN** the machine builder sends a message while the "AI Diagnostics" tab is shown
- **THEN** the "Incident Agent" tab shows the number of unread messages
