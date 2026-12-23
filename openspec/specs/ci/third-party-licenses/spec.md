# ci/third-party-licenses Specification

## Purpose
Defines how the licenses of third-party packages are checked, listed and kept up to date, how the software bills of materials are made, and which files need a license header.

## Requirements

### Requirement: The license files
The repository SHALL have `LICENSE`, a `NOTICE` maintained by hand with the copyright holders, and `THIRD-PARTY-LICENSES.md` with the copyright notices and license texts of third-party components.

#### Scenario: A file is missing
- **WHEN** one of the three files is missing or empty
- **THEN** a check of the pull request fails

### Requirement: Nightly license scan
The licenses of the dependencies SHALL be scanned every night, on release tags and on demand. No test and no build SHALL wait for the scan.

#### Scenario: The scan fails
- **WHEN** the nightly scan fails
- **THEN** its annotation says that it is the licenses and not a test, and builds run as usual

#### Scenario: No key
- **WHEN** the repository has no secret of a scan service
- **THEN** the scan runs all the same

### Requirement: Licenses that are not allowed
The scan SHALL fail when a package may only be used under the GPL or the AGPL, unless the package is accepted with a reason in `.github/licenses-accepted`. It SHALL name packages without a known license.

#### Scenario: A package under the GPL
- **WHEN** a package names the GPL as its only license
- **THEN** the scan fails and names the package

#### Scenario: A choice of licenses
- **WHEN** a package leaves the choice between the BSD license and the GPL
- **THEN** the scan passes

### Requirement: Generated third-party licenses
`THIRD-PARTY-LICENSES.md` SHALL be generated from the packages that the scan finds, with the license texts that they bring along. The part between its two markers SHALL be maintained by hand and be carried over unchanged. A result that is missing, empty or incomplete SHALL fail the job, and no file SHALL be written.

#### Scenario: A package without a license text
- **WHEN** a package brings no license text along
- **THEN** the file marks it and names its license

#### Scenario: The part by hand
- **WHEN** the file is generated again
- **THEN** the part between the markers is the same, byte for byte

#### Scenario: A result that is cut off
- **WHEN** the packages of an image are missing or can't be read
- **THEN** the job fails and the file stays as it was

### Requirement: A pull request for a real change
The nightly run SHALL open a pull request with the new file when it differs from the committed one, or update the open one. One job alone SHALL have the right to write. It SHALL NOT merge or push to the default branch.

#### Scenario: Nothing new
- **WHEN** the scan finds the same packages with the same licenses and texts
- **THEN** no pull request is opened and no branch is pushed

#### Scenario: A new package
- **WHEN** the scan finds a package that the committed file does not name
- **THEN** a pull request proposes the new file and names the package and its licenses

### Requirement: Software bills of materials
The nightly run SHALL write an SPDX SBOM of the repository and of each of its container images, as artifacts of the run. An SBOM without packages SHALL fail the job.

#### Scenario: A nightly run
- **WHEN** the nightly run has finished
- **THEN** it has one artifact with an SBOM for the repository and one for each image

### Requirement: License headers
Every source file, Dockerfile and YAML file SHALL start with a license header. New files SHALL name the IndustryFusion Foundation; files with the notice of another holder SHALL keep it.

#### Scenario: A Dockerfile without a header
- **WHEN** a pull request adds a Dockerfile without a license header
- **THEN** a check fails and names the file

#### Scenario: A file of another holder
- **WHEN** a file has another holder's notice and a license
- **THEN** the check passes
