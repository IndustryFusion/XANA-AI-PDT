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
"""The promptfoo gate itself, without a model: a fake promptfoo writes the stats a suite would have."""

import json
import shlex
import sys

import pytest

from tests import test_promptfoo as gate

FAKE = """
import json, os, sys
out = sys.argv[sys.argv.index("-o") + 1]
stats = os.environ.get("FAKE_STATS")
if stats:
    json.dump({"results": {"stats": json.loads(stats), "config": sys.argv[sys.argv.index("-c") + 1]}}, open(out, "w"))
"""


@pytest.fixture
def fake_promptfoo(tmp_path, monkeypatch):
    script = tmp_path / "promptfoo.py"
    script.write_text(FAKE)
    monkeypatch.setenv("PROMPTFOO_BIN", f"{shlex.quote(sys.executable)} {shlex.quote(str(script))}")

    def stats(successes, failures=0, errors=0):
        monkeypatch.setenv("FAKE_STATS", json.dumps({"successes": successes, "failures": failures, "errors": errors}))

    return stats


def test_without_xana_promptfoo_the_suites_are_skipped():
    marks = {m.name: m for m in gate.test_the_suite_reaches_its_pass_rate.pytestmark}
    skip = marks["skipif"]
    assert skip.kwargs["reason"] == "XANA_PROMPTFOO is not set"
    assert gate.pytestmark[0].name == "model"


def test_every_suite_is_run(fake_promptfoo):
    fake_promptfoo(1)
    assert gate.SUITES == [
        "promptfooconfig.yaml",
        "promptfooconfig_prepare.yaml",
        "promptfooconfig_rag.yaml",
        "promptfooconfig_diagnosis.yaml",
    ]
    for config in gate.SUITES:
        assert (gate.BACKEND / config).exists()
        assert gate.verdict(config, gate.run_suite(config), 0.99) is None


def test_a_suite_below_the_default_rate_fails_with_the_count(fake_promptfoo, monkeypatch):
    monkeypatch.delenv("XANA_PROMPTFOO_RATE", raising=False)
    fake_promptfoo(37, failures=1)
    assert gate.rate() == 0.99
    failed = gate.verdict("promptfooconfig.yaml", gate.run_suite("promptfooconfig.yaml"), gate.rate())
    assert failed == "promptfooconfig.yaml: 37 of 38 passed, 99% required"


def test_the_rate_can_be_set(fake_promptfoo, monkeypatch):
    monkeypatch.setenv("XANA_PROMPTFOO_RATE", "0.9")
    fake_promptfoo(37, failures=1)
    assert gate.verdict("promptfooconfig.yaml", gate.run_suite("promptfooconfig.yaml"), gate.rate()) is None


def test_an_error_counts_as_a_failure(fake_promptfoo):
    fake_promptfoo(13, errors=1)
    failed = gate.verdict("promptfooconfig_diagnosis.yaml", gate.run_suite("promptfooconfig_diagnosis.yaml"), 0.99)
    assert failed == "promptfooconfig_diagnosis.yaml: 13 of 14 passed, 99% required"


def test_a_suite_that_wrote_no_result_fails(fake_promptfoo, monkeypatch):
    monkeypatch.delenv("FAKE_STATS", raising=False)
    assert gate.verdict("promptfooconfig_rag.yaml", gate.run_suite("promptfooconfig_rag.yaml"), 0.99) == (
        "promptfooconfig_rag.yaml: no result"
    )
