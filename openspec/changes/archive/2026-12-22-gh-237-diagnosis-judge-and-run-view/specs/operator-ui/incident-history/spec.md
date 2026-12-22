## ADDED Requirements

### Requirement: Long issues in the history
An issue in the list of past incidents SHALL break a long word or IRI anywhere, show at most four lines, and give its whole text as the tooltip. The fields of an incident's detail SHALL break long words, so that they stay inside the detail.

#### Scenario: An issue with a long IRI
- **WHEN** a past incident's issue holds a long IRI
- **THEN** the issue stays inside its card in the list, with its whole text as the tooltip

#### Scenario: A long value in the detail
- **WHEN** an incident's root cause holds a long IRI
- **THEN** the detail shows it broken inside the detail, without sideways scrolling
