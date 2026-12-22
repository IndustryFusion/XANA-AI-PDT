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
"""The promptfoo suites against the real language model, as a gate: each must reach its pass rate.

Runs only with XANA_PROMPTFOO=1, a reachable model (the configs name gemma4 on Ollama; OLLAMA_URL) and promptfoo
(PROMPTFOO_BIN, default `npx promptfoo`). XANA_PROMPTFOO_RATE sets the pass rate, 0.99 by default.
"""

import json
import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

pytestmark = [pytest.mark.model]
BACKEND = Path(__file__).resolve().parents[1]
SUITES = [
    "promptfooconfig.yaml",
    "promptfooconfig_prepare.yaml",
    "promptfooconfig_rag.yaml",
    "promptfooconfig_diagnosis.yaml",
]


def rate() -> float:
    return float(os.environ.get("XANA_PROMPTFOO_RATE", "0.99"))


def run_suite(config: str) -> dict:
    """Runs one suite with the tester's promptfoo and returns its stats."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "result.json"
        command = [
            *shlex.split(os.environ.get("PROMPTFOO_BIN", "npx promptfoo")),
            "eval",
            "-c",
            config,
            "--no-cache",
            "-o",
            str(out),
        ]
        env = os.environ | {"PROMPTFOO_PYTHON": sys.executable, "PROMPTFOO_DISABLE_TELEMETRY": "1"}
        subprocess.run(command, cwd=BACKEND, env=env, timeout=3600, check=False)  # noqa: S603 - the tester's own promptfoo
        if not out.exists():
            return {"successes": 0, "failures": 0, "errors": 0}
        return json.loads(out.read_text())["results"]["stats"]


def verdict(config: str, stats: dict, required: float) -> str | None:
    """None when the suite reaches the rate; else what failed, with the count. An error counts as a failure."""
    total = stats.get("successes", 0) + stats.get("failures", 0) + stats.get("errors", 0)
    if not total:
        return f"{config}: no result"
    if stats["successes"] / total >= required:
        return None
    return f"{config}: {stats['successes']} of {total} passed, {required:.0%} required"


@pytest.mark.skipif(not os.environ.get("XANA_PROMPTFOO"), reason="XANA_PROMPTFOO is not set")
@pytest.mark.parametrize("config", SUITES)
def test_the_suite_reaches_its_pass_rate(config):
    failed = verdict(config, run_suite(config), rate())
    assert failed is None, failed
