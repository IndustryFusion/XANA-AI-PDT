[![FOSSA Status](https://app.fossa.com/api/projects/git%2Bgithub.com%2FIndustryFusion%2FXANA-AI-PDT.svg?type=shield&issueType=license)](https://app.fossa.com/projects/git%2Bgithub.com%2FIndustryFusion%2FXANA-AI-PDT?ref=badge_shield&issueType=license)

## XANA-AI-PDT

AI Agent for IndustryFusion Process Digital Twins

### Getting started

XANA runs next to the [IndustryFusion digital twin platform](https://github.com/IndustryFusion/DigitalTwin) and uses its context broker, identity provider, databases and services.

- **Deploy it on a cluster with the platform:** [Quick start in `helm/README.md`](helm/README.md#quick-start), then the rest of that file for every setting.
- **Develop and run it locally:** the backend's [local environment](backend/README.md#local-environment), with Docker Compose and stand-ins for the platform, and the [operator UI](frontend/README.md), which also runs on its own mock data.
- **How it fits together:** [architecture.md](architecture.md).

### Releases

A version tag such as `v1.0.0` publishes XANA's images to `ghcr.io/industryfusion`. Each release names the DigitalTwin release it needs, in its [release notes](RELEASE-NOTES.md) and in [`docs/digitaltwin-release`](docs/digitaltwin-release); DigitalTwin is released first. [helm/README.md](helm/README.md#quick-start) describes the installation of a release.

### Contributing
Changes follow a specification-driven workflow with [OpenSpec](https://github.com/Fission-AI/OpenSpec). See [CONTRIBUTING.md](CONTRIBUTING.md).

### LICENSE
[![FOSSA Status](https://app.fossa.com/api/projects/git%2Bgithub.com%2FIndustryFusion%2FXANA-AI-PDT.svg?type=large&issueType=license)](https://app.fossa.com/projects/git%2Bgithub.com%2FIndustryFusion%2FXANA-AI-PDT?ref=badge_large&issueType=license)
