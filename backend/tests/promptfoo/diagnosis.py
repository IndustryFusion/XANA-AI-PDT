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
"""promptfoo provider: the agent's judgments with the real model, on fixed evidence.

vars.kind = "validate": the judge of validate on the case's hypotheses and evidence sections; answers each
hypothesis's verdict and confidence as the model gave them (before the caps the step applies), the confidence
after the caps, and the cited evidence.
vars.kind = "select": the choice of documents for a machine and issue; answers the chosen names with their
criterion and reason.
"""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import model

from xana_agent.schemas import DocumentSelection, ValidatedHypothesisList
from xana_agent.steps import Deps, ask
from xana_agent.steps.validate import capped


def _deps(options: dict[str, Any]) -> Deps:
    return Deps(model(options), None, None, None, llm_timeout_s=180, history_window=timedelta(hours=24))


async def judge(vars_: dict[str, Any], options: dict[str, Any]) -> dict[str, Any]:
    sections = {k: vars_.get(k, []) for k in ("baseline", "results", "limits", "signals", "missing", "clarifications")}
    answer = await ask(
        _deps(options), "validate", ValidatedHypothesisList, "validate",
        machine=vars_.get("machine", {}), issue=vars_["issue"], hypotheses=vars_["hypotheses"],
        manuals=vars_.get("manuals") or None, **sections,
    )  # fmt: skip
    # As the step counts it: a check result that holds an error is no evidence.
    readable = [r for r in vars_.get("results") or [] if not (isinstance(r, dict) and r.get("error"))]
    any_evidence = bool(readable) or any(vars_.get(k) for k in ("baseline", "limits", "manuals"))
    by_id = {}
    for v in answer.hypotheses:
        by_id[v.id] = {
            "verdict": v.verdict,
            "confidence": v.confidence,
            "capped": capped(v.verdict, v.confidence, any_evidence),
            "evidence": v.evidence,
            "validation": v.validation,
        }
    return {"hypotheses": by_id}


async def select(vars_: dict[str, Any], options: dict[str, Any]) -> dict[str, Any]:
    answer = await ask(
        _deps(options), "retrieve_manuals", DocumentSelection, "select_documents",
        machine=vars_["machine"], issue=vars_["issue"], documents=vars_["documents"],
    )  # fmt: skip
    chosen = [{"name": d.name, "criterion": d.criterion, "reason": d.reason} for d in answer.documents]
    return {"chosen": [d["name"] for d in chosen], "selection": chosen}


def call_api(prompt: str, options: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
    vars_ = context.get("vars", {})
    try:
        run = judge if vars_.get("kind") == "validate" else select
        return {"output": json.dumps(asyncio.run(run(vars_, options)), ensure_ascii=False)}
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {exc}"}
