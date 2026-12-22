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
"""promptfoo provider: the queries the agent plans from an issue before its hypotheses (retrieve_manuals).

Answers, as JSON: the queries, their count, the identifiers (error and alarm codes) of the issue, and whether
each appears verbatim in a query, as the planning prompt demands.
"""

from __future__ import annotations

import asyncio
import json
import re
import sys
from datetime import timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import model

from xana_agent.steps import Deps
from xana_agent.steps.retrieve import MAX_CONTEXT_QUERIES, _queries

CODE = re.compile(r"\b[A-Z]\d{2,6}\b|\b[A-Z]{1,3}-\d{2,6}\b", re.IGNORECASE)


async def plan(issue: str, machine: str, options: dict[str, Any]) -> list[str]:
    deps = Deps(model(options), None, None, None, llm_timeout_s=120, history_window=timedelta(hours=24))
    facts = {"id": "urn:ngsi-ld:Machine:test", "type": "Machine", "name": machine, "attributes": {}}
    return await _queries(
        deps, "retrieve_manuals", "manual_queries", MAX_CONTEXT_QUERIES, [issue], machine=facts, issue=issue
    )


def call_api(prompt: str, options: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
    vars_ = context.get("vars", {})
    issue = vars_.get("issue") or prompt
    try:
        queries = asyncio.run(plan(issue, vars_.get("machine_summary", ""), options))
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {exc}"}
    codes = [m.group() for m in CODE.finditer(issue)]
    covered = {code: any(code.lower() in q.lower() for q in queries) for code in codes}
    return {"output": json.dumps({
        "queries": queries,
        "query_count": len(queries),
        "codes_in_issue": codes,
        "codes_covered": covered,
        "all_codes_covered": all(covered.values()) if covered else True,
    }, ensure_ascii=False)}  # fmt: skip
