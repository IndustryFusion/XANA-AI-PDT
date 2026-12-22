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
"""Each round of a run an operator starts or continues carries the token of the operator whose request started it,
while their session lasts, and none after it ends."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx
import pytest

from app.auth import KeycloakSession
from app.main import AgentDeps, create_app
from app.runs.machines import MachineResolver
from tests.conftest import CLOSED_HTTP, make_settings
from tests.runs_support import GATED, HEADER, Script, broker, clarify, running, start, until
from tests.session_support import URL, Realm, api_sign_in_async, unverified
from xana_agent import SourceUnavailable
from xana_agent.testing import FakeContextSource, FakeHistorySource, sample_entities, sample_history, section


@pytest.fixture
def url(fresh_database):
    return fresh_database()


class TokenContext(FakeContextSource):
    """A context broker that needs a token: it records whose token each read carried, and refuses a read without
    one as the real one does. Reading `GATED` waits for `gate` first."""

    def __init__(self, token) -> None:
        super().__init__([*sample_entities(), {"id": GATED, "type": "Machine"}])
        self._token = token
        self.gate = asyncio.Event()
        self.seen: list[tuple[str, str | None]] = []

    def _check(self, method: str, entity_id: str) -> None:
        token = self._token()
        self.seen.append((entity_id, unverified(token).get("preferred_username") if token else None))
        if token is None:
            raise SourceUnavailable("Context broker answered HTTP 401.")

    async def get(self, entity_id: str) -> dict[str, Any] | None:
        if entity_id == GATED:
            await self.gate.wait()
        return await super().get(entity_id)


def make_app(url: str, realm: Realm, script: Script | None = None):
    settings = make_settings(
        postgres_memory_url=url, keycloak_url=URL, keycloak_client_id="scorpio", llm_provider="scripted"
    )
    sessions = KeycloakSession(settings, transport=httpx.MockTransport(realm))
    script = script or Script()
    context = TokenContext(sessions.token)
    agent = AgentDeps(
        llm=script.model(),
        context=context,
        history=FakeHistorySource(sample_history()),
        machines=MachineResolver(CLOSED_HTTP, transport=broker(down=True)),
    )
    app = create_app(settings, agent=agent, session=sessions)
    app.state.script, app.state.context, app.state.history = script, context, agent.history
    return app


async def sign_in(client: httpx.AsyncClient, name: str) -> str:
    client.cookies.clear()
    answer = await api_sign_in_async(client, name)
    assert answer.status_code == 302 and "signin_error" not in answer.headers["location"], answer.headers
    return answer.cookies["xana_session"]


def use(client: httpx.AsyncClient, cookie: str) -> None:
    client.cookies.clear()
    client.cookies.set("xana_session", cookie)


def readers(context: TokenContext, since: int = 0) -> set[str | None]:
    return {who for _, who in context.seen[since:]}


@pytest.mark.db
async def test_a_round_carries_the_token_of_whoever_started_it(url):
    app = make_app(url, Realm())
    context = app.state.context
    async with running(app) as client:
        alice, bob = await sign_in(client, "alice"), await sign_in(client, "bob")
        use(client, alice)
        run_id = await start(client)
        await until(client, run_id, "awaiting_input")
        assert readers(context) == {"alice"}

        # Bob answers the question: the round his answer starts carries his token.
        seen = len(context.seen)
        use(client, bob)
        await clarify(client, run_id)
        await until(client, run_id, "awaiting_confirmation")
        assert context.seen[seen:] and readers(context, seen) == {"bob"}


@pytest.mark.db
async def test_a_round_after_its_operator_signed_out_carries_no_token_and_shows_the_source_unavailable(url):
    app = make_app(url, Realm())
    context = app.state.context
    async with running(app) as client:
        alice, bob = await sign_in(client, "alice"), await sign_in(client, "bob")
        use(client, alice)
        run_id = await start(client, GATED, "Spindle vibration")
        await asyncio.sleep(0.2)  # the round waits at the broker's door
        assert (await client.post("/api/auth/logout", headers=HEADER)).status_code == 200
        context.gate.set()
        use(client, bob)
        run = await until(client, run_id)
        assert context.seen and readers(context) == {None}
        assert "Context broker answered HTTP 401." in json.dumps(run)
        # Bob is still signed in.
        assert (await client.get("/api/auth/status")).json()["user"]["username"] == "bob"


@pytest.mark.db
async def test_rounds_restored_after_a_restart_carry_no_operators_token(url):
    realm = Realm()
    app = make_app(url, realm)
    async with running(app) as client:
        use(client, await sign_in(client, "alice"))
        run_id = await start(client, GATED, "Spindle vibration")
        await asyncio.sleep(0.2)
    # The run was cut short while running: the next start goes on with it, with nobody's token.
    app = make_app(url, realm)
    context = app.state.context
    context.gate.set()
    async with running(app) as client:
        use(client, await sign_in(client, "bob"))
        run = await until(client, run_id)
        assert readers(context) == {None}
        assert "Context broker answered HTTP 401." in json.dumps(run)


class Fuseki:
    """A semantic model with a range of 10 to 60 for every attribute; records whose token each query carried."""

    def __init__(self) -> None:
        self.seen: list[str | None] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        auth = request.headers.get("authorization", "")
        self.seen.append(unverified(auth.removeprefix("Bearer "))["preferred_username"] if auth else None)
        rows = [{"minIn": "10", "maxIn": "60"}] if "?minIn ?minEx" in request.content.decode() else []
        bindings = [{k: {"type": "literal", "value": v} for k, v in row.items()} for row in rows]
        answer = {"head": {"vars": []}, "results": {"bindings": bindings}}
        return httpx.Response(200, json=answer, headers={"Content-Type": "application/sparql-results+json"})


class JudgeScript(Script):
    """Records the prompts of the judge."""

    def __init__(self) -> None:
        super().__init__()
        self.judged: list[Any] = []

    def validated(self, prompt: Any) -> dict[str, Any]:
        self.judged.append(prompt)
        return super().validated(prompt)


@pytest.mark.db
async def test_a_rounds_judge_gets_the_limits_the_ontology_gives_for_its_operator(url):
    script = JudgeScript()
    app = make_app(url, Realm(), script)
    app.state.ontology._transport = httpx.MockTransport(fuseki := Fuseki())
    async with running(app) as client:
        use(client, await sign_in(client, "alice"))
        run_id = await start(client)
        await until(client, run_id, "awaiting_input")
    assert fuseki.seen and set(fuseki.seen) == {"alice"}
    [prompt] = script.judged
    limits = section(prompt, "limits")
    assert limits and all((entry["minimum"], entry["maximum"]) == (10, 60) for entry in limits)
    oil = next(entry for entry in limits if entry["entity_id"] == "urn:ngsi-ld:Sensor:press-01-oil-temperature")
    assert (oil["type"], oil["attribute"], oil["current"]) == ("Sensor", "value", 62.5)
