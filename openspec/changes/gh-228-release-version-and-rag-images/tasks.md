## 1. Version

- [ ] 1.1 A script that shows, sets and checks the version in every place, with a header and unit tests: a tag that fits, one that doesn't, a forgotten place, a tag that is no version, a place without a version. Verified by the tests, on a copy of the files.
- [ ] 1.2 `deployment.yml` and `rag-tool.yml` run it in a first job that every job building or publishing images waits for. Verified by a test that reads both workflows.

## 2. Images of the RAG tool

- [ ] 2.1 `rag-tool.yml` builds the three images on a Pull Request, checks that they don't run as root, and publishes them only from a version tag. Verified by the build on the Pull Request, and by a test that the publishing step depends on the tag.
- [ ] 2.2 The chart `rag-tool` uses the published images and `v<appVersion>` by default. Verified by rendering the chart with and without own values in CI; the first case fails before the change.

## 3. Documentation

- [ ] 3.1 `helm/README.md` and `rag-tool-microservice/docs/kubernetes.md` say which images a tag publishes, how to set the version, and the tag for self-built images. Verified by reading them against the chart.
