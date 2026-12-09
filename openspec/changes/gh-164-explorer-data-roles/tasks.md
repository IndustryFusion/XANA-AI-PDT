# Tasks

## 1. Backend

- [ ] 1.1 Report the rights in the session status, from client and realm roles (D1). Verify with unit tests per role, per role kind and without sign-in for *Rights on the factory's data*.
- [ ] 1.2 Refuse every change route without Factory-Admin, before the broker (D2). Verify with unit tests per route that the broker isn't called, and that without sign-in the broker decides, for *Changes need the write role*.
- [ ] 1.3 Check the brokers' availability without a token, list `access` and key the cache by the operator's rights (D4). Verify with unit tests for every scenario of *Availability apart from access*, *The operator's access in the health report* and the modified *Every connection in the health report* and *The context broker's answer in its check*.
- [ ] 1.4 Add the refused machine watch as a state of its own (D5). Verify with unit tests for 401, 403 and other failures.
- [ ] 1.5 Report not configured for the dataspace and IFRIC (D6). Verify with unit tests for each missing setting, a stored credential, and configured but down.

## 2. Operator UI

- [ ] 2.1 Grey out the explorer's entry points without a read role, and read nothing (D3). Verify with component tests for every scenario of *Reading the factory's data needs a read role*.
- [ ] 2.2 Grey out the change controls without the write role, and make the raw JSON read-only. Verify with component tests for every scenario of *Changing the factory's data needs the write role*.
- [ ] 2.3 Add "Your access" to the System area, access lines to the dashboard, and "Not configured" as a neutral state. Verify with component tests for *Your access*, *Not configured* and *Access beside the health*.
- [ ] 2.4 Add the mock source's controls (no read role, no write role, access refused) and update the interface shapes, the backend fixtures and `frontend/docs/data-interface.md`. Verify with the interface and shape tests.

## 3. End to end, documents and checks

- [ ] 3.1 Verify end to end in the browser on the mock source: no read role, no write role, the health without a read role, an outage, and a dataspace that is not configured.
- [ ] 3.2 Verify on a platform deployment with three operators (no data role, Factory-Reader, Factory-Admin): the greyed-out controls, the backend's 403, the broker's own refusal, and the health report per operator.
- [ ] 3.3 Update architecture.md's rows (System, Data explorer, `/api/ngsi/*`), `helm/README.md`'s broker check and `backend/README.md`'s write role. Verify by reading them against the delta.
- [ ] 3.4 Run the linters, the tests and the production build, and measure the coverage of the changed code. Verify that all pass and the coverage is above 80 %.
