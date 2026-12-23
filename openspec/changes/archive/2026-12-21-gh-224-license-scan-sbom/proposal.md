# Proposal

Issue: #224

## Why

The licenses of this repository's dependencies are not checked regularly, nothing lists the software in its repository and images every night, and nothing stops a file without a license header. DigitalTwin has solved this (its gh-1421); all public IndustryFusion repositories are to do the same.

## What Changes

- A license scan every night, on release tags and on demand, with syft. It needs no key and no account. DigitalTwin uses FOSSA, which is not available for more repositories.
- `THIRD-PARTY-LICENSES.md`, generated from the packages that the scan finds. The scan proposes it in a pull request when it says something new.
- SPDX SBOMs of the repository and of each image, as artifacts of the nightly run.
- A `NOTICE` that names the copyright holders.
- A check on every pull request that each source file, Dockerfile and YAML file has a license header.

## Capabilities

### New Capabilities

- `ci/third-party-licenses`: the license files, how they are generated, the SBOMs and the license headers.

### Modified Capabilities

None.

## Impact

- New: three workflows, scripts with their tests in `.github/scripts`, `NOTICE` and `THIRD-PARTY-LICENSES.md`.
- No secret is needed. The scan asks Maven Central for the descriptions of public Java packages, where there are any.
- One job may write: it pushes one fixed branch and opens a pull request. It never merges.
- Affected sections of architecture.md: none.

## Out of Scope

- License files inside the images, and the source code of copyleft packages in them (DigitalTwin's gh-1527).
- Who holds the copyright of existing files: files with another holder's notice keep it.
