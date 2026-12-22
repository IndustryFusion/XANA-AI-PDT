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
"""Validation as a critical judge: baseline, planned checks with their rationale, the semantic model's limits, and
fixed scoring rules whose caps hold whatever the model answers."""

import pytest

from xana_agent import InMemoryIncidentMemory, RoundInput, StepEvent, Workflow
from xana_agent.schemas import ValidatedHypothesisList, ValidationPlan
from xana_agent.steps.validate import capped
from xana_agent.testing import (
    MACHINE_ID,
    FakeContextSource,
    FakeHistorySource,
    StepScript,
    sample_entities,
    sample_history,
    section,
)

ISSUE = "Oil temperature keeps rising during long press cycles."


class Limits:
    """A semantic model with a range for every temperature and nothing else."""

    def __init__(self, fail=False):
        self.asked, self.fail = [], fail

    async def hints(self, entity_type, attribute):
        self.asked.append((entity_type, attribute))
        if self.fail:
            raise ConnectionError("fuseki down")
        if "emperature" in attribute or attribute == "value":
            return {"hint_type": "range", "values": [], "minimum": 10, "maximum": 60}
        return {"hint_type": "datatype", "values": [], "minimum": None, "maximum": None}


async def run(model, history=None, limits=None, context=None):
    context = context or FakeContextSource(sample_entities())
    history = history or FakeHistorySource(sample_history())
    wf = Workflow(model, context, history, InMemoryIncidentMemory(), limits=limits)
    events = [e async for e in wf.analyse(RoundInput(machine_id=MACHINE_ID, issue=ISSUE))]
    return {e.node: e for e in events if isinstance(e, StepEvent)}, events[-1]


def judge(model, answer, prompts=None):
    def answering(prompt):
        if prompts is not None:
            prompts.append(prompt)
        return answer(prompt) if callable(answer) else answer

    model.answers[ValidatedHypothesisList] = answering


def verdicts(*rows):
    return lambda prompt: {"hypotheses": [
        {"id": h["id"], "verdict": v, "confidence": c, "validation": "v", "evidence": ["oil 63 °C at 10:05"]}
        for h, (v, c) in zip(section(prompt, "hypotheses"), rows, strict=False)
    ]}  # fmt: skip


@pytest.mark.parametrize(
    "verdict,confidence,evidence,expected",
    [
        ("confirmed", 0.99, True, 0.9),
        ("plausible", 0.9, True, 0.75),
        ("inconclusive", 0.8, True, 0.5),
        ("refuted", 0.6, True, 0.1),
        ("confirmed", 0.9, False, 0.3),
        ("plausible", 0.4, True, 0.4),
    ],
)
def test_the_caps_of_the_scoring_rules(verdict, confidence, evidence, expected):
    assert capped(verdict, confidence, evidence) == expected


async def test_a_model_above_its_verdicts_cap_is_held_to_it_and_a_weak_hypothesis_is_dropped():
    model = StepScript().model()
    judge(model, verdicts(("confirmed", 0.99), ("plausible", 0.95), ("refuted", 0.5)))
    by_node, _ = await run(model)
    validated = by_node["validate"].output["hypotheses"]
    assert [(h["verdict"], h["confidence"]) for h in validated] == [("confirmed", 0.9), ("plausible", 0.75)]
    assert validated[0]["capped_from"] == 0.99
    [dropped] = by_node["validate"].output["dropped"]
    assert (dropped["verdict"], dropped["confidence"]) == ("refuted", 0.1)


async def test_without_any_evidence_no_hypothesis_rises_above_030():
    model = StepScript().model()
    judge(model, verdicts(("confirmed", 0.9), ("plausible", 0.7)))
    by_node, outcome = await run(
        model,
        history=FakeHistorySource(sample_history(), fail=True),
        context=FakeContextSource(sample_entities(), fail=True),
    )
    assert max(h["confidence"] for h in by_node["validate"].output["hypotheses"]) == 0.3
    assert outcome.kind == "awaiting_input"


async def test_the_judge_sees_the_baseline_the_rationale_the_limits_and_the_rules():
    prompts = []
    model = StepScript().model()
    original = model.answers[ValidationPlan]
    model.answers[ValidationPlan] = lambda prompt: {
        **original(prompt),
        "queries": [{**q, "rationale": "rising oil confirms, flat refutes"} for q in original(prompt)["queries"]],
    }
    judge(model, verdicts(("plausible", 0.7)), prompts)
    limits = Limits()
    by_node, _ = await run(model, limits=limits)
    prompt = prompts[0]
    text = str(prompt[1].content)
    assert (
        "confidence at most 0.10, verdict refuted" in text
        and "Absence of contradicting evidence is NOT evidence" in text
    )
    baseline = section(prompt, "baseline")
    assert baseline and all(b["buckets"] for b in baseline)
    assert by_node["validate"].input["baseline"] == len(baseline)
    assert {r["rationale"] for r in section(prompt, "results") if r["kind"] == "history"} == {
        "rising oil confirms, flat refutes"
    }
    found = section(prompt, "limits")
    assert found and all(f["minimum"] == 10 and f["maximum"] == 60 for f in found)
    assert limits.asked  # asked per observed type and attribute
    assert section(prompt, "signals")


async def test_the_judges_cited_data_replaces_the_proposed_evidence():
    model = StepScript().model()
    judge(model, verdicts(("plausible", 0.7)))
    by_node, _ = await run(model)
    lead = by_node["validate"].output["hypotheses"][0]
    assert lead["evidence"] == ["oil 63 °C at 10:05"]
    assert lead["proposed_evidence"] == by_node["hypothesize"].output["hypotheses"][0]["evidence"]


async def test_an_unreachable_semantic_model_leaves_the_limits_empty():
    prompts = []
    model = StepScript().model()
    judge(model, verdicts(("plausible", 0.7)), prompts)
    await run(model, limits=Limits(fail=True))
    assert section(prompts[0], "limits") == []


async def test_the_plan_is_told_what_was_collected_already():
    prompts = []
    model = StepScript().model()
    original = model.answers[ValidationPlan]

    def planning(prompt):
        prompts.append(prompt)
        return original(prompt)

    model.answers[ValidationPlan] = planning
    await run(model)
    collected = section(prompts[0], "collected")
    assert collected and all(" " in c for c in collected)
    assert "2 queries and 1 lookup per hypothesis" in str(prompts[0][1].content)


async def test_a_baseline_that_cannot_be_read_is_named_and_the_round_goes_on():
    class NoMetrics(FakeHistorySource):
        async def metrics(self, entity_id, attribute, window, bucket):
            raise ConnectionError("timescale down")

    prompts = []
    model = StepScript().model()
    judge(model, verdicts(("plausible", 0.7)), prompts)
    by_node, outcome = await run(model, history=NoMetrics(sample_history()))
    assert (
        next(s for s in by_node["observe"].output["sources"] if s["source"] == "Time-series database")["status"] == "ok"
    )
    missing = section(prompts[0], "missing")
    assert any(m.startswith("baseline of urn:ngsi-ld:Sensor:press-01-oil-temperature value:") for m in missing)
    assert section(prompts[0], "baseline") == [] and by_node["validate"].input["baseline"] == 0
    assert outcome.kind in ("awaiting_input", "awaiting_confirmation")


async def test_a_hypothesis_the_judge_cites_nothing_for_has_no_evidence():
    model = StepScript().model()
    judge(model, lambda prompt: {"hypotheses": [
        {"id": h["id"], "verdict": "plausible", "confidence": 0.6, "validation": "v", "evidence": []}
        for h in section(prompt, "hypotheses")
    ]})  # fmt: skip
    by_node, _ = await run(model)
    lead = by_node["validate"].output["hypotheses"][0]
    assert lead["evidence"] == []
    assert lead["proposed_evidence"] == by_node["hypothesize"].output["hypotheses"][0]["evidence"] != []


async def test_a_hypothesis_the_judge_leaves_out_is_inconclusive_and_not_assessed():
    model = StepScript().model()
    # The scripted hypotheses are proposed with 0.7, 0.5 and 0.3; the judge answers for all but the first.
    judge(model, lambda prompt: {"hypotheses": [
        {"id": h["id"], "verdict": "plausible", "confidence": 0.4, "validation": "v", "evidence": ["e"]}
        for h in section(prompt, "hypotheses")[1:]
    ]})  # fmt: skip
    by_node, _ = await run(model)
    proposed = by_node["hypothesize"].output["hypotheses"][0]
    assert proposed["confidence"] == pytest.approx(0.7)
    left_out = next(h for h in by_node["validate"].output["hypotheses"] if h["id"] == proposed["id"])
    assert (left_out["verdict"], left_out["confidence"]) == ("inconclusive", 0.5)
    assert left_out["validation"].startswith("Not assessed")


async def test_the_030_cap_holds_only_for_a_round_without_evidence():
    """Intended: an inconclusive 0.45 stays below its cap of 0.50 once the round collected anything."""
    model = StepScript().model()
    judge(model, verdicts(("inconclusive", 0.45)))
    by_node, _ = await run(model)
    assert by_node["validate"].input["baseline"] > 0
    lead = next(h for h in by_node["validate"].output["hypotheses"] if h["id"] == "h1-1")
    assert (lead["verdict"], lead["confidence"]) == ("inconclusive", 0.45) and "capped_from" not in lead

    model = StepScript().model()
    judge(model, verdicts(("inconclusive", 0.45)))
    by_node, _ = await run(
        model,
        history=FakeHistorySource(sample_history(), fail=True),
        context=FakeContextSource(sample_entities(), fail=True),
    )
    lead = next(h for h in by_node["validate"].output["hypotheses"] if h["id"] == "h1-1")
    assert (lead["confidence"], lead["capped_from"]) == (0.3, 0.45)
