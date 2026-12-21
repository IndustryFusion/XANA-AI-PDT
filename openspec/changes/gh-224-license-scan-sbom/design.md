# Design

## Context

DigitalTwin's generator takes the project's name and address as arguments, so that other repositories can use it unchanged. This change does so. There is no conflict with architecture.md or an existing spec.

## Decisions

- **Copies of DigitalTwin's scripts, not a call of its workflows.** A called workflow would make this repository's checks depend on another one's `main`. Alternative considered: one shared workflow; it can still come, the scripts are the same.
- **The scan has its own schedule** instead of a job in a nightly build, so that nothing waits for it and a missing key can't stop a build.
- **SBOMs of images are made from images built in the run**, because no image is published every night. Alternative considered: only published images, which would leave most nights without one.
- **The repository's SBOM comes from GitHub's dependency graph, and from syft where the graph is off.**
- **Three jobs around the generated file**, as in DigitalTwin: the scan has FOSSA's key and only reads; the generation has neither key nor write access; the proposal may write and has no key.
- **The header check asks for a license, not for a holder**, so that files of others keep their notices.

## Risks

- FOSSA calls the markdown form of its report subject to change. The generator checks it and fails instead of writing a wrong file.
- GitHub starts no checks for a pull request opened by a workflow; its text says how to start them.
