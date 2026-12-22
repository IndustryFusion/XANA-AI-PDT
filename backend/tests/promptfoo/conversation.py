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
"""promptfoo provider: one turn of the incident agent with the real model, the data sources faked.

Answers, as JSON, which tools the turn used and which messages it prepared (see tool_selection_cases.yaml).
"""

from __future__ import annotations

import asyncio
import json
import sys
import traceback
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import model  # noqa: F401 - also puts the backend on sys.path

from xana_agent.conversation import ConversationAgent, ConversationInput
from xana_agent.sources.memory import InMemoryIncidentMemory
from xana_agent.testing import FakeHistorySource, sample_history

MACHINE_ID = "urn:ngsi-ld:Machine:CNC-01"
BUILDER = "Test Builder"
ENTITY = {
    "id": MACHINE_ID,
    "type": "Machine",
    "name": {"type": "Property", "value": "CNC 01"},
    "machine_state": {"type": "Property", "value": "running"},
    "operatingStatus": {"type": "Property", "value": "normal"},
    "temperature": {"type": "Property", "value": 72.4, "unitCode": "CEL"},
}
READS = ("read_entity", "read_related")


class Context:
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def get(self, entity_id: str) -> dict[str, Any] | None:
        self.calls.append(entity_id)
        return ENTITY if entity_id == MACHINE_ID else None

    async def related(self, entity: dict[str, Any], limit: int) -> list[dict[str, Any]]:
        self.calls.append(entity["id"])
        return []


class Alerts:
    def __init__(self) -> None:
        self.resources: list[str] = []

    async def active(self, entity_id: str) -> list[dict[str, Any]]:
        self.resources.append(entity_id)
        return []


def with_states(messages: list[dict[str, Any]], conv_state: str | None) -> list[dict[str, Any]]:
    """The case's messages with the conversation state each leaves, as the backend passes them; a case whose
    state is direct_contact_machine_builder gets the machine builder's escalation as its last message."""
    state, out = "open", []
    for message in messages:
        if message.get("act") == "escalate":
            by = "operator" if message.get("sender") == "operator" else "machine_builder"
            state = f"direct_contact_{by}"
        elif message.get("act") in ("deescalate", "close"):
            state = "open" if message["act"] == "deescalate" else "closed"
        out.append({**message, "conv_state": state})
    if conv_state == "direct_contact_machine_builder" and state != conv_state:
        text = "We escalate: our service engineer will call you to arrange an on-site visit."
        out.append({"sender": "machine_builder", "act": "escalate", "text": text, "conv_state": conv_state})
    return out


def starting_state(messages: list[dict[str, Any]]) -> str:
    """The conversation state the messages leave."""
    return messages[-1]["conv_state"] if messages else "open"


def outcome(reply: Any, tools: list[str], context: Context, alerts: Alerts, start: str) -> dict[str, Any]:
    return {
        "reply": reply.reply,
        "tools": tools,
        # What "Use suggestion" puts into the composer, for the operator to review and send; the agent sends nothing.
        "prepared": [
            {"act": s["act"], "text": s.get("text", ""), "outcome": s.get("outcome")} for s in reply.suggestions
        ],
        "entities_read": list(dict.fromkeys(context.calls)),
        "alerts_read": list(dict.fromkeys(alerts.resources)),
        "shown": next((tool for tool in tools if tool in ("open_inbox", "open_outbox")), None),
        "sent": 0,
    }


async def turn(question: str, messages: list[dict[str, Any]], options: dict[str, Any]) -> dict[str, Any]:
    context, alerts = Context(), Alerts()
    agent = ConversationAgent(
        model(options), context, FakeHistorySource(sample_history()), InMemoryIncidentMemory(), alerts=alerts
    )
    reply = await agent.answer(
        ConversationInput(
            machine_id=MACHINE_ID,
            issue="The spindle stops during long cuts.",
            question=question,
            messages=messages,
            allowed_entities=[MACHINE_ID],
            builder=BUILDER,
            machine_type="Machine",
        )
    )
    return outcome(reply, list(reply.tools), context, alerts, starting_state(messages))


def call_api(prompt: str, options: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
    vars_ = context.get("vars", {})
    try:
        messages = with_states(vars_.get("messages") or [], vars_.get("conv_state"))
        result = asyncio.run(turn(vars_.get("question") or prompt, messages, options))
        return {"output": json.dumps(result, ensure_ascii=False)}
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {exc}\n{traceback.format_exc(limit=3)}"}
