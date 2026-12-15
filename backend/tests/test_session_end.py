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
"""What an operator's session takes with it when it ends or loses its rights, and what it must leave alone: its streams,
the provider's session it may share with another one, and another operator's company."""

from __future__ import annotations

import asyncio
import contextvars

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.api.operator import NO_SESSION_CODE, REFUSED_CODE
from app.auth import MAX_SESSIONS_PER_SUBJECT, SESSION_IDLE, OperatorSession, SignInFailed, TokenRejected, acting_as
from tests.session_support import ADMIN, NOBODY, READER, Realm, store
from tests.session_support import sign_in as store_sign_in
from tests.test_live_updates import ORIGIN, SERVICE, _next_change, notification, sign_in, signed_in_app

# The streams ---------------------------------------------------------------------------------------------------------


class Runs:
    """One running run, watched by whoever subscribes."""

    def __init__(self):
        self.watching = []

    async def subscribe(self, run_id):
        queue = asyncio.Queue()
        self.watching.append(queue)
        return {"run_id": run_id}, queue

    def unsubscribe(self, run_id, queue):
        self.watching.remove(queue)

    async def step(self, name):
        for queue in self.watching:
            queue.put_nowait({"type": "step", "name": name})


class RunStream:
    path = "/ws/run/some-run"

    def __init__(self, app):
        self.runs = app.state.runs = Runs()

    def send(self, client, name):
        client.portal.call(self.runs.step, name)

    def next(self, socket):
        while (message := socket.receive_json())["type"] != "step":
            pass
        return message["name"]


class LiveStream:
    path = "/api/ngsi/ws"

    def __init__(self, app):
        self.live = app.state.live

    def send(self, client, name):
        self.live.deliver(notification(name))

    def next(self, socket):
        return _next_change(socket)["entity_id"]


async def _sign_out(app, realm, session):
    await app.state.session.logout(session)


async def _idle_limit(app, realm, session):
    await app.state.session.expire(session, SESSION_IDLE)


async def _refused_refresh(app, realm, session):
    await app.state.session.end(session, at_provider=False, outcome="refresh_refused")


async def _read_role_taken_away(app, realm, session):
    realm.operators["alice"] = NOBODY
    assert await session._refresh() == "granted"


@pytest.mark.parametrize("stream", [RunStream, LiveStream])
@pytest.mark.parametrize(
    ("what", "code"),
    [
        (_sign_out, NO_SESSION_CODE),
        (_idle_limit, NO_SESSION_CODE),
        (_refused_refresh, NO_SESSION_CODE),
        (_read_role_taken_away, REFUSED_CODE),
    ],
)
def test_a_stream_ends_with_its_operators_session_or_read_role_and_anothers_goes_on(stream, what, code):
    realm = Realm(alice=ADMIN, bob=READER)
    app = signed_in_app(realm, **SERVICE)
    with TestClient(app) as client:
        streams = stream(app)
        alice, bob = sign_in(client, "alice"), sign_in(client, "bob")

        def open_as(session_id):
            client.cookies.clear()
            client.cookies.set("xana_session", session_id)
            return client.websocket_connect(streams.path, headers=ORIGIN)

        with open_as(alice) as alices, open_as(bob) as bobs:
            # Both streams have started once each has had something.
            for name in ("urn:a", "urn:b"):
                streams.send(client, name)
            assert [streams.next(alices), streams.next(alices)] == ["urn:a", "urn:b"]
            assert [streams.next(bobs), streams.next(bobs)] == ["urn:a", "urn:b"]
            client.portal.call(what, app, realm, app.state.session._sessions[alice])
            streams.send(client, "urn:c")
            with pytest.raises(WebSocketDisconnect) as closed:
                while True:
                    assert streams.next(alices) != "urn:c"
            assert closed.value.code == code
            assert streams.next(bobs) == "urn:c"


@pytest.mark.parametrize("stream", [RunStream, LiveStream])
@pytest.mark.parametrize("what", [_refused_refresh, _read_role_taken_away])
def test_a_message_that_arrives_before_the_stream_is_stopped_is_not_sent(stream, what, monkeypatch):
    """Stopping a stream takes the event loop a few steps; here it takes longer, so the message is always first."""
    stopped = OperatorSession.wait_no_longer_reading

    async def late(self):
        await stopped(self)
        await asyncio.sleep(0.2)

    monkeypatch.setattr(OperatorSession, "wait_no_longer_reading", late)
    realm = Realm(alice=ADMIN)
    app = signed_in_app(realm, **SERVICE)
    with TestClient(app) as client:
        streams, alice = stream(app), sign_in(client, "alice")
        client.cookies.set("xana_session", alice)
        with client.websocket_connect(streams.path, headers=ORIGIN) as socket:
            streams.send(client, "urn:a")
            assert streams.next(socket) == "urn:a"
            client.portal.call(what, app, realm, app.state.session._sessions[alice])
            streams.send(client, "urn:b")
            with pytest.raises(WebSocketDisconnect):
                streams.next(socket)


def test_a_role_that_stays_keeps_the_stream_open_over_a_refresh():
    realm = Realm(alice=ADMIN, bob=READER)
    app = signed_in_app(realm, **SERVICE)
    with TestClient(app) as client:
        streams = RunStream(app)
        alice = sign_in(client, "alice")
        with client.websocket_connect(streams.path, headers=ORIGIN) as socket:
            realm.operators["alice"] = READER  # fewer rights, but still reading
            assert client.portal.call(app.state.session._sessions[alice]._refresh) == "granted"
            socket.receive_json()
            streams.send(client, "urn:a")
            assert streams.next(socket) == "urn:a"


# The provider's session ----------------------------------------------------------------------------------------------


async def test_an_orphan_that_shares_the_providers_session_expires_alone():
    # Two tabs started a sign-in before either completed: neither replaces the other, and both belong to the
    # provider's one session in that browser.
    realm = Realm()
    realm.access_token_claims["sid"] = "one-browser"
    sessions = store(realm)
    orphan, used = await store_sign_in(sessions, "alice"), await store_sign_in(sessions, "alice")
    await sessions.expire(orphan, SESSION_IDLE)
    assert orphan.ended and used.valid and realm.ended() == []
    # The last one ends it.
    await sessions.expire(used, SESSION_IDLE)
    assert len(realm.ended()) == 1
    await sessions.close()


async def test_a_limit_a_request_finds_leaves_a_shared_provider_session_alone():
    realm = Realm()
    realm.access_token_claims["sid"] = "one-browser"
    sessions = store(realm)
    orphan, used = await store_sign_in(sessions, "alice"), await store_sign_in(sessions, "alice")
    orphan.last_active -= sessions.idle_s + 1
    assert sessions.resolve(orphan.id) is None
    await asyncio.wait(set(sessions._ending))
    assert used.valid and realm.ended() == []
    await sessions.close()


async def test_an_evicted_session_leaves_a_shared_provider_session_alone():
    realm = Realm()
    realm.access_token_claims["sid"] = "one-browser"
    sessions = store(realm)
    all_of_them = [await store_sign_in(sessions, "alice") for _ in range(MAX_SESSIONS_PER_SUBJECT + 1)]
    assert all_of_them[0].ended and all(s.valid for s in all_of_them[1:])
    assert realm.ended() == []
    await sessions.close()


async def test_a_sign_out_ends_the_providers_session_though_another_shares_it():
    realm = Realm()
    realm.access_token_claims["sid"] = "one-browser"
    sessions = store(realm)
    first, _ = await store_sign_in(sessions, "alice"), await store_sign_in(sessions, "alice")
    await sessions.logout(first)
    assert len(realm.ended()) == 1
    await sessions.close()


async def test_sessions_of_other_browsers_end_at_the_provider_each():
    realm = Realm()
    sessions = store(realm)
    realm.access_token_claims["sid"] = "one"
    first = await store_sign_in(sessions, "alice")
    realm.access_token_claims["sid"] = "another"
    second = await store_sign_in(sessions, "alice")
    await sessions.expire(first, SESSION_IDLE)
    assert second.valid and len(realm.ended()) == 1
    await sessions.close()


# The company ---------------------------------------------------------------------------------------------------------


async def test_a_request_never_answers_with_another_operators_company():
    realm = Realm(alice={**ADMIN, "ifric_company_id": "urn:company:alices"}, bob=ADMIN)
    sessions = store(realm)
    alice, bob = await store_sign_in(sessions, "alice"), await store_sign_in(sessions, "bob")
    with acting_as(bob):
        assert sessions.company_id() is None  # bob has none: the configured client applies, not alice's company
    with acting_as(alice):
        assert sessions.company_id() == "urn:company:alices"
    # The shared dataspace connection, outside a request.
    assert contextvars.Context().run(sessions.company_id) == "urn:company:alices"
    await sessions.close()


# Whose tokens --------------------------------------------------------------------------------------------------------


async def test_a_sign_in_whose_tokens_name_two_users_is_refused():
    realm = Realm()
    realm.id_token_claims["sub"] = "somebody-else"
    sessions = store(realm)
    with pytest.raises(SignInFailed):
        await store_sign_in(sessions, "alice")
    assert not sessions._sessions
    await sessions.close()


@pytest.mark.parametrize("token", ["id_token_claims", "access_token_claims"])
async def test_a_refresh_that_names_another_user_ends_the_session(token):
    realm = Realm()
    sessions = store(realm)
    session = await store_sign_in(sessions, "alice")
    getattr(realm, token)["sub"] = "somebody-else"
    with pytest.raises(TokenRejected):
        await sessions.refresh(session._tokens.refresh, session.subject)
    assert await session._refresh() == "rejected"
    assert session.subject == "id-alice"
    await sessions.close()
