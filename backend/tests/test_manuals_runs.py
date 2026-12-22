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
"""A run searches the manuals of its deployment's realm, through the read key, and its decision names them."""

from __future__ import annotations

import httpx
import pytest

from tests.manuals_support import READ_KEY, SETTINGS, FakeGateway, data_url
from tests.runs_support import HEADER, make_app, running, start, to_confirmation, until

pytestmark = pytest.mark.db
MANUAL = "Oil temperature too high: a clogged cooler or a worn pump. Wear of moving components shows first."
STEPS = ["observe", "retrieve_manuals", "hypothesize", "retrieve_evidence", "validate", "decide"]


@pytest.fixture
def url(fresh_database):
    return fresh_database


def app(url, gateway, realm):
    return make_app(url(), manuals_transport=httpx.MockTransport(gateway), keycloak_realm=realm, **SETTINGS)


async def test_a_manual_uploaded_in_one_realm_is_found_by_the_agent_there_and_not_in_another(url):
    gateway = FakeGateway()
    async with running(app(url, gateway, "plant-a")) as client:
        body = {"name": "press.pdf", "data_url": data_url(MANUAL)}
        answer = await client.post("/api/manuals", json=body, headers=HEADER)
        assert answer.status_code == 202
        run = await until(
            client, await to_confirmation(client, issue="Oil temperature too high"), "awaiting_confirmation"
        )
    rounds = [s for s in run["steps"] if s["node"] == "retrieve_manuals"]
    assert rounds and rounds[-1]["output"]["passages"][0]["document"] == "press.pdf"
    assert [s["node"] for s in run["steps"] if s["round"] == run["steps"][-1]["round"]][:6] == STEPS
    decision = [s for s in run["steps"] if s["node"] == "decide"][-1]["output"]
    assert decision["references"][0]["document"] == "press.pdf"

    async with running(app(url, gateway, "plant-b")) as client:
        other = await until(client, await start(client, issue="Oil temperature too high"))
    found = [s for s in other["steps"] if s["node"] == "retrieve_manuals"][0]["output"]
    assert (
        found["passages"] == [] and found["sources"][0]["detail"] == "No documents (RAG) are uploaded for this realm."
    )
    assert "retrieve_evidence" not in [s["node"] for s in other["steps"]]
    agent_calls = [c for c in gateway.calls if c[0] in ("list_docs_structured", "search_doc_structured")]
    assert {c[2] for c in agent_calls} == {READ_KEY}


async def test_without_a_gateway_a_run_has_no_retrieval_steps(url):
    async with running(make_app(url())) as client:
        run = await until(client, await start(client))
    assert [s["node"] for s in run["steps"]] == ["observe", "hypothesize", "validate", "decide"]


async def test_an_unreachable_gateway_does_not_hold_up_a_run(url):
    gateway = FakeGateway()
    gateway.down = True
    async with running(app(url, gateway, "plant-a")) as client:
        run = await until(client, await start(client))
    assert run["status"] == "awaiting_input"
    source = [s for s in run["steps"] if s["node"] == "retrieve_manuals"][0]["output"]["sources"][0]
    assert source["status"] == "unavailable"
