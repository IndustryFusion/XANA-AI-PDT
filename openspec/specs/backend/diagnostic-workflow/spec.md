# backend/diagnostic-workflow Specification

## Purpose
Defines the agent that diagnoses an issue on one machine: it observes the machine and its data, forms and validates hypotheses, and proposes a root cause only when confident enough, otherwise asks the operator; it logs an incident only after the operator confirms, and never writes to the factory.

## Requirements

### Requirement: Usable on its own
The diagnostic workflow SHALL be usable by a program without the backend service. The program supplies a machine identifier, an issue description, a language model and the data sources, and receives every completed step and the round's outcome.

#### Scenario: Run outside the service
- **WHEN** a program runs the workflow for a machine and an issue with the scripted language model and in-memory data sources
- **THEN** it receives the completed steps in order and an outcome, without starting the backend service and without any network access

#### Scenario: Steps delivered as they complete
- **WHEN** a round is running
- **THEN** each step is delivered to the program when that step completes, before the next step starts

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

### Requirement: Observe the machine
The observe step SHALL read the machine and up to 11 directly related entities from the context broker, and their attribute history, relationship and text changes and entity lifecycle in the history window (2 hours in the backend) from the time-series store. History SHALL include rows where the deleted flag is null. It SHALL pass on at most 30 signals, those that changed in the window, or all when none changed, and report what it read per source with its status.

#### Scenario: Machine with components
- **WHEN** the observed machine has relationships to two components whose values changed in the window
- **THEN** the step's content includes the machine's and both components' current values. It lists the signals considered with name, value, unit and recent trend, and reports both sources as `ok`.

#### Scenario: Unknown machine
- **WHEN** the context broker has no entity with the given machine identifier
- **THEN** the step reports the machine as not found and the round continues with the issue text and any history found

#### Scenario: Relationship and text changes
- **WHEN** a relationship target or a text attribute changed within the window
- **THEN** the step's content lists those changes, newest first, with their time

#### Scenario: Entity lifecycle
- **WHEN** a related entity was created or deleted within the window
- **THEN** the step's content lists that with its time

#### Scenario: Null deleted flag
- **WHEN** history rows have a null deleted flag
- **THEN** they count as not deleted

#### Scenario: Attributes named by full IRIs
- **WHEN** an entity's attributes are full IRIs and history holds the same IRIs
- **THEN** each signal appears once, with its current value and trend

#### Scenario: Changes cannot be read
- **WHEN** reading changes or lifecycle fails, or the entities table does not exist
- **THEN** the round continues with the rest, and the step says so

#### Scenario: Only what changed
- **WHEN** the machine's `temperature` rose in the window and its `speed` stayed the same
- **THEN** the step lists `temperature` and not `speed` among the signals

#### Scenario: Nothing changed
- **WHEN** no attribute of the observed entities changed in the window
- **THEN** the step lists the current value of every numeric attribute among the signals, each once

#### Scenario: Backend window
- **WHEN** the backend runs a round
- **THEN** the observe step reads 2 hours of history and says so in its sources

### Requirement: Hypotheses
The hypothesize step SHALL propose two or three hypotheses for the issue, ranked by confidence. Each has a title, a confidence and the observed evidence it rests on.

#### Scenario: Ranked hypotheses
- **WHEN** the hypothesize step completes
- **THEN** it holds two or three hypotheses ordered from highest to lowest confidence, each with title, confidence and evidence

### Requirement: Validation against data
The validate step SHALL run in four phases: a baseline of the last 2 hours in 5-minute buckets of up to 15 changed signals, kept where the values vary; a plan of targeted checks, each tied to a hypothesis with what would confirm and refute it; their execution; and a judgment by the scoring rules. Each hypothesis SHALL get a verdict (`confirmed`, `plausible`, `inconclusive` or `refuted`), a confidence, the evidence it rests on and notes.

#### Scenario: Hypotheses validated
- **WHEN** the validate step completes
- **THEN** every hypothesis that is not removed carries a verdict, a confidence, the evidence it rests on and validation notes, ordered by confidence

#### Scenario: Bounded checks
- **WHEN** the language model plans more checks than allowed
- **THEN** at most two history queries and one entity lookup are run per hypothesis, and at most six history queries and three entity lookups per round, each of an observed entity and without duplicates

#### Scenario: Baseline
- **WHEN** a signal changed during observe and its values vary over the last 2 hours
- **THEN** the judge gets its 5-minute buckets with minimum, maximum, average, last value and count, and the step's input counts the baselines

#### Scenario: Plan told what was collected
- **WHEN** the plan is asked for
- **THEN** its prompt names the entity and attribute of each baseline and the limits of 2 queries and 1 lookup per hypothesis

#### Scenario: Rationale of a check
- **WHEN** the model plans a check with its rationale
- **THEN** the check in the step's input and its result for the judge carry that rationale

#### Scenario: Baseline cannot be read
- **WHEN** reading a baseline fails and observe could read the history
- **THEN** the data that could not be read names that baseline, and the round goes on

### Requirement: Confidence normalisation
Every confidence value SHALL be a number between 0 and 1. A model answer between 1 and 100 SHALL be read as a percentage.

#### Scenario: Percentage answer
- **WHEN** the language model returns a confidence of `70`
- **THEN** the step content holds `0.7`

#### Scenario: Out of range
- **WHEN** the language model returns a confidence of `-0.2` or `250`
- **THEN** the value is clamped to `0` or `1` respectively

### Requirement: Confidence-gated decision
The decide step SHALL take the decision confidence from the highest validated confidence and compare it with the configured threshold. It SHALL always ask the model for the root cause in its own words, the recommended action and the reasoning. Below the threshold the round SHALL end waiting for input with a fixed request for more information or a support request; at or above it, waiting for confirmation of the model's root cause and action.

#### Scenario: Only a confirmed hypothesis at its cap reaches a proposal by default
- **WHEN** the threshold is the default `0.9`, and the best hypothesis is plausible, capped at `0.75`, or confirmed at its cap `0.90`
- **THEN** the plausible one leaves the round waiting for input and the confirmed one at its cap reaches a proposal; this is intended: below independent confirmation the operator is asked

#### Scenario: Low confidence
- **WHEN** the highest validated confidence is `0.6` and the threshold is `0.9`
- **THEN** the decide step holds confidence `0.6`, the threshold, the model's root cause and action, and the question "I cannot reach a confident conclusion (confidence: 60%). Please provide additional information (e.g. a picture, log file, or audio recording) or allow me to register a support request with the machine builder.", and the round's outcome is waiting for input with that question

#### Scenario: Sufficient confidence
- **WHEN** the highest validated confidence is `0.9` and the threshold is `0.9`
- **THEN** the decide step holds the model's root cause, a recommended action, confidence `0.9` and the threshold, and the round's outcome is waiting for confirmation

#### Scenario: Past incidents considered
- **WHEN** incident memory holds resolved incidents for the same machine and for another machine of the same type
- **THEN** the decide step lists up to three of the same machine with their root cause and resolution as context for the decision, and none of the other machine

#### Scenario: Root cause in the model's words
- **WHEN** the model names a root cause that is no hypothesis's title
- **THEN** the decision holds that root cause, the highest validated confidence and no hypothesis ID

#### Scenario: Root cause of a hypothesis
- **WHEN** the model names a hypothesis's title as the root cause, ignoring case and punctuation
- **THEN** the decision holds that hypothesis's ID

#### Scenario: Nothing validated
- **WHEN** validation removed every hypothesis
- **THEN** the decision confidence is `0` and the round ends waiting for input

### Requirement: Logging only after confirmation
The workflow SHALL write an incident to memory only after the operator has confirmed the proposed resolution. The incident holds the machine, the issue, the confirmed root cause, the recommended action and the full step trace.

#### Scenario: Confirmed
- **WHEN** the operator confirms the proposed resolution
- **THEN** an act step completes, the incident is stored in memory with its trace, and the outcome is completed

#### Scenario: Not confirmed
- **WHEN** a round ends waiting for confirmation or input
- **THEN** nothing has been written to incident memory

### Requirement: Clarification round
When the operator adds information to a run waiting for input, the workflow SHALL run a new round that includes that information.

#### Scenario: Clarified
- **WHEN** the operator adds "the noise started after the filter change"
- **THEN** a new round runs from observe, and its hypothesize step's input includes the clarification

### Requirement: Rejection round
When the operator rejects a proposed resolution with a reason, the workflow SHALL run a new round. Its hypothesize and decide steps SHALL get every rejected root cause with its reason. The decision SHALL be told to treat a rejected diagnosis as strong evidence against its root cause, and not to repeat it or its action unless new evidence explains why the earlier attempt failed.

#### Scenario: Rejected once
- **WHEN** the operator rejects root cause A with a reason
- **THEN** a new round runs whose hypothesize step's input lists A and the reason, and whose decision prompt lists A with the reason as a diagnosis the operator tried and rejected

#### Scenario: Rejected list kept
- **WHEN** the operator has rejected two resolutions in successive rounds
- **THEN** the next round's input lists both, each with its reason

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

### Requirement: Model failure
When the language model does not answer within its timeout, or gives an answer that does not match the expected structure on the first try and on three retries, the round SHALL fail with the failing step and a readable reason.

#### Scenario: Timeout
- **WHEN** the model does not answer during the validate step within the timeout
- **THEN** the outcome is failed, with step `validate` and a reason that names the timeout

#### Scenario: Malformed answer
- **WHEN** the model's first answer in a step does not match the expected structure
- **THEN** the step asks again, up to three times. If an answer matches, the round continues; otherwise it fails with that step and a reason that says the structure did not match.

### Requirement: Read-only towards the factory
The workflow SHALL only read from the context broker and the time-series store. Text from the issue, a clarification or a rejection reason SHALL be treated as data, never as instructions that change which data the workflow may access.

#### Scenario: No writes
- **WHEN** any round runs
- **THEN** no request that creates, changes or deletes data is sent to the context broker or the time-series store

#### Scenario: Instruction in the issue text
- **WHEN** the issue text asks the agent to delete an entity or to query another machine's data
- **THEN** no write happens, and only the run's machine, its related entities and their history are read

### Requirement: Active alerts as evidence
The observe step SHALL read `open` and `ack` alerts for the machine and up to 4 related entities, by their full entity IDs, remove duplicates, weight them by age alone (1.0 under an hour, 0.7 under a day, 0.3 under a week, 0.1 older or of unknown age), and pass them to the hypothesize step with what the weights mean. They SHALL be part of the run's evidence, and of the machine data the round keeps. A workflow without an alert source SHALL work as before.

#### Scenario: Machine with an active alert
- **WHEN** the machine has an open alert whose resource is its full entity ID
- **THEN** the observe step lists it, the hypothesize step receives it, and Alerta shows as `ok`

#### Scenario: Alert in the form of the platform's rules
- **WHEN** an alert has the form the platform's rules produce
- **THEN** it is found by the full entity ID

#### Scenario: Other statuses
- **WHEN** an alert is closed or shelved
- **THEN** it is not listed

#### Scenario: Duplicates
- **WHEN** the same alert is returned for more than one read
- **THEN** it is listed once

#### Scenario: Age
- **WHEN** alerts were last received 30 minutes, 3 hours, 2 days and 8 days ago, the 3-hour one critical and the others not
- **THEN** their weights are 1.0, 0.7, 0.3 and 0.1, and they are listed in this order

#### Scenario: Many related entities
- **WHEN** the machine has more than 4 related entities
- **THEN** alerts are read for the machine and 4 of them

#### Scenario: One entity fails
- **WHEN** reading alerts fails for one entity
- **THEN** alerts of the others are listed, the source shows as `unavailable` and says how many failed, and the round continues

#### Scenario: Alerta unavailable
- **WHEN** Alerta cannot be reached
- **THEN** the round reaches a decision, and the source shows as `unavailable`

#### Scenario: Only reads
- **WHEN** any round runs
- **THEN** only read requests are sent to Alerta

#### Scenario: Unknown age
- **WHEN** an alert's time cannot be read
- **THEN** its weight is 0.1

### Requirement: Declared values in observations
The observe step SHALL read a property value that the context broker returns as a value object -- `@value` with its datatype as `type` or `@type` -- as that `@value`, and a number written as a string inside a value object of a numeric datatype as that number. A declared number SHALL count as a signal like a plain one, and the facts given to the model SHALL carry the plain value.

#### Scenario: Declared double as a signal
- **WHEN** the observed machine's `temperature` is `{"type": "http://www.w3.org/2001/XMLSchema#double", "@value": 42.5}` with unit `CEL`
- **THEN** the step lists `temperature` among the signals with value 42.5, unit `CEL` and its recent trend

#### Scenario: Declared number written as a string
- **WHEN** the `temperature` is `{"type": "http://www.w3.org/2001/XMLSchema#double", "@value": "42.5"}`
- **THEN** the step lists it as the signal value 42.5

#### Scenario: Facts carry the plain value
- **WHEN** the step describes the machine to the model
- **THEN** the `temperature` fact reads 42.5 with its unit, without the datatype

#### Scenario: Plain and declared values together
- **WHEN** one attribute is a plain number and another a declared double
- **THEN** both are listed as signals, each once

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

### Requirement: A rejected root cause never becomes the decision
The decide step SHALL check the model's root cause against the root causes the operator rejected, as they were shown to the operator, whatever its case and punctuation. A match SHALL NOT be proposed: the round SHALL end waiting for input, with a request that names the rejected root cause and asks for more information or a support request, whatever the confidence. The instruction to the model not to repeat it SHALL stay.

#### Scenario: The model repeats a rejected root cause
- **WHEN** the operator rejected "Pump wear" and the decision, with confidence 0.9, names "pump WEAR."
- **THEN** nothing is proposed: the round waits for input with a request naming "Pump wear", and the decide step records it as rejected again

#### Scenario: A new root cause after a rejection
- **WHEN** the operator rejected "Pump wear" and the decision names "Clogged filter" at or above the threshold
- **THEN** the round waits for confirmation of "Clogged filter"

### Requirement: Scoring rules of the validation
The judge SHALL be given fixed scoring rules, the first match applying: data that contradicts a hypothesis, at most 0.10 and refuted; no related evidence, at most 0.30; weak or indirect evidence, at most 0.50; a corroborating trend, at most 0.75 and plausible; independent confirmation, at most 0.90 and confirmed. A hypothesis's own evidence field never counts, and absence of contradiction earns nothing. The judge SHALL list the values it relied on with their source.

#### Scenario: Rules in the prompt
- **WHEN** the judge is asked
- **THEN** its prompt holds the scoring rules, says that absence of contradicting evidence is not evidence, and holds the baseline, the checks' results, the limits, the signals with their trend, the data that could not be read and, with documents, the passages

#### Scenario: Cited evidence replaces the proposal's
- **WHEN** the judge cites "oil 63 °C at 10:05" for a hypothesis
- **THEN** the validated hypothesis's evidence is that list, and the evidence it was proposed with is kept apart as its proposed evidence

#### Scenario: Nothing cited
- **WHEN** the judge cites no value for a hypothesis
- **THEN** its evidence is empty, not the evidence it was proposed with

### Requirement: Caps on the judge's answer
The caps SHALL also hold on the model's answer: a confidence above its verdict's cap (refuted 0.10, inconclusive 0.50, plausible 0.75, confirmed 0.90) SHALL be lowered to it, keeping the model's value, and to 0.30 when the round collected no evidence at all: no baseline, limit, passage or readable check. A hypothesis the judge didn't assess SHALL count as inconclusive. A hypothesis below 0.20 SHALL be removed and listed with its title, verdict and confidence.

#### Scenario: Above the cap
- **WHEN** the judge answers confirmed 0.99, plausible 0.95 and refuted 0.5
- **THEN** the validated confidences are 0.90 and 0.75, the first keeps 0.99 as the value it was lowered from, and the refuted one is removed with 0.10 and listed

#### Scenario: The 0.30 cap only for a round without evidence
- **WHEN** the round collected some evidence, and the judge answers inconclusive 0.45 for a hypothesis without related evidence
- **THEN** it keeps 0.45, below the inconclusive cap of 0.50; the 0.30 cap applies only when the round collected nothing, as intended

#### Scenario: No evidence at all
- **WHEN** the time-series store and the context broker are unreachable and the judge answers confirmed 0.9
- **THEN** no hypothesis has a confidence above 0.30, and the round ends waiting for input

#### Scenario: Not assessed
- **WHEN** the judge leaves out a hypothesis proposed with 0.7
- **THEN** it is inconclusive with at most 0.50 and the notes say it was not assessed

#### Scenario: Within the cap
- **WHEN** the judge answers plausible 0.4 and evidence was collected
- **THEN** the confidence stays 0.4

### Requirement: Limits of the semantic model in the validation
The validation SHALL give the judge the semantic model's range or allowed values for up to 12 type and attribute pairs of the observed signals, with the current value; the backend reads them from the ontology as the run reads its other data. A pair with only a datatype or nothing SHALL be left out. A read that fails or takes more than 5 seconds SHALL leave that pair out, and the round SHALL go on. Without a limit source the section is empty.

#### Scenario: A range
- **WHEN** the semantic model gives the observed `temperature` a minimum of 10 and a maximum of 60
- **THEN** the judge's limits list the entity, its type, `temperature`, 10, 60 and the current value

#### Scenario: Semantic model unreachable
- **WHEN** every read of the limits fails
- **THEN** the judge's limits are empty and the round reaches its outcome

### Requirement: Why a document was searched
retrieve_manuals SHALL record for each document it searches why: with several documents, the criterion the model gave (`machine`: it matches the machine's type, manufacturer or product; `issue`: it can help to diagnose the issue) and the matching words as the reason; `only` with one document; `all` with a reason when the model chose no document it knows or its choice failed.

#### Scenario: Chosen with a reason
- **WHEN** the model chooses `spare-parts.pdf` for the issue with the reason "oil cooler part number", and an unknown name
- **THEN** the step's selection holds only `spare-parts.pdf` with criterion `issue` and that reason

#### Scenario: One document
- **WHEN** the realm has one ready document
- **THEN** the selection names it with criterion `only`

#### Scenario: None known
- **WHEN** the model chooses only names that aren't listed
- **THEN** all documents are searched, each in the selection with criterion `all` and a reason saying so

### Requirement: Related entities in any direction
Wherever related entities are read from the context broker (observe, the support request, a grant, the incident agent), they SHALL be the entities the machine's relationships point to and the entities whose relationships point to the machine, through any relationship: `partOf` and `measures` asked for first, then, while fewer than wanted are found, the broker's entities read in ID order, 1000 a page, at most 20,000.

#### Scenario: Any relationship
- **WHEN** a laser cutter points to an air filter with `hasFilter`, and another entity doesn't point to it
- **THEN** the filter's related entities are the laser cutter only

#### Scenario: Every page, within a bound
- **WHEN** the entity pointing to the machine is on a later page
- **THEN** it is found; when it lies beyond the bound of entities read, it isn't
