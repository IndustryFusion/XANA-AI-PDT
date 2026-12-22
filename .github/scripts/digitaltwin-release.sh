#!/usr/bin/env bash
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
# Usage: digitaltwin-release.sh <tag>
#
# docs/digitaltwin-release names the DigitalTwin release this state of XANA
# needs: the whole file, without surrounding whitespace, is one release tag
# v<number>(.<number>)*. DigitalTwin's project manual pairs each DigitalTwin
# release with the newest XANA release whose file names a DigitalTwin release
# not newer than it. DigitalTwin is released first.
#
# For the XANA tag <tag> this checks that the file is there, that it holds one
# release tag, and that DigitalTwin's repository (DIGITALTWIN_URL, default
# https://github.com/IndustryFusion/DigitalTwin.git) has it: for a release
# (v<number>(.<number>)*) the DigitalTwin release itself; for a candidate (a tag
# with a suffix, such as v1.0.0-rc1) the DigitalTwin release or one of its
# candidates, <release>-rc<number>. deployment.yml and rag-tool.yml run it on
# version tags before they build or publish anything.
#
# Exits 1 when the check fails, naming what is wrong, and 2 on a wrong <tag>.
set -euo pipefail

DIGITALTWIN_URL="${DIGITALTWIN_URL:-https://github.com/IndustryFusion/DigitalTwin.git}"
FILE=docs/digitaltwin-release
RELEASE_RE='^v[0-9]+(\.[0-9]+)*$'

fail() {
    echo "::error::$*"
    exit 1
}

if [ "$#" -ne 1 ] || [[ ! "$1" =~ ^v[0-9]+(\.[0-9]+)*($|-) ]]; then
    echo "usage: $0 <tag>, a tag v<number>(.<number>)* with an optional suffix such as -rc1" >&2
    exit 2
fi
tag="$1"

cd "$(dirname "$0")/../.."
[ -f "${FILE}" ] || fail "${FILE} is missing: it names the DigitalTwin release XANA needs, such as v1.0.0"
content="$(<"${FILE}")"
# without the whitespace around it
content="${content#"${content%%[![:space:]]*}"}"
content="${content%"${content##*[![:space:]]}"}"
[ -n "${content}" ] || fail "${FILE} is empty: it names the DigitalTwin release XANA needs, such as v1.0.0"
[[ "${content}" =~ ${RELEASE_RE} ]] \
    || fail "${FILE} has '${content//$'\n'/\\n}', not one release tag v<number>(.<number>)* such as v1.0.0"
release="${content}"

tags="$(git ls-remote --tags --refs "${DIGITALTWIN_URL}")" \
    || fail "the tags of ${DIGITALTWIN_URL} can't be read"
tags="$(sed -n 's|^[0-9a-f]*[[:space:]]refs/tags/||p' <<<"${tags}")"
candidates="$(grep -E "^${release//./\\.}-rc[0-9]+$" <<<"${tags}" | sort -V | tr '\n' ' ' || true)"

if grep -qxF "${release}" <<<"${tags}"; then
    echo "${tag} needs DigitalTwin ${release}: ${DIGITALTWIN_URL} has it"
elif [[ "${tag}" =~ ${RELEASE_RE} ]]; then
    fail "${FILE} names DigitalTwin ${release}, and ${DIGITALTWIN_URL} has no such release${candidates:+ (only the candidates ${candidates% })}: release DigitalTwin ${release} before XANA ${tag}"
elif [ -n "${candidates}" ]; then
    echo "${tag} needs DigitalTwin ${release}: ${DIGITALTWIN_URL} has its candidates ${candidates% }"
else
    fail "${FILE} names DigitalTwin ${release}, and ${DIGITALTWIN_URL} has neither that release nor a candidate ${release}-rc<number>"
fi
