## ADDED Requirements

### Requirement: Reading the factory's data needs a read role
For an operator who may not read the factory's data, the UI SHALL grey out every way into the Data explorer with the reason as its tooltip, and SHALL show the reason on the Data Explorer page and in the data overview without reading from the context broker. With sign-in off, or when the backend does not tell, nothing SHALL be greyed out.

#### Scenario: No read role
- **WHEN** the signed-in operator has neither Factory-Admin nor Factory-Reader
- **THEN** the navigation's Data explorer, the Data overview tile's title, entity names linking into the explorer and "Open in data explorer" or "Go to … in the data explorer" in menus are greyed out with "You may not read the factory's data: that needs Factory-Admin or Factory-Reader on client <client>." and nothing is read from the broker

#### Scenario: Sign-in off
- **WHEN** sign-in is off
- **THEN** nothing is greyed out

### Requirement: Changing the factory's data needs the write role
For an operator who may read but not change the factory's data, the UI SHALL grey out every change control with the reason as its tooltip, start none of them, and show the raw JSON read-only.

#### Scenario: Reader
- **WHEN** the signed-in operator has Factory-Reader only
- **THEN** Import, Delete by type, adding, editing and deleting attributes and deleting entities are greyed out with "You may not change the factory's data: that needs Factory-Admin on client <client>." and a click on one does nothing, and the raw JSON can be read but not applied
