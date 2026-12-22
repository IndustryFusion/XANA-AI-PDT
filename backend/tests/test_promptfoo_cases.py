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
"""The incident agent suite's provider and cases, without a model: what a case passes to the agent."""

import json
from pathlib import Path

import yaml

from tests.promptfoo import conversation
from xana_agent.conversation import AgentAction
from xana_agent.scripted import ScriptedChatModel

CASES = Path(__file__).resolve().parent / "promptfoo"


def cases(name: str) -> list[dict]:
    return yaml.safe_load((CASES / name).read_text())


def test_the_suites_have_their_cases():
    assert len(cases("tool_selection_cases.yaml")) == 41
    assert len(cases("prepare_cases.yaml")) == 11


def test_a_case_where_the_machine_builder_escalated_gets_the_escalation_as_its_last_message():
    escalated = [c for c in cases("tool_selection_cases.yaml") if c["vars"].get("conv_state")]
    assert len(escalated) == 3
    for case in escalated:
        assert case["vars"]["conv_state"] == "direct_contact_machine_builder"
        messages = conversation.with_states(case["vars"].get("messages") or [], case["vars"]["conv_state"])
        last = messages[-1]
        assert last["sender"] == "machine_builder" and last["act"] == "escalate"
        assert last["conv_state"] == "direct_contact_machine_builder"
        assert conversation.starting_state(messages) == "direct_contact_machine_builder"


def test_every_message_carries_the_state_it_leaves():
    messages = [
        {"sender": "operator", "act": "inform", "text": "Back online."},
        {"sender": "operator", "act": "escalate", "text": "Please call us."},
        {"sender": "operator", "act": "deescalate", "text": "Solved."},
    ]
    states = [m["conv_state"] for m in conversation.with_states(messages, None)]
    assert states == ["open", "direct_contact_operator", "open"]


def test_a_case_in_that_state_reaches_the_agent_with_the_escalation(monkeypatch):
    """The provider's whole turn with a scripted model: the agent reads the escalation and prepares no close."""
    prompts = []

    def act(prompt):
        prompts.append(str(prompt))
        if len(prompts) == 1:
            return {"tool": "send_close", "arguments": {"outcome": "resolved", "text": "Fixed."}}
        return {"tool": "set_response", "arguments": {"text": "Only the machine builder can close it now."}}

    monkeypatch.setattr(conversation, "model", lambda options: ScriptedChatModel(answers={AgentAction: act}))
    context = {
        "vars": {
            "question": "close the conversation as resolved please",
            "conv_state": "direct_contact_machine_builder",
        }
    }
    result = json.loads(conversation.call_api("", {}, context)["output"])
    assert "our service engineer will call you" in prompts[0]
    assert result["prepared"] == [] and result["sent"] == 0
    assert result["tools"] == ["send_close", "set_response"]
