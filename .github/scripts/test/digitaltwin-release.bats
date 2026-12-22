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
# A XANA version tag names a DigitalTwin release that exists, before an image is
# built or published. A local bare repository stands in for DigitalTwin's.

bats_require_minimum_version 1.5.0

ROOT="${BATS_TEST_DIRNAME}/../../.."

setup() {
    TREE="${BATS_TEST_TMPDIR}/tree"
    mkdir -p "${TREE}/.github/scripts" "${TREE}/docs"
    cp "${ROOT}/.github/scripts/digitaltwin-release.sh" "${TREE}/.github/scripts/"
    CHECK="${TREE}/.github/scripts/digitaltwin-release.sh"
    FILE="${TREE}/docs/digitaltwin-release"

    export DIGITALTWIN_URL="${BATS_TEST_TMPDIR}/digitaltwin.git"
    git init -q --bare "${DIGITALTWIN_URL}"
    WORK="${BATS_TEST_TMPDIR}/digitaltwin"
    git init -q "${WORK}"
    git -C "${WORK}" -c user.name=test -c user.email=test@example.org -c commit.gpgsign=false \
        commit -q --allow-empty -m first
}

# digitaltwin_tags <tag>...: DigitalTwin's repository has these tags
digitaltwin_tags() {
    for t in "$@"; do git -C "${WORK}" tag "${t}"; done
    git -C "${WORK}" push -q "${DIGITALTWIN_URL}" --tags
}

@test "the repository's own file names one release tag" {
    [[ "$(<"${ROOT}/docs/digitaltwin-release")" =~ ^v[0-9]+(\.[0-9]+)*$ ]]
}

@test "a release, when DigitalTwin has that release" {
    digitaltwin_tags v0.9.0 v1.0.0-rc1 v1.0.0
    printf ' v1.0.0 \n\n' > "${FILE}"
    run -0 "${CHECK}" v1.0.0
    [ "${output}" = "v1.0.0 needs DigitalTwin v1.0.0: ${DIGITALTWIN_URL} has it" ]
    run -0 "${CHECK}" v1.0.0-rc2
}

@test "a candidate, when DigitalTwin has only a candidate of the release" {
    digitaltwin_tags v0.9.0 v1.0.0-rc1 v1.0.0-rc2
    echo v1.0.0 > "${FILE}"
    run -0 "${CHECK}" v1.0.0-rc1
    [ "${output}" = "v1.0.0-rc1 needs DigitalTwin v1.0.0: ${DIGITALTWIN_URL} has its candidates v1.0.0-rc1 v1.0.0-rc2" ]
}

@test "a release, when DigitalTwin has only a candidate, fails" {
    digitaltwin_tags v1.0.0-rc1
    echo v1.0.0 > "${FILE}"
    run -1 "${CHECK}" v1.0.0
    [ "${output}" = "::error::docs/digitaltwin-release names DigitalTwin v1.0.0, and ${DIGITALTWIN_URL} has no such release (only the candidates v1.0.0-rc1): release DigitalTwin v1.0.0 before XANA v1.0.0" ]
}

@test "DigitalTwin without the release or a candidate of it fails" {
    digitaltwin_tags v0.9.0 v1.0.1 v1.0.0-beta v1.0.0.1 xv1.0.0
    echo v1.0.0 > "${FILE}"
    run -1 "${CHECK}" v1.0.0
    [ "${output}" = "::error::docs/digitaltwin-release names DigitalTwin v1.0.0, and ${DIGITALTWIN_URL} has no such release: release DigitalTwin v1.0.0 before XANA v1.0.0" ]
    run -1 "${CHECK}" v1.0.0-rc1
    [ "${output}" = "::error::docs/digitaltwin-release names DigitalTwin v1.0.0, and ${DIGITALTWIN_URL} has neither that release nor a candidate v1.0.0-rc<number>" ]
}

@test "a DigitalTwin repository that can't be read fails" {
    echo v1.0.0 > "${FILE}"
    DIGITALTWIN_URL="${BATS_TEST_TMPDIR}/nothing.git" run -1 "${CHECK}" v1.0.0
    [[ "${output}" == *"::error::the tags of ${BATS_TEST_TMPDIR}/nothing.git can't be read" ]]
}

@test "no file fails" {
    digitaltwin_tags v1.0.0
    run -1 "${CHECK}" v1.0.0
    [ "${output}" = "::error::docs/digitaltwin-release is missing: it names the DigitalTwin release XANA needs, such as v1.0.0" ]
}

@test "an empty file fails" {
    digitaltwin_tags v1.0.0
    printf ' \n\t\n' > "${FILE}"
    run -1 "${CHECK}" v1.0.0
    [ "${output}" = "::error::docs/digitaltwin-release is empty: it names the DigitalTwin release XANA needs, such as v1.0.0" ]
    : > "${FILE}"
    run -1 "${CHECK}" v1.0.0
    [[ "${output}" == *"is empty"* ]]
}

@test "what is not one release tag fails and is shown" {
    digitaltwin_tags v1.0.0 v1.0.0-rc1 1.0.0
    for content in v1.0.0-rc1 1.0.0 V1.0.0 v1.0. v1.0.0.x 'v1.0.0 v1.0.0'; do
        echo "${content}" > "${FILE}"
        run -1 "${CHECK}" v1.0.0
        [ "${output}" = "::error::docs/digitaltwin-release has '${content}', not one release tag v<number>(.<number>)* such as v1.0.0" ]
    done
    printf 'v1.0.0\nv1.0.1\n' > "${FILE}"
    run -1 "${CHECK}" v1.0.0
    [ "${output}" = "::error::docs/digitaltwin-release has 'v1.0.0\nv1.0.1', not one release tag v<number>(.<number>)* such as v1.0.0" ]
}

@test "a wrong XANA tag is refused" {
    echo v1.0.0 > "${FILE}"
    run -2 "${CHECK}" 1.0.0
    run -2 "${CHECK}" v1.0.0x
    run -2 "${CHECK}"
}
