Issue: #228

## Why

A `v*` tag is to become a release of XANA. Nothing compares the tag with the version in the repository, which is in more than ten places: a tag `v1.0.0` on a commit whose files say 0.1.0 publishes images that no installation asks for, and the installation asks for images that don't exist. The three images of the RAG tool aren't published at all, and its chart names a placeholder registry.

## What Changes

- A version tag is refused, before anything is built or published, when it differs from a version in the repository. Every Pull Request checks that all places agree.
- One command shows, sets and checks the version.
- A version tag also publishes the RAG tool's three images, `rag-tool-ingestion-service`, `rag-tool-retrieval-service` and `rag-tool-mcp`, to the registry of the other images. A Pull Request that changes them builds them without publishing.
- The chart `rag-tool` uses the published images by default. Its default tag becomes `v<appVersion>`, as in the chart `xana-pdt`. **BREAKING** for an installation that sets its own registry but no tag: its images need the tag `v0.1.0` instead of `0.1.0`, or the tag set.

## Out of Scope

- The version itself: it changes with the release.
- License files in the images, and SBOMs attached to a release: no image of XANA has them today.
- Using the RAG tool from XANA (#211).
- Release candidates get no treatment of their own: `v1.0.0-rc1` is a version like any other.

## Capabilities

### Modified Capabilities

- `deployment/kubernetes`: which images a version tag publishes, and what is checked before.

## Impact

- `.github/workflows/deployment.yml`, `.github/workflows/rag-tool.yml`, a new script with its tests, `helm/charts/rag-tool`, `helm/README.md`, `rag-tool-microservice/docs/kubernetes.md`.
- architecture.md: no section is affected.
