#!/usr/bin/env python3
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
"""The version of XANA in this repository, and the version tag that must name it.

  release_version.py show              every place that has the version, with it
  release_version.py set <tag>         writes it to every place
  release_version.py check [<tag>]     exit 1 when the places differ, or differ from the tag

A tag is v<major>.<minor>.<patch>, or that with -rc<number> for a candidate.
Before a release: `set` it, commit, then tag that commit. deployment.yml and
rag-tool.yml run `check` before they build or publish anything.
Exits 2 on a wrong tag, or a place whose version isn't found.
"""

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
TAG = re.compile(r"v\d+\.\d+\.\d+(-rc\d+)?")

PYPROJECT = r'^(version = ")([^"]+)'
# file, pattern (before the version, the version), how often, whether it has the v
PLACES = [
    ("frontend/package.json", r'^(  "version": ")([^"]+)', 1, False),
    ("frontend/package-lock.json", r'("name": "xana-ai-pdt-frontend",\n\s+"version": ")([^"]+)', 2, False),
    ("backend/pyproject.toml", PYPROJECT, 1, False),
    ("backend/agent/pyproject.toml", PYPROJECT, 1, False),
    ("backend/app/main.py", r'(FastAPI\([^)]*?version=")([^"]+)', 1, False),
    ("rag-tool-microservice/ingestion-service/pyproject.toml", PYPROJECT, 1, False),
    ("rag-tool-microservice/retrieval-service/pyproject.toml", PYPROJECT, 1, False),
    ("rag-tool-microservice/mcp/pyproject.toml", PYPROJECT, 1, False),
    ("rag-tool-microservice/ingestion-service/src/api.py", r'^(    version=")([^"]+)', 1, False),  # the FastAPI app
    ("rag-tool-microservice/retrieval-service/src/api.py", r'^(    version=")([^"]+)', 1, False),  # the FastAPI app
    ("helm/charts/xana-pdt/Chart.yaml", r'^((?:version|appVersion): "?)([^"\s]+)', 2, False),
    ("helm/charts/rag-tool/Chart.yaml", r'^((?:version|appVersion): "?)([^"\s]+)', 2, False),
    ("helm/environment/production.yaml", r'^(imageTag: "?)([^"\s]+)', 1, True),
]


class VersionError(Exception):
    pass


def versions(root):
    """[(file, its version as a tag)], one entry for each time a file has it"""
    found = []
    for name, pattern, count, has_v in PLACES:
        matches = re.findall(pattern, (root / name).read_text(encoding="utf-8"), re.MULTILINE)
        if len(matches) != count:
            raise VersionError(f"{name}: {len(matches)} versions found, expected {count}")
        found += [(name, version if has_v else "v" + version) for _, version in matches]
    return found


def check_tag(tag):
    if not TAG.fullmatch(tag):
        raise VersionError(f"{tag} is no version: v<major>.<minor>.<patch>, or that with -rc<number>")


def write(root, tag):
    check_tag(tag)
    versions(root)  # every place is found before the first is written
    for name, pattern, _, has_v in PLACES:
        path = root / name
        version = tag if has_v else tag[1:]
        text = re.sub(pattern, rf"\g<1>{version}", path.read_text(encoding="utf-8"), flags=re.MULTILINE)
        path.write_text(text, encoding="utf-8")


def problems(root, tag=None):
    if tag is not None:
        check_tag(tag)
    found = versions(root)
    wanted = found[0][1] if tag is None else tag
    return list(dict.fromkeys(f"{name} has {version}, not {wanted}" for name, version in found if version != wanted))


def main(args, root=ROOT):
    try:
        if args == ["show"]:
            for name, version in versions(root):
                print(f"{version}\t{name}")
        elif len(args) == 2 and args[0] == "set":
            write(root, args[1])
        elif args and args[0] == "check" and len(args) <= 2:
            wrong = problems(root, *args[1:])
            for problem in wrong:
                print(f"::error::{problem}")
            if wrong:
                return 1
            print(f"every place has {versions(root)[0][1]}")
        else:
            print(__doc__, file=sys.stderr)
            return 2
    except (VersionError, OSError) as error:
        print(f"::error::{error}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
