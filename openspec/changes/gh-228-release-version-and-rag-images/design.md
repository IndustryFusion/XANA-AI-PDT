## Context

`deployment.yml` runs on Pull Requests, on main and on `v*` tags. On a tag its last job publishes backend and frontend to `ghcr.io/industryfusion`, tagged as the git tag. The chart `xana-pdt` asks for `v<appVersion>` when no tag is set. `rag-tool.yml` runs the RAG tool's tests, not on tags, and builds no image; the nightly SBOM workflow builds them.

## Goals / Non-Goals

**Goals:** a tag can't publish images that no installation asks for; the RAG tool installs from published images.

**Non-Goals:** changing how backend and frontend are built or published.

## Decisions

### D1. A script knows the places, and both workflows run it first

A script lists every place that carries the version, sets it, and compares the places with each other or with a tag. It fails when a place has no version or more than one, so a file that changes its form is noticed. Each of the two workflows has a first job that runs it, and the jobs that build or publish wait for it. Without a tag, the job checks that the places agree.

Alternatives: deriving every version from the tag at build time, which leaves the files of a tagged commit wrong for whoever installs from a checkout; one place that the others read, which `package.json`, `pyproject.toml` and `Chart.yaml` don't support.

### D2. The RAG tool's images are built in the RAG tool's workflow

A job per image there builds on a Pull Request that changes the tool or its chart, and publishes on a version tag. The images are large, and a Pull Request that changes only the backend doesn't have to build them.

Alternative: the job in `deployment.yml`, which would build them on every change of XANA. The cost of D2 is that a tag starts two workflows, so one can fail while the other publishes; running the failed one again completes the release.

### D3. The names stay, the registry is the one of the other images

`rag-tool-ingestion-service`, `rag-tool-retrieval-service` and `rag-tool-mcp` in `ghcr.io/industryfusion`, the names the chart and its documentation already use. Prefixing them with `xana-ai-pdt-` would only rename what users have built.

### D4. The chart's default tag gets the `v`

Published images carry the git tag, `v1.0.0`, so the default is `v<appVersion>`, as in the chart `xana-pdt`. Publishing a second tag without the `v` would avoid the breaking change, but leave two names for one image. No image of the RAG tool has been published yet, so only self-built ones are affected.

## Risks / Trade-offs

- A package on `ghcr.io` can be private when it is first published. → The release steps check that the images can be pulled without a login.
- The ingestion image is large, and a build may fill the runner's disk. → The nightly SBOM workflow already builds it on the same kind of runner, and each image has its own job.
