## MODIFIED Requirements

### Requirement: Document retrieval in simulated runs
Every analysis round of a simulated run SHALL have a retrieve_manuals step after observe, or first in a later round, with the documents chosen, each with its criterion and reason, and a retrieve_evidence step after hypothesize, each with its queries and passages. Its decision SHALL name the document and page of its first evidence passage. A round SHALL have only the agent's steps: observe, retrieve_manuals, hypothesize, retrieve_evidence, validate and decide.

#### Scenario: Round with documents
- **WHEN** a simulated run reaches its proposed resolution
- **THEN** its steps include both retrieval steps in that order, and the resolution names a document with its page

#### Scenario: Memory lookup stays
- **WHEN** a simulated run's first round runs
- **THEN** its steps are observe, retrieve_manuals, hypothesize, retrieve_evidence, validate and decide, in this order, with no step looking up similar incidents; past incidents belong to the decision

## ADDED Requirements

### Requirement: Low confidence as the agent answers it
In a simulated round below the threshold, the decide step SHALL hold a tentative root cause and action and the agent's fixed request for more information with the confidence, and the run SHALL wait for input with that request. The simulated observe step SHALL list the entities it read and report 2 hours of history.

#### Scenario: Low-confidence scenario
- **WHEN** the low-confidence scenario reaches `awaiting_input`
- **THEN** the panel shows "I cannot reach a confident conclusion (confidence: …%)" and no decision card
