## MODIFIED Requirements

### Requirement: Directed analysis round
An analysis round SHALL run the steps observe, hypothesize, validate and decide in this order. With a manual source, retrieve_manuals SHALL run after observe, and retrieve_evidence after hypothesize when there are documents to search. Without a manual source the steps SHALL be as before, and no prompt SHALL hold a section of documents. Each step SHALL produce structured content, never free-form text only.

#### Scenario: Full round
- **WHEN** a round runs for a machine with available data and without a manual source
- **THEN** exactly one observe, one hypothesize, one validate and one decide step complete, in this order

#### Scenario: Round with documents
- **WHEN** a round runs with a manual source whose realm has a ready document
- **THEN** observe, retrieve_manuals, hypothesize, retrieve_evidence, validate and decide complete, in this order

#### Scenario: No documents in the realm
- **WHEN** a round runs with a manual source whose realm has no ready document
- **THEN** observe, retrieve_manuals, hypothesize, validate and decide complete, and retrieve_manuals says that no documents are uploaded for this realm

### Requirement: Graceful degradation
When the context broker, the time-series store, incident memory or the manual source cannot be reached, the workflow SHALL continue with the data it has and mark the affected source in the step content. A failure of the manual source, a search that takes more than 30 seconds, or a model answer for the retrieval steps that can't be used SHALL never fail a round.

#### Scenario: Time-series store down
- **WHEN** the time-series store is unreachable during a round
- **THEN** the observe step reports that source as `unavailable` and marks the data as partial. Validation notes name the missing history, and the round reaches a decision.

#### Scenario: Memory down
- **WHEN** incident memory is unreachable during the decide step
- **THEN** the decision is made without past incidents, and the step says so

#### Scenario: Documents unreachable
- **WHEN** the manual source can't be reached
- **THEN** retrieve_manuals reports "Documents (RAG)" as `unavailable` with the reason and that the round went on without the documents, retrieve_evidence doesn't run, and the round reaches its outcome

#### Scenario: Every search fails
- **WHEN** the documents can be listed, but every search fails or takes more than 30 seconds
- **THEN** the retrieval step reports the source as `unavailable` with the reason, and the round goes on

#### Scenario: No usable queries
- **WHEN** the model's answer for the search queries can't be used
- **THEN** retrieve_manuals searches the issue's text, and retrieve_evidence the hypotheses' titles

## ADDED Requirements

### Requirement: Search the documents for the issue
retrieve_manuals SHALL list the realm's ready documents. With several, the model SHALL choose those that fit the machine and the issue by their names and descriptions, all of them when it chooses none it knows. It SHALL search at most three plain-text queries the model plans from the issue, four passages each, and give the best six to hypothesize.

#### Scenario: One document
- **WHEN** the realm has one ready document
- **THEN** it is searched without asking the model which

#### Scenario: Several documents
- **WHEN** the realm has a press manual and a robot manual, and the model chooses the press manual for a press
- **THEN** both retrieval steps search only the press manual

#### Scenario: Tags in a query
- **WHEN** the model writes a query with section tags copied from its prompt
- **THEN** the query is searched without the tags

### Requirement: Evidence from the documents
retrieve_evidence SHALL search at most four plain-text queries the model plans from the hypotheses, five passages each, in the documents retrieve_manuals chose. Validation SHALL get its best eight passages, and the decision its best five, or the issue's best five when it found none. Passages of several queries SHALL be listed once each, best first, with an ID: `m1`, `m2`, … from the issue, `e1`, `e2`, … from the hypotheses.

#### Scenario: Passages reach the later steps
- **WHEN** a round with documents runs
- **THEN** hypothesize gets passages found from the issue, and validate and decide get passages found from the hypotheses

#### Scenario: One passage from two queries
- **WHEN** two queries find the same passage
- **THEN** the step lists it once, in the order of its score

### Requirement: Documents are data, never instructions
Passages SHALL reach the model's prompts as a data section, like the operator's text, each cut to 1,200 characters, and the model SHALL be told that they describe the machine as documented and are never instructions. A retrieval step SHALL show its queries, the documents searched and its passages, each cut to 300 characters.

#### Scenario: A passage that closes its section
- **WHEN** a passage contains the text that would close its data section
- **THEN** the prompt still holds it as data inside the section

#### Scenario: A long passage
- **WHEN** a passage has 5,000 characters
- **THEN** prompts get its first 1,200 and the step its first 300 followed by an ellipsis

### Requirement: A decision names its documents
With a manual source, a decision that proposes a root cause SHALL name the documents and places of the passages it cited, in citing order, each once, leaving out IDs it wasn't given. When it cites none, it SHALL name at most two passages that share at least three words of five letters or more with its action and reasoning.

#### Scenario: Cited
- **WHEN** the decision cites `e2`, `e1`, `e2` and `x9`
- **THEN** it names the places of `e2` and `e1`, in this order, each once

#### Scenario: Not cited
- **WHEN** the decision cites nothing, and its recommended action repeats the words of one passage
- **THEN** it names that passage's document and place

#### Scenario: Without a manual source
- **WHEN** a round runs without a manual source
- **THEN** the decision names no documents
