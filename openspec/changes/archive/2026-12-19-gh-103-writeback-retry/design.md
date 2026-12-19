## Context

The broker client writes some edits as the whole attribute (`_write_attribute`, the overwrite branch of an update), after reading the entity. A per-entity lock keeps this process's own edits apart. A device update arriving through the broker between the read and the write is lost (#103, note 5 of the review of #96).

## Decisions

### D1: Check by reading again just before the write

The attribute is read again right before the write and compared with what the edit was applied to: every instance, its value, `observedAt` and sub-attributes. On a difference the edit is applied again to the second read.
- *Alternative: compare `observedAt` or `modifiedAt` only.* Rejected: a device may write without `observedAt`, and the broker's `modifiedAt` needs system attributes in every read. Comparing the attribute itself catches any change.
- *Alternative: a conditional write.* Not available: NGSI-LD has no conditional update. The re-read narrows the window to the time between the second read and the write; it can't close it.

### D2: A bounded number of attempts, then refuse

Three attempts, then `conflict` with nothing written and a message for the operator.
- *Alternative: retry without bound.* Rejected: a device that writes faster than the edit would keep the request open.
- *Alternative: write anyway after the last attempt.* Rejected: that is the data loss this change removes.

### D3: Merges are not checked

A merge sends only the members given, so a device's change to other members survives it. Checking it would refuse value edits on fast-changing attributes for no gain.

No conflict with `architecture.md` or other specs.
