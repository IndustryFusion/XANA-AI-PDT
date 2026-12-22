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
"""Every call a triggered run makes by itself carries the service identity's token, never an operator's: its rounds,
and the incident agent's review of what the machine builder sends. What an operator asks for through `/api` on such a
run, such as its escalation, carries that operator's token."""

from __future__ import annotations

from datetime import UTC, datetime

import httpx
import pytest

from app.auth import KeycloakSession, acting_as
from app.main import AgentDeps, create_app
from app.runs.machines import MachineResolver
from app.runs.model import OPERATOR, RunState
from tests.conftest import CLOSED_HTTP, make_settings
from tests.dataspace_support import FACTORY, GATEWAY, KEY, KEYCLOAK
from tests.runs_support import HEADER, MACHINE, broker, clarify, eventually, running, until
from tests.session_support import URL, Realm
from tests.space_support import REGISTRY, Space, connect
from tests.test_conversation import ReviewScript
from tests.test_operator_runs import TokenContext, readers, sign_in, use
from xana_agent.testing import FakeHistorySource, sample_history

pytestmark = pytest.mark.db

SERVICE = "service-token"


@pytest.fixture
def url(fresh_database):
    return fresh_database()


class ServiceContext(TokenContext):
    """The context broker as the service identity reaches it: records `service` for each read with its token."""

    def _check(self, method, entity_id):
        token = self._token()
        self.seen.append((entity_id, "service" if token == SERVICE else token))


def make_app(url: str, script: ReviewScript, space: Space):
    settings = make_settings(
        postgres_memory_url=url,
        keycloak_url=URL,
        keycloak_client_id="scorpio",
        llm_provider="scripted",
        gateway_url=GATEWAY,
        gateway_keycloak_url=KEYCLOAK,
        gateway_client_id=FACTORY,
        settings_encryption_key=KEY,
        ifric_url=REGISTRY,
        data_sharing_policy="minimal",
    )
    sessions = KeycloakSession(settings, transport=httpx.MockTransport(Realm()))
    operators = TokenContext(sessions.token)
    service = ServiceContext(lambda: SERVICE)
    agent = AgentDeps(
        llm=script.model(),
        context=operators,
        history=FakeHistorySource(sample_history()),
        machines=MachineResolver(CLOSED_HTTP, transport=broker(down=True)),
        triggered_context=service,
    )
    app = create_app(settings, agent=agent, session=sessions, gateway_transport=space.transport())
    app.state.script, app.state.context = script, operators
    return app, operators, service


def reviewed(app, run_id, message_id) -> bool:
    steps = app.state.runs.record(run_id).state.steps
    return any(st["output"].get("reviewed_for") == message_id for st in steps if st["node"] == "message")


async def test_a_triggered_runs_review_carries_the_service_identity_and_its_escalation_the_operators(url):
    read = {"tool": "read_entity", "arguments": {"entity_id": MACHINE}}
    done = {"tool": "set_response", "arguments": {"text": "Noted."}}
    script = ReviewScript([read, done])
    space = Space()
    app, operators, service = make_app(url, script, space)
    async with running(app) as client:
        client.headers.update(HEADER)
        use(client, await sign_in(client, "alice"))
        await connect(client)
        run_id = await app.state.runs.start_triggered(MACHINE, "Oil too hot", "alert")
        await until(client, run_id, "awaiting_input")
        await clarify(client, run_id)
        await until(client, run_id, "awaiting_confirmation")
        assert readers(service) == {"service"} and readers(operators) == set()

        # Alice escalates through /api: her request, so her token.
        assert (await client.post(f"/api/agent/escalate/{run_id}")).status_code == 200
        assert readers(operators) == {"alice"}
        conversation = space.sent[0]["conversation_id"]

        # The machine builder asks; the inbox, with nobody's request, has the agent review it.
        before, seen = len(operators.seen), len(service.seen)
        first = space.deliver("request", conversation, capability="twin:adjacents", payload={"text": "More"})
        await app.state.inbox.poll_once()
        await eventually(lambda: reviewed(app, run_id, first))
        assert service.seen[seen:] and readers(service, seen) == {"service"}
        assert len(operators.seen) == before


async def test_a_question_an_operator_asks_about_a_triggered_run_carries_their_token(url):
    read = {"tool": "read_entity", "arguments": {"entity_id": MACHINE}}
    done = {"tool": "set_response", "arguments": {"text": "Noted."}}
    script = ReviewScript([read, done])
    space = Space()
    app, operators, service = make_app(url, script, space)
    async with running(app) as client:
        client.headers.update(HEADER)
        bob = await sign_in(client, "bob")
        # Connecting the dataspace and escalating need the write role, which bob, a reader, doesn't have.
        admin = await sign_in(client, "alice")
        use(client, admin)
        await connect(client)
        run_id = await app.state.runs.start_triggered(MACHINE, "Oil too hot", "alert")
        await until(client, run_id, "awaiting_input")
        await clarify(client, run_id)
        await until(client, run_id, "awaiting_confirmation")
        assert (await client.post(f"/api/agent/escalate/{run_id}")).status_code == 200
        use(client, bob)
        seen = len(service.seen), len(operators.seen)
        answer = await client.post(f"/api/agent/ask/{run_id}", json={"message": "What now?"})
        assert answer.status_code == 200, answer.text
        assert readers(operators, seen[1]) == {"bob"} and len(service.seen) == seen[0]


def test_the_incident_agent_reads_with_the_service_identity_unless_an_operator_asks():
    app = create_app(make_settings(keycloak_url=URL, llm_provider="scripted"))
    agent_for = app.state.runs.desk._agent
    for source in ("alert", OPERATOR):
        assert agent_for(_state(source))._ontology._token == app.state.service_identity.token
    with acting_as(object()):  # an operator's request: what they ask carries their token, whatever the run
        for source in ("alert", OPERATOR):
            assert agent_for(_state(source))._ontology._token == app.state.session.token


def _state(source: str) -> RunState:
    now = datetime.now(UTC)
    return RunState(run_id="r", machine_id=MACHINE, issue="x", status="running", started_at=now, updated_at=now,
                    source=source)  # fmt: skip


async def test_the_review_of_a_run_an_operator_started_can_read_too(url):
    """Nobody asks for the review, so it reads as the service identity, not with no identity at all."""
    read = {"tool": "read_entity", "arguments": {"entity_id": MACHINE}}
    done = {"tool": "set_response", "arguments": {"text": "Noted."}}
    space = Space()
    app, operators, service = make_app(url, ReviewScript([read, done]), space)
    async with running(app) as client:
        client.headers.update(HEADER)
        use(client, await sign_in(client, "alice"))
        await connect(client)
        run_id = (await client.post("/api/agent/run", json={"machine_id": MACHINE, "issue": "Noise"})).json()["run_id"]
        await until(client, run_id, "awaiting_input")
        assert (await client.post(f"/api/agent/escalate/{run_id}")).status_code == 200
        assert readers(operators) == {"alice"}
        before = len(operators.seen)
        asked = space.deliver("request", space.sent[0]["conversation_id"], payload={"text": "More"})
        await app.state.inbox.poll_once()
        await eventually(lambda: reviewed(app, run_id, asked))
        assert readers(service) == {"service"} and len(operators.seen) == before
