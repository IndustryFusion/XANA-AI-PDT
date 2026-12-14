## ADDED Requirements

### Requirement: A whole-attribute write keeps an update made meanwhile
When an edit writes an attribute back whole, the backend SHALL check, just before the write, that the attribute is still as the edit read it. When it changed, the backend SHALL apply the edit again to the attribute as it is now, a bounded number of times, and SHALL refuse the edit as `conflict`, with nothing written, when the attribute changed on every attempt.

#### Scenario: A device update between the read and the write
- **GIVEN** an edit that writes an attribute back whole: a change or an add at a path, an added sub-attribute, the deletion of a dataset instance, or a value written in the exact form given
- **WHEN** a device updates the attribute after the edit read it and before it wrote it
- **THEN** the attribute holds the device's update and the edit

#### Scenario: An attribute that keeps changing
- **WHEN** the attribute changes on every attempt to write the edit
- **THEN** the edit is refused as `conflict`, nothing is written, and the message tells the operator to reload the attribute and edit it again
