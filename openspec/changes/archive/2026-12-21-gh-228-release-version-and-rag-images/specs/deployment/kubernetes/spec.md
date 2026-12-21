## MODIFIED Requirements

### Requirement: Images built in CI
Every Pull Request that changes an image of the backend or the frontend or the chart SHALL build both images and check the chart. Every Pull Request that changes an image of the RAG tool SHALL build the tool's three images: the ingestion service, the retrieval service and the MCP gateway. Images SHALL be published only from a version tag, all five to the same registry and with that tag.

#### Scenario: Pull Request
- **WHEN** a Pull Request changes the chart or an image's files
- **THEN** CI builds both images and checks the chart, without publishing anything

#### Scenario: Pull Request that changes the RAG tool
- **WHEN** a Pull Request changes the files of an image of the RAG tool
- **THEN** CI builds the tool's three images, without publishing anything

#### Scenario: Version tag
- **WHEN** a tag such as `v1.0.0` is pushed
- **THEN** CI publishes the backend's, the frontend's and the RAG tool's three images with that tag

## ADDED Requirements

### Requirement: A version tag names the version of its commit
Every place in the repository that carries the product's version SHALL have the same one: the packages of the frontend, the backend, the agent and the RAG tool's services, the version the backend's interface reports, both charts with the version of their application, and the image tag of the production environment. CI SHALL check this on every Pull Request that changes an image or a chart. For a version tag, CI SHALL compare the tag with all of them before it builds or publishes any image.

#### Scenario: The tag fits
- **WHEN** the tag `v1.0.0` is pushed on a commit whose files all say 1.0.0
- **THEN** CI builds and publishes the images

#### Scenario: The tag doesn't fit
- **WHEN** the tag `v1.0.0` is pushed on a commit in which one file still says 0.1.0
- **THEN** CI fails, names that file with its version and the tag, and publishes no image

#### Scenario: A place was forgotten
- **WHEN** a Pull Request changes the version in some of the places only
- **THEN** CI fails and names the places that differ

#### Scenario: A tag that is no version
- **WHEN** the tag `vtest` is pushed
- **THEN** CI fails and publishes no image

### Requirement: The RAG tool installs from the published images
The RAG tool's chart SHALL use the published images by default, with the tag that belongs to the version of its application. A registry or a tag that is set SHALL win.

#### Scenario: Nothing is set
- **WHEN** the chart is rendered for the application's version 1.0.0 without a registry or a tag
- **THEN** the three images come from the project's public registry with the tag `v1.0.0`

#### Scenario: An own registry and tag
- **WHEN** the repository and the tag of an image are set
- **THEN** that image is used as set
