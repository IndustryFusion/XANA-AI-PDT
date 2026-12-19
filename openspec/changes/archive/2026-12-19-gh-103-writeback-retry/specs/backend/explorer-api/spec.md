## ADDED Requirements

### Requirement: A whole-attribute write keeps an update made before its re-check
When an edit writes an attribute back whole, the backend SHALL read the attribute again just before the write and check that it is still as the edit read it. When it changed, the backend SHALL apply the edit again to the attribute as it is now, a bounded number of times, and SHALL refuse the edit as `conflict`, with nothing written, when the attribute changed on every attempt.

#### Scenario: A device update before the re-check
- **GIVEN** an edit that writes an attribute back whole: a change or an add at a path, an added sub-attribute, the deletion of a dataset instance, or a value written in the exact form given
- **WHEN** a device updates the attribute after the edit read it and before the edit read it again to check it
- **THEN** the attribute holds the device's update and the edit

#### Scenario: An attribute that keeps changing
- **WHEN** the attribute changes on every attempt to write the edit
- **THEN** the edit is refused as `conflict`, nothing is written, and the message tells the operator to reload the attribute and edit it again

#### Scenario: An update between the re-check and the write
- **WHEN** a device updates the attribute after the edit's re-check and before its write
- **THEN** the update can still be overwritten, as the broker offers no conditional write that would close this window
