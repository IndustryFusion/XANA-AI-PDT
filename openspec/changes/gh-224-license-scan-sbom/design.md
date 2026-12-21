# Design

## Context

DigitalTwin scans with FOSSA. The maintainer decided on 2026-12-21 to use a scan without FOSSA here. The SBOMs, the header check and the pull request script follow DigitalTwin's. There is no conflict with architecture.md or an existing spec.

## Decisions

- **syft names the packages and their licenses.** It is the tool of the SBOMs already. Alternative considered: FOSSA, which needs a key and is not available for more repositories.
- **Installed packages are scanned, not lists of names**, because only they bring the license texts along: npm packages after `npm ci` without scripts, Python packages in the built images, Java libraries before they become one jar.
- **The scan fails on the GPL and the AGPL only.** A choice such as "BSD OR GPL", a linking exception and the LGPL pass. A package without a known license is named and does not fail. A package that was looked at can be accepted, with a reason, in `.github/licenses-accepted`.
- **Copies of scripts, not a call of DigitalTwin's workflows.** A called workflow would make this repository's checks depend on another one's `main`. Alternative considered: one shared workflow; it can still come.
- **The scan has its own schedule** instead of a job in a nightly build, so that nothing waits for it.
- **SBOMs of images are made from images built in the run**, because no image is published every night. Alternative considered: only published images, which would leave most nights without one.
- **The repository's SBOM comes from GitHub's dependency graph, and from syft where the graph is off.**
- **The job that may write installs and builds nothing.** The scan installs packages and only reads; the proposal gets the generated file.
- **The header check asks for a license, not for a holder**, so that files of others keep their notices.

## Risks

- Some packages bring no license text along. For npm packages the license section of the README counts too. The list marks what is still missing and links the general text of the license.
- A license is what the package says about itself. FOSSA also searches the source code; this scan does not.
- Python packages without a fixed version can change from one night to the next; then the open pull request is updated.
- GitHub starts no checks for a pull request opened by a workflow; its text says how to start them.
