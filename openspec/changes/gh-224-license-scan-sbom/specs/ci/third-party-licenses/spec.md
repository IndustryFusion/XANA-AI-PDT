## ADDED Requirements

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
- **WHEN** the key of the scan service is not set
- **THEN** the scan fails and names the missing secret

### Requirement: Generated third-party licenses
`THIRD-PARTY-LICENSES.md` SHALL be generated from the scan's report. The part between its two markers SHALL be maintained by hand and be carried over unchanged. A report that is missing, empty or incomplete SHALL fail the job, and no file SHALL be written.

#### Scenario: The part by hand
- **WHEN** the file is generated again
- **THEN** the part between the markers is the same, byte for byte

#### Scenario: A report that is cut off
- **WHEN** the report lists more components than it describes
- **THEN** the job fails and the file stays as it was

### Requirement: A pull request for a real change
The nightly run SHALL open a pull request with the new file when it differs from the committed one in more than the date and the revision, or update the open one. One job alone SHALL have the right to write. It SHALL NOT merge or push to the default branch.

#### Scenario: Nothing new
- **WHEN** the report differs in its date and revision only
- **THEN** no pull request is opened and no branch is pushed

#### Scenario: A new component
- **WHEN** the report names a component the committed file does not
- **THEN** a pull request proposes the new file and names the component and its licenses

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
