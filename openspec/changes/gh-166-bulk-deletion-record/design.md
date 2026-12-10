# Design

## Context

*Delete by type* asks the backend to delete every entity of the given types, page by page, and reports the count per type afterwards. The broker counts a query's results with `count=true` and returns the number in `NGSILD-Results-Count`, so one request per type with `limit=1` reads a count with at most one entity (with `limit=0` the broker reports 0).

There is no conflict with architecture.md or the existing specs. The memory database gains one table, applied at startup as every migration is. architecture.md's schema, endpoint table and UI areas name the additions.

## Decisions

### D1: Count per type before the confirmation

`POST /api/ngsi/count-by-types` reads each type's count with `count=true&limit=1`, at most eight at a time. Only a type the broker lists is asked for, as the deletion does; any other counts 0. The dialog shows the counts and the total, and offers deletion only with a total above 0.

Alternatives:
- *Count in the frontend by paging.* That reads every entity only to count them.
- *Show the count only after the deletion,* as today. That is the problem.

### D2: Delete what exists, and name a changed count

The deletion takes the confirmed counts (`expected`) and returns them beside the deleted counts. It doesn't refuse when they differ, so the operator sees the difference in the result.

Alternative: *Refuse when a count changed.* A new count would race the same way, and an operator who wants the types emptied would only repeat it.

### D3: The record

A log line `bulk_deletion {json}` is written always, and a row of `bulk_deletions` where there is a memory database. The deletion is done first, and a failed write of the record is logged, so the record never blocks or fails a deletion. Without a database, the log line is the record. A failed deletion is recorded with what went before the failure and its message, and a request that deletes nothing is recorded as well.

Alternatives:
- *Log only.* Operators can't see it on the System page.
- *An entity in the broker.* That would mix audit data with the factory's data, and it would be gone with the next bulk deletion of its type.

### D4: The latest 50 on the System page

`GET /api/ngsi/deletions` returns the latest 50, newest first. When there is no database, or it can't be read, the answer says why. There is no paging.

Alternative: *Paging.* Bulk deletions are rare, and the log keeps everything.
