Issue: #103

# Proposal

## Why

Some edits read an attribute, change it and write it back whole: a change or an add at a path, an added sub-attribute, an update that brings a new sub-attribute, a value written in the exact form given, and the deletion of one dataset instance or of a sub-attribute below the top level. A device update that reaches the broker between the read and the write is overwritten: its value and `observedAt` are lost. The design of `gh-95-sub-attribute-on-attribute` named this cost. The backend serialises its own edits per entity, but it can't stop another writer, and the broker can't write on a condition.

## What Changes

- Before such a write, the backend reads the attribute again. When it changed since the edit read it, the edit is applied again to what was read the second time, and checked again, a bounded number of times.
- When the attribute changes on every attempt, as with a device that sends values faster than the edit can be written, the edit is refused as `conflict` with nothing written. The message names the attribute and tells the operator to reload it and edit it again.
- An edit that only merges members (a plain value change) is not affected: it keeps what a device changed meanwhile already.
- Known limitation: an update that reaches the broker between the re-check and the write can still be overwritten. The window shrinks from the whole edit to the moment between two requests; only a conditional write in the broker (NGSI-LD has none) closes it. #103 closes as mitigated; the remainder is a follow-up of its own.

## Capabilities

### Modified Capabilities
- `backend/explorer-api`: an edit that writes an attribute back whole keeps an update made between its read and its write.

## Out of Scope

- A conditional write in the broker (NGSI-LD has none), and writers outside this backend coordinating with it.
- Edits that merge members, and entity creation, import and bulk deletion.

## Impact

`architecture.md`: none of its sections is affected; the backend's write path to the context broker stays as described. Affected code: the explorer's broker client (`backend/app/ngsi/broker.py`).
