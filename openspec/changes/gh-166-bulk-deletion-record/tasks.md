# Tasks

## 1. Backend

- [x] 1.1 Count per type before a bulk deletion (D1). Verify with unit tests for *Count before a bulk deletion*, and a real-broker test for more than one page.
- [x] 1.2 Take the confirmed counts in the deletion and return them (D2). Verify with unit tests for *A count that changed* of *Delete by type*.
- [x] 1.3 Record every bulk deletion in the log and the memory database (`010_bulk_deletions`), and list the latest 50 (D3, D4). Verify with unit tests for every scenario of *The record of bulk deletions*, against a database.

## 2. Operator UI

- [x] 2.1 Show the count in the confirmation and the changed count in the result. Verify with component tests for the scenarios of *Import and bulk delete*.
- [x] 2.2 List the bulk deletions on the System screen. Verify with component tests for *Bulk deletions*.
- [x] 2.3 Add `countByTypes`, `deleteByTypes` with counts, and `listDeletions` to the interface and both sources, with the backend fixtures and `frontend/docs/data-interface.md`. Verify with the interface and shape tests.

## 3. End to end, documents and checks

- [x] 3.1 Verify end to end: in the browser on the mock source (count, confirm, result, the System list) and on the backend source against a real broker.
- [x] 3.2 Verify on a platform deployment: a deletion of a test type with its count, and the record on the System page.
- [x] 3.3 Name the table in architecture.md's schema, the endpoints in the `/api/ngsi/*` row and the list in the System row, and the record in backend/README.md. Verify by reading them against the delta.
- [x] 3.4 Run the linters, the tests and the production build, and measure the coverage of the changed code. Verify that all pass and the coverage is above 80 %.
