# Tasks

## 1. Files

- [x] 1.1 `NOTICE` and `THIRD-PARTY-LICENSES.md` (verified by `third-party-licenses.bats`)
- [x] 1.2 License headers on the files without one (verified by `license-headers.bats`)

## 2. Workflows

- [x] 2.1 License scan with generator and pull request script (verified by `third-party-licenses.bats` and `third-party-licenses-pr.bats`)
- [ ] 2.2 SBOMs of the repository and of every image (verified by the run of the SBOM workflow in the pull request)
- [ ] 2.3 Header check on pull requests (verified by its run in the pull request)

## 3. After the merge

- [ ] 3.1 `FOSSA_API_KEY` is set, and the first nightly scan proposes the generated `THIRD-PARTY-LICENSES.md`
