## 1. Backend

- [x] 1.1 Tests first: `backend/tests/test_streaming.py` covers the following. Verified: the tests fail before 1.2 and pass after.
  - the overview and the health rule (healthy, degraded, unhealthy, Flink down);
  - job selection and backpressure (levels, worst, unknown, not_found);
  - lag (groups, Flink sources, no consumer, negative → 0);
  - the grace for a consumer behind (stale metric, stuck, minimum, catch-up, cached answers);
  - not in a cluster, an RBAC refusal, not configured, Flink back after it was down;
  - the cache and `fresh`; GET only.
- [x] 1.2 `app/streaming.py` readers for Flink REST, the Kubernetes API (service-account token) and Kafka (aiokafka); settings in `app/config.py` (incl. `KAFKA_LAG_*`); routes in `app/api/streaming.py`. Verified: 1.1 passes, `ruff check` and `ruff format --check` are clean.
- [x] 1.3 `aiokafka` in `pyproject.toml`; `.env.example` and the backend README list the new settings. Verified: a fresh install imports it; the README lists every setting of `app/config.py`.

## 2. Frontend

- [x] 2.1 Tests first. Verified: they fail before 2.2–2.4 and pass after.
  - data-interface shapes for `streaming` (mock and recorded backend);
  - the Flink page: sections, cluster left of the jobs, health states and their recovery after a refresh, backpressure detail, Kafka's one indicator with the consumers behind and the collapsed topics, Kafka back after it couldn't be read, one source failing, refresh;
  - the navigation entry and the route.
- [x] 2.2 The `streaming` area in `interface.js` and `docs/data-interface.md`; backend source `sources/backend/streaming.js`; the fixtures recorded from a running platform. Verified: `tests/data/backendShapes.test.js`.
- [x] 2.3 Mock area with DevControls (stop Core Services, stop validation, backpressure, lag). Verified: `tests/flink/flink.test.jsx`.
- [x] 2.4 `features/flink/` page, route `/flink`, nav entry; Verified: `npm test`, `npm run lint`, coverage of the new files > 80 %.
- [x] 2.5 End-to-end: the Flink area on the mock source (open; degraded via DevControls; Kafka details) in `e2e/flink.spec.js`. Verified: the Playwright run passes.

## 3. Chart

- [x] 3.1 ServiceAccount, Role, RoleBinding, values `serviceAccount.*` and `platformReader.enabled`, config defaults for Flink, Kafka, the namespace and the lag grace (`kafkaLag*`); Verified: the repository's helm checks cover the render scenarios and pass.
- [x] 3.2 `helm/README.md`: what the Role grants, and how to turn it off. Verified: README review.

## 4. Verification

- [x] 4.1 On a platform installation: every scenario against the live cluster (TaskManagers, health states, backpressure, lag per KafkaTopic), and a heartbeat topic that stays up to date for 10 minutes without "behind". Verified: the scenarios' outcomes. Done on a platform installation (Flink 1.20.4): every section read live, the health states by stopping and starting the jobs, `iff.alerts.bulk` read by Core Services over 10 minutes (21 readings, lag 0–10, never behind), and the `streaming.*` fixtures recorded from it.
- [x] 4.2 Each scenario of the deltas listed in the pull request with the test or check that verifies it. Verified: the pull request's table.
