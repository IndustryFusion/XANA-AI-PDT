# Proposal

Issue: #166

## Why

*Delete by type* empties every selected type after one confirmation, and that confirmation names only the types:
- The operator learns the number of entities only after they are gone.
- Entities added in between are deleted silently.
- Nothing records who deleted what.

## What Changes

- **Count first.** Before the confirmation, the backend counts the entities per selected type and in total. The dialog names both, and its button says "Delete <n> entities". Without a count, nothing can be deleted; with a total of 0 there is nothing to delete.
- **Changed counts.** The deletion takes the confirmed counts and returns them beside the counts deleted, so a count that changed in the meantime is named in the result.
- **A record.** Every bulk deletion is recorded: who, when, the types with their confirmed and deleted counts, the total, the outcome, and a failure's message. The record is a log line, and a row in the memory database where there is one. A deletion never waits for its record and never fails on it.
- **Bulk deletions on the System page.** The page lists the latest 50 newest first, and says why the list is empty when there is no memory database or it can't be read.

## Capabilities

### Modified Capabilities
- `backend/explorer-api`: MODIFIED **Delete by type** (confirmed counts and the record); ADDED **Count before a bulk deletion** and **The record of bulk deletions**.
- `operator-ui/data-explorer`: MODIFIED **Import and bulk delete** (the count in the confirmation).
- `operator-ui/system-health`: ADDED **Bulk deletions**.

## Impact

- **Backend:**
  - `backend/app/api/ngsi.py`: `POST /api/ngsi/count-by-types`, the confirmed counts in `delete-by-types`, and `GET /api/ngsi/deletions`.
  - `backend/app/ngsi/broker.py`: the count.
  - `backend/app/ngsi/deletions.py` (new): the record.
  - `backend/migrations/010_bulk_deletions.sql` (new).
- **Frontend:**
  - `frontend/src/features/explorer/`: the dialog.
  - `frontend/src/features/system/`: the list.
  - `frontend/src/data/`: `countByTypes`, `deleteByTypes` with counts, and `listDeletions`, in the interface and both sources.
- **Affected sections of architecture.md:**
  - the memory database's schema (`bulk_deletions`);
  - the `/api/ngsi/*` row in the table of endpoints;
  - the System row in the table of UI areas.

## Out of Scope

- Undoing a deletion.
- Recording single-entity or attribute deletions.
- Who may delete by type: that needs the write role (#164).
