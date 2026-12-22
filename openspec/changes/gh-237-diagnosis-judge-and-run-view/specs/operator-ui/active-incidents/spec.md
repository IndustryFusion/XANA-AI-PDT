## ADDED Requirements

### Requirement: Long issues in the open runs list
An issue in the open runs list SHALL break a long word or IRI anywhere, show at most four lines, and give its whole text as the tooltip, so that it stays inside its card at any width.

#### Scenario: An issue with a long IRI
- **WHEN** a run's issue holds a long IRI, at a width of 1280 or 800 pixels
- **THEN** the issue stays inside its card in the list, its whole text is the tooltip, and the page doesn't scroll sideways
