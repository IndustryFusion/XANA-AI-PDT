#!/usr/bin/env bats
#
# Copyright (c) 2026 IndustryFusion Foundation
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#   http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# XANA's version is the same everywhere, and a version tag names it before an
# image is built or published. The release is rehearsed on a copy of the files.

bats_require_minimum_version 1.5.0

ROOT="${BATS_TEST_DIRNAME}/../../.."

setup() {
    TREE="${BATS_TEST_TMPDIR}/tree"
    mkdir -p "${TREE}"
    # every file that holds the version, and the script itself
    { echo .github/scripts/release_version.py
      python3 "${ROOT}/.github/scripts/release_version.py" show | cut -f2 | sort -u
    } | tar c -C "${ROOT}" -T - | tar x -C "${TREE}"
    VERSION="${TREE}/.github/scripts/release_version.py"
}

@test "rehearsal: a candidate, then the release; each commit fits only its own tag" {
    python3 "${VERSION}" set v1.0.0-rc1
    run -0 python3 "${VERSION}" check v1.0.0-rc1
    run -1 python3 "${VERSION}" check v1.0.0
    [[ "${output}" == *"::error::frontend/package.json has v1.0.0-rc1, not v1.0.0"* ]]
    python3 "${VERSION}" set v1.0.0
    run -0 python3 "${VERSION}" check v1.0.0
    run -1 python3 "${VERSION}" check v1.0.1
}

@test "set changes the versions and nothing else" {
    cp -r "${TREE}" "${BATS_TEST_TMPDIR}/before"
    python3 "${VERSION}" set v9.8.7
    run diff -r "${BATS_TEST_TMPDIR}/before" "${TREE}"
    changed=$(grep '^>' <<<"${output}")
    [ "$(wc -l <<<"${changed}")" = "$(python3 "${VERSION}" show | wc -l)" ]
    [ "$(grep -c '9\.8\.7' <<<"${changed}")" = "$(wc -l <<<"${changed}")" ]
    # the lock file is still JSON, and only the package's own version changed
    [ "$(jq -r '.version, .packages[""].version' "${TREE}/frontend/package-lock.json" | sort -u)" = 9.8.7 ]
}

@test "one place that was forgotten stops the release and is named" {
    python3 "${VERSION}" set v1.0.0
    sed -i 's/^imageTag: .*/imageTag: v0.1.0/' "${TREE}/helm/environment/production.yaml"
    run -1 python3 "${VERSION}" check v1.0.0
    [ "${output}" = "::error::helm/environment/production.yaml has v0.1.0, not v1.0.0" ]
    run -1 python3 "${VERSION}" check
    [ "${output}" = "::error::helm/environment/production.yaml has v0.1.0, not v1.0.0" ]
}

@test "a file without its version is noticed" {
    sed -i '/^version/d' "${TREE}/backend/pyproject.toml"
    run -2 python3 "${VERSION}" check
    [[ "${output}" == *"backend/pyproject.toml: 0 versions found, expected 1"* ]]
}

@test "what is no version is refused, and nothing is written" {
    cp -r "${TREE}" "${BATS_TEST_TMPDIR}/before"
    for tag in 1.0.0 v1.0 vtest v1.0.0-rc 'v1.0.0 x' ''; do
        run -2 python3 "${VERSION}" set "${tag}"
        run -2 python3 "${VERSION}" check "${tag}"
    done
    diff -r -x __pycache__ "${BATS_TEST_TMPDIR}/before" "${TREE}"
}

@test "every place in the repository has the same version" {
    run -0 python3 "${ROOT}/.github/scripts/release_version.py" check
}

@test "both workflows check the version before a job builds or publishes, and publish only from a version tag" {
    run -0 python3 - "${ROOT}/.github/workflows" <<'PY'
import pathlib
import sys
import yaml

TAG = "startsWith(github.ref, 'refs/tags/v')"
published = set()
for name in ("deployment.yml", "rag-tool.yml"):
    workflow = yaml.safe_load((pathlib.Path(sys.argv[1]) / name).read_text())
    assert workflow[True]["push"]["tags"] == ["v*"], name
    jobs = workflow["jobs"]
    [check] = [s for s in jobs["version"]["steps"] if "release_version.py" in s.get("run", "")]
    assert "needs" not in jobs["version"] and "if" not in jobs["version"], name
    assert check["env"]["TAG"] == "${{ startsWith(github.ref, 'refs/tags/') && github.ref_name || '' }}", check

    def before(job):
        needs = jobs[job].get("needs") or []
        needs = [needs] if isinstance(needs, str) else needs
        return set(needs).union(*(before(n) for n in needs))

    for job, content in jobs.items():
        for step in content["steps"]:
            run = step.get("run", "")
            if "docker build" in run or "build.sh --no-push" in run or "docker push" in run:
                assert "version" in before(job), (name, job)
            if "docker push" in run:
                assert step["if"] == TAG, (name, job, step["if"])
                assert content["permissions"]["packages"] == "write", (name, job)
                published.add(job)
assert published == {"images"}, published
PY
}
