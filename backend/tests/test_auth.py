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
"""Signing in, staying signed in, signing out, and the token reaching the context broker."""

import asyncio
import base64
import json
import logging
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from app.auth import KeycloakSession, token_claims
from app.errors import Refused
from app.health import HealthService
from app.main import AgentDeps, Database, create_app
from app.memory.migrate import Migrator
from app.runs.machines import MachineResolver
from tests.conftest import make_settings
from xana_agent import NgsiContextSource
from xana_agent.sources.base import SourceUnavailable

PASSWORD = "correct-horse-battery"
URL = "http://keycloak.test/auth"


def jwt(n=1, **claims):
    body = {"preferred_username": "op", "name": "Op Erator", "email": "op@example.org", "n": n, **claims}
    payload = base64.urlsafe_b64encode(json.dumps(body).encode()).decode().rstrip("=")
    return f"header.{payload}.signature"


class Provider:
    """A fake identity provider that records calls and hands out numbered tokens."""

    def __init__(self, expires_in=300, **claims):
        self.expires_in = expires_in
        self.claims = claims
        self.calls = []
        self.issued = 0
        self.refresh_fails = False
        self.down = False

    def __call__(self, request):
        form = dict(pair.split("=", 1) for pair in request.content.decode().split("&"))
        self.calls.append((request.url.path, form))
        if self.down:
            raise httpx.ConnectError("refused")
        if request.url.path.endswith("/logout"):
            return httpx.Response(204)
        if form["grant_type"] == "password" and form["password"] != PASSWORD:
            return httpx.Response(401, json={"error": "invalid_grant"})
        if form["grant_type"] == "refresh_token" and self.refresh_fails:
            return httpx.Response(400, json={"error": "invalid_grant"})
        self.issued += 1
        return httpx.Response(
            200,
            json={
                "access_token": jwt(self.issued, **self.claims),
                "refresh_token": f"refresh-{self.issued}",
                "expires_in": self.expires_in,
            },
        )


def session(provider, retry_s=0.01, **settings):
    s = make_settings(keycloak_url=URL, **settings)
    return KeycloakSession(s, transport=httpx.MockTransport(provider), retry_s=retry_s)


async def test_sign_in_shows_user_factory_and_company():
    s = session(Provider(ifric_factory_id="urn:f", ifric_company_id="urn:c"))
    status = await s.connect("op", PASSWORD)
    await s.close()
    assert status["valid"] is True
    assert status["user"] == {"username": "op", "name": "Op Erator", "email": "op@example.org"}
    assert (status["factory_id"], status["company_id"]) == ("urn:f", "urn:c")
    assert 0 < status["token_expires_in_s"] <= 300


async def test_sign_in_uses_the_configured_realm_and_client():
    provider = Provider()
    s = session(provider, keycloak_realm="other", keycloak_client_id="my-client")
    await s.connect("op", PASSWORD)
    await s.close()
    path, form = provider.calls[0]
    assert path == "/auth/realms/other/protocol/openid-connect/token"
    assert form["client_id"] == "my-client"


async def test_configured_factory_is_the_fallback():
    s = session(Provider(), factory_id="urn:configured")
    assert (await s.connect("op", PASSWORD))["factory_id"] == "urn:configured"
    await s.close()


async def test_wrong_credentials_are_unauthorized():
    s = session(Provider())
    with pytest.raises(Refused) as refused:
        await s.connect("op", "wrong")
    assert (refused.value.kind, refused.value.http_status) == ("unauthorized", 401)
    assert s.status()["valid"] is False


async def test_unreachable_provider_is_unavailable():
    provider = Provider()
    provider.down = True
    with pytest.raises(Refused) as refused:
        await session(provider).connect("op", PASSWORD)
    assert (refused.value.kind, refused.value.http_status) == ("unavailable", 503)


async def test_turned_off_without_an_address():
    s = KeycloakSession(make_settings())
    assert s.config() == {"enabled": False, "provider": "Keycloak"}
    assert s.status()["valid"] is False
    with pytest.raises(Refused) as refused:
        await s.connect("op", PASSWORD)
    assert refused.value.kind == "conflict"


async def until(check, within=3):
    deadline = asyncio.get_running_loop().time() + within
    while not check():
        assert asyncio.get_running_loop().time() < deadline, "condition not reached"
        await asyncio.sleep(0.01)


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def clocked(provider, clock, retry_s=0.01):
    settings = make_settings(keycloak_url=URL)
    return KeycloakSession(settings, transport=httpx.MockTransport(provider), clock=clock, retry_s=retry_s)


async def test_token_is_refreshed_beyond_its_life():
    # A token this short is refreshed about a second after it is issued.
    provider = Provider(expires_in=61)
    s = session(provider)
    await s.connect("op", PASSWORD)
    first = s.token()
    await until(lambda: s.token() != first)
    assert token_claims(s.token())["n"] > token_claims(first)["n"]
    assert s.status()["valid"] is True
    assert any(form.get("grant_type") == "refresh_token" for _, form in provider.calls)
    await s.close()


async def test_a_passing_failure_keeps_the_session():
    provider = Provider(expires_in=61)
    s = session(provider)
    await s.connect("op", PASSWORD)
    provider.refresh_fails = True
    refreshes = lambda: sum(form.get("grant_type") == "refresh_token" for _, form in provider.calls)  # noqa: E731
    await until(lambda: refreshes() >= 2)
    assert s.status()["valid"] is True
    provider.refresh_fails = False
    before = provider.issued
    await until(lambda: provider.issued > before)
    assert s.status()["valid"] is True
    await s.close()


async def test_five_failed_refreshes_end_the_session(caplog):
    provider = Provider(expires_in=61)
    provider.refresh_fails = True
    s = session(provider)
    await s.connect("op", PASSWORD)
    with caplog.at_level(logging.WARNING):
        await until(lambda: s.token() is None, within=5)
    assert sum(form.get("grant_type") == "refresh_token" for _, form in provider.calls) == 5
    assert s.status()["valid"] is False
    assert "session ended" in caplog.text
    await s.close()


async def test_an_expired_token_is_not_used():
    clock = Clock()
    s = clocked(Provider(expires_in=300), clock)
    await s.connect("op", PASSWORD)
    assert s.token()
    clock.now += 301
    assert s.token() is None
    assert s.status()["valid"] is False
    await s.close()


async def test_sign_out_tells_the_provider():
    provider = Provider()
    s = session(provider)
    await s.connect("op", PASSWORD)
    await s.logout()
    path, form = provider.calls[-1]
    assert path.endswith("/logout")
    assert form["refresh_token"] == "refresh-1"
    assert s.token() is None


async def test_sign_out_ends_the_session_when_the_provider_is_down():
    provider = Provider()
    s = session(provider)
    await s.connect("op", PASSWORD)
    provider.down = True
    await s.logout()
    assert s.status()["valid"] is False


async def test_steps_after_sign_in_run_and_cannot_stop_it(caplog):
    s = session(Provider())
    ran = []

    async def good():
        ran.append("good")

    async def bad():
        raise RuntimeError("no")

    s.on_sign_in += [bad, good]
    with caplog.at_level(logging.ERROR):
        status = await s.connect("op", PASSWORD)
    await s.close()
    assert status["valid"] is True
    assert ran == ["good"]
    assert "A step after sign-in failed" in caplog.text


def test_api_and_nothing_secret_in_responses_or_logs(caplog):
    provider = Provider(expires_in=61)
    s = make_settings(keycloak_url=URL, llm_provider="scripted", log_level="DEBUG")
    app = create_app(s, session=KeycloakSession(s, transport=httpx.MockTransport(provider)))
    bodies = []
    with caplog.at_level(logging.DEBUG), TestClient(app) as client:
        assert client.get("/api/auth/config").json() == {"enabled": True, "provider": "Keycloak"}
        assert client.get("/api/auth/status").json()["valid"] is False
        refused = client.post("/api/auth/connect", json={"username": "op", "password": "wrong-password"})
        assert refused.status_code == 401
        assert refused.json()["error"]["kind"] == "unauthorized"
        signed_in = client.post("/api/auth/connect", json={"username": "op", "password": PASSWORD})
        assert signed_in.status_code == 200
        bodies += [refused.text, signed_in.text, client.get("/api/auth/status").text]
        assert client.get("/api/auth/status").json()["user"]["username"] == "op"
        first_token = app.state.session.token()
        deadline = time.monotonic() + 5
        while provider.issued < 2:  # a token this short is refreshed about a second after it is issued
            assert time.monotonic() < deadline, "the token was not refreshed"
            time.sleep(0.02)
        assert "refresh_token" in [form["grant_type"] for path, form in provider.calls if path.endswith("/token")]
        token = app.state.session.token()
        assert token != first_token
        bodies.append(client.get("/api/auth/status").text)
        assert client.post("/api/auth/logout").status_code == 204
        assert client.get("/api/auth/status").json()["valid"] is False
    everything = "\n".join(bodies) + caplog.text
    for secret in (PASSWORD, "wrong-password", first_token, token, "refresh-1", "refresh-2"):
        assert secret not in everything


def test_a_restart_has_no_session():
    provider = Provider()
    settings = make_settings(keycloak_url=URL, llm_provider="scripted")
    with TestClient(
        create_app(settings, session=KeycloakSession(settings, transport=httpx.MockTransport(provider)))
    ) as c:
        c.post("/api/auth/connect", json={"username": "op", "password": PASSWORD})
        assert c.get("/api/auth/status").json()["valid"] is True
    restarted = create_app(settings, session=KeycloakSession(settings, transport=httpx.MockTransport(provider)))
    with TestClient(restarted) as c:
        assert c.get("/api/auth/status").json()["valid"] is False


def test_turned_off_api():
    with TestClient(create_app(make_settings(llm_provider="scripted"))) as client:
        assert client.get("/api/auth/config").json()["enabled"] is False
        assert client.post("/api/auth/connect", json={"username": "a", "password": "b"}).status_code == 409


class Broker:
    """Refuses a request without the expected token."""

    token = "the-token"  # noqa: S105

    def __init__(self):
        self.seen = []

    def __call__(self, request):
        self.seen.append(request.headers.get("authorization"))
        if request.headers.get("authorization") != f"Bearer {self.token}":
            return httpx.Response(401, json={"title": "Unauthorized"})
        if request.url.path.endswith("/types"):
            return httpx.Response(200, json={"typeList": ["Machine"]})
        if request.url.path.endswith("/entities"):
            return httpx.Response(200, json=[{"id": "urn:ngsi-ld:Machine:m1", "type": "Machine"}])
        return httpx.Response(200, json={"id": "urn:ngsi-ld:Machine:m1", "type": "Machine"})


async def test_agent_source_sends_the_token():
    broker = Broker()
    source = NgsiContextSource("http://b", transport=httpx.MockTransport(broker), token=lambda: "the-token")
    assert (await source.get("urn:ngsi-ld:Machine:m1"))["type"] == "Machine"
    assert broker.seen == ["Bearer the-token"]


async def test_agent_source_uses_the_latest_token():
    tokens = iter(["old", "the-token"])
    broker = Broker()
    source = NgsiContextSource("http://b", transport=httpx.MockTransport(broker), token=lambda: next(tokens))
    with pytest.raises(SourceUnavailable):
        await source.get("urn:ngsi-ld:Machine:m1")
    assert await source.get("urn:ngsi-ld:Machine:m1")


async def test_without_a_token_the_source_is_unavailable_and_sends_no_header():
    broker = Broker()
    source = NgsiContextSource("http://b", transport=httpx.MockTransport(broker), token=lambda: None)
    with pytest.raises(SourceUnavailable, match="401"):
        await source.get("urn:ngsi-ld:Machine:m1")
    assert broker.seen == [None]


async def test_machine_lookup_sends_the_token():
    broker = Broker()
    resolver = MachineResolver("http://b", transport=httpx.MockTransport(broker), token=lambda: "the-token")
    assert await resolver.resolve("m1") == "urn:ngsi-ld:Machine:m1"
    assert set(broker.seen) == {"Bearer the-token"}


async def test_the_read_access_check_sends_the_token():
    broker = Broker()
    settings = make_settings()
    health = HealthService(settings, Migrator(""), transport=httpx.MockTransport(broker), token=lambda: "the-token")
    assert (await health._read_access("the-token"))["status"] == "ok"


async def test_app_wires_the_session_token_to_the_agent():
    settings = make_settings(llm_provider="scripted")
    agent = AgentDeps.from_settings(settings, token=lambda: "the-token")
    assert agent.context._token() == "the-token"
    assert agent.machines._token() == "the-token"


# ── Unexpected answers ──────────────────────────────────────────────────────


class Answering(Provider):
    """A provider that gives one fixed answer to chosen grants."""

    def __init__(self, answer, grant="refresh_token", **kwargs):
        super().__init__(**kwargs)
        self.answer = answer
        self.grant = grant

    def __call__(self, request):
        form = dict(pair.split("=", 1) for pair in request.content.decode().split("&"))
        if form.get("grant_type") == self.grant and not request.url.path.endswith("/logout"):
            self.calls.append((request.url.path, form))
            return self.answer()
        return super().__call__(request)


UNEXPECTED = [
    lambda: httpx.Response(200, text="<html>a proxy page</html>"),
    lambda: httpx.Response(200, json=["not", "an", "object"]),
    lambda: httpx.Response(200, json={"refresh_token": "r", "expires_in": 60}),
    lambda: httpx.Response(200, json={"access_token": "a"}),
    lambda: httpx.Response(200, json={"access_token": "a", "expires_in": "soon"}),
    lambda: httpx.Response(200, json={"access_token": ["a"], "expires_in": 60}),
]


@pytest.mark.parametrize("answer", UNEXPECTED)
async def test_an_unexpected_sign_in_answer_is_unavailable_and_keeps_the_session(answer):
    provider = Answering(answer, grant="password")
    s = session(provider)
    with pytest.raises(Refused) as refused:
        await s.connect("op", PASSWORD)
    assert (refused.value.kind, refused.value.http_status) == ("unavailable", 503)
    assert s.status()["valid"] is False

    good = Provider()
    s = session(good)
    await s.connect("op", PASSWORD)
    token = s.token()
    task = s._task
    s._transport = httpx.MockTransport(provider)
    with pytest.raises(Refused):
        await s.connect("op", PASSWORD)
    assert s.token() == token
    assert s._task is task and not task.done()
    await s.close()


@pytest.mark.parametrize("answer", UNEXPECTED)
async def test_unexpected_refresh_answers_count_as_failures(answer, caplog):
    provider = Answering(answer, expires_in=61)
    s = session(provider)
    await s.connect("op", PASSWORD)
    secret = s.token()
    with caplog.at_level(logging.WARNING):
        await until(lambda: s.token() is None, within=4)
    refreshes = [c for c in provider.calls if c[1].get("grant_type") == "refresh_token"]
    assert len(refreshes) == 5
    assert "failed in a row" in caplog.text
    assert secret not in caplog.text
    await s.logout()
    await s.close()


async def test_sign_out_and_close_work_after_a_failed_refresh():
    provider = Answering(UNEXPECTED[0], expires_in=61)
    s = session(provider)
    await s.connect("op", PASSWORD)
    await until(lambda: len([c for c in provider.calls if c[1].get("grant_type") == "refresh_token"]) >= 1, within=4)
    await s.logout()
    assert s.status()["valid"] is False
    assert any(path.endswith("/logout") for path, _ in provider.calls)
    await s.close()


def test_close_always_closes_the_database(monkeypatch):
    closed = []
    original = Database.close

    async def recording_close(db):
        closed.append(True)
        await original(db)

    async def broken_shut_down():
        raise RuntimeError("shut-down failed")

    monkeypatch.setattr(Database, "close", recording_close)
    settings = make_settings(keycloak_url=URL, llm_provider="scripted")
    app = create_app(settings, session=KeycloakSession(settings, transport=httpx.MockTransport(Provider())))
    monkeypatch.setattr(app.state.runs, "shut_down", broken_shut_down)
    with pytest.raises(RuntimeError, match="shut-down failed"), TestClient(app):
        pass
    assert closed == [True]


@pytest.mark.parametrize("payload", ["[1, 2]", '"text"', "3"])
def test_a_token_whose_claims_are_not_an_object_has_none(payload):
    encoded = base64.urlsafe_b64encode(payload.encode()).decode().rstrip("=")
    assert token_claims(f"h.{encoded}.s") == {}


async def test_claims_of_the_wrong_type_are_not_shown():
    s = session(Provider(ifric_factory_id=["f"], ifric_company_id={"a": 1}))
    status = await s.connect("op", PASSWORD)
    await s.close()
    assert status["factory_id"] is None
    assert status["company_id"] is None


# ── One change at a time ────────────────────────────────────────────────────


class Slow(Provider):
    """A provider whose answers wait until they are let through."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.gate = asyncio.Event()
        self.waiting = 0

    async def handle_async_request(self, request):
        self.waiting += 1
        await self.gate.wait()
        return self(request)


class _SlowTransport(httpx.AsyncBaseTransport):
    def __init__(self, provider):
        self.provider = provider

    async def handle_async_request(self, request):
        await request.aread()
        return await self.provider.handle_async_request(request)


def slow_session(provider):
    return KeycloakSession(make_settings(keycloak_url=URL), transport=_SlowTransport(provider), retry_s=0.01)


async def test_two_sign_ins_leave_one_refresh_loop():
    provider = Slow(expires_in=300)
    s = slow_session(provider)
    before = {t for t in asyncio.all_tasks()}
    both = asyncio.gather(s.connect("op", PASSWORD), s.connect("op", PASSWORD))
    await until(lambda: provider.waiting >= 1)
    provider.gate.set()
    await both
    loops = [t for t in asyncio.all_tasks() - before if t.get_coro().__qualname__.endswith("_keep_fresh")]
    assert loops == [s._task]
    await s.logout()
    assert s._task is None
    assert not [t for t in asyncio.all_tasks() - before if t.get_coro().__qualname__.endswith("_keep_fresh")]


async def test_sign_out_during_a_sign_in_ends_signed_out():
    provider = Slow(expires_in=300)
    s = slow_session(provider)
    signing_in = asyncio.create_task(s.connect("op", PASSWORD))
    await until(lambda: provider.waiting >= 1)
    signing_out = asyncio.create_task(s.logout())
    await asyncio.sleep(0.01)
    provider.gate.set()
    await signing_in
    await signing_out
    assert s.status()["valid"] is False
    assert s._task is None


async def test_a_refresh_cannot_bring_back_a_signed_out_session():
    provider = Slow(expires_in=61)
    s = slow_session(provider)
    provider.gate.set()
    await s.connect("op", PASSWORD)
    provider.gate.clear()
    await until(lambda: provider.waiting >= 2, within=4)
    signing_out = asyncio.create_task(s.logout())
    await asyncio.sleep(0.01)
    provider.gate.set()
    await signing_out
    assert s.status()["valid"] is False
    assert s.token() is None


async def test_a_replaced_session_is_ended_at_the_provider():
    provider = Provider()
    s = session(provider)
    await s.connect("op", PASSWORD)
    await s.connect("op", PASSWORD)
    await s.close()
    ended = [form["refresh_token"] for path, form in provider.calls if path.endswith("/logout")]
    assert ended == ["refresh-1"]
    assert s.token() == jwt(2)


async def test_a_failed_sign_in_does_not_end_the_session_at_the_provider():
    provider = Provider()
    s = session(provider)
    await s.connect("op", PASSWORD)
    with pytest.raises(Refused):
        await s.connect("op", "wrong")
    await s.close()
    assert not [c for c in provider.calls if c[0].endswith("/logout")]
    assert s.status()["valid"] is True


# ── Refusals and limits ─────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("status", "body", "kind", "message"),
    [
        (401, {"error": "invalid_grant"}, "unauthorized", "not correct"),
        (400, {"error": "invalid_grant"}, "unauthorized", "not correct"),
        (401, None, "unauthorized", "not correct"),
        (400, {"error": "unauthorized_client"}, "unavailable", "unauthorized_client"),
        (401, {"error": "invalid_client"}, "unavailable", "invalid_client"),
        (400, None, "unavailable", "HTTP 400"),
    ],
)
async def test_refusals_tell_credentials_from_the_client(status, body, kind, message):
    def answer():
        return httpx.Response(status, json=body) if body else httpx.Response(status, text="no")

    s = session(Answering(answer, grant="password"))
    with pytest.raises(Refused) as refused:
        await s.connect("op", PASSWORD)
    assert refused.value.kind == kind
    assert message in str(refused.value)


def test_retries_last_for_most_of_the_refresh_margin():
    from app.auth import MAX_REFRESH_FAILURES, PROVIDER_TIMEOUT_S, REFRESH_MARGIN_S, REFRESH_RETRY_S

    span = (MAX_REFRESH_FAILURES - 1) * REFRESH_RETRY_S
    assert REFRESH_MARGIN_S * 0.75 <= span < REFRESH_MARGIN_S
    assert PROVIDER_TIMEOUT_S > make_settings().health_timeout_s


async def test_the_operators_roles_on_the_platforms_client():
    s = session(
        Provider(resource_access={"scorpio": {"roles": ["Factory-Admin"]}, "other": {"roles": ["x"]}}),
        keycloak_client_id="scorpio",
    )
    assert s.client_roles() == []
    await s.connect("op", PASSWORD)
    assert s.client_id == "scorpio" and s.client_roles() == ["Factory-Admin"]
    await s.logout()
    assert s.client_roles() == []
    await s.close()


@pytest.mark.parametrize(
    "access",
    [None, {}, {"scorpio": "x"}, {"scorpio": {"roles": "Factory-Admin"}}, {"other": {"roles": ["Factory-Admin"]}}],
)
async def test_no_roles_without_them_on_the_client(access):
    s = session(Provider(**({"resource_access": access} if access is not None else {})))
    await s.connect("op", PASSWORD)
    assert s.client_roles() == []
    await s.close()


@pytest.mark.parametrize(
    ("roles", "may"),
    [(["Factory-Admin"], True), (["Factory-Reader"], True), (["kms-admin"], False), ([], False)],
)
async def test_the_session_says_whether_the_operator_may_read_the_data(roles, may):
    s = session(Provider(resource_access={"scorpio": {"roles": roles}}), keycloak_client_id="scorpio")
    assert s.status()["may_read_data"] is None  # nobody signed in
    status = await s.connect("op", PASSWORD)
    await s.close()
    assert status["may_read_data"] is may
    assert status["read_role"] == "Factory-Admin or Factory-Reader on client scorpio"


@pytest.mark.parametrize(
    ("claims", "reads", "writes"),
    [
        ({"resource_access": {"scorpio": {"roles": ["Factory-Admin"]}}}, True, True),
        ({"realm_access": {"roles": ["Factory-Admin"]}}, True, True),
        ({"resource_access": {"scorpio": {"roles": ["Factory-Reader"]}}}, True, False),
        ({"realm_access": {"roles": ["Factory-Reader"]}}, True, False),
        # The broker knows no writer role: only Factory-Admin writes.
        ({"resource_access": {"scorpio": {"roles": ["Factory-Writer"]}}}, False, False),
        ({"resource_access": {"other": {"roles": ["Factory-Admin"]}}}, False, False),
    ],
)
async def test_the_session_says_whether_the_operator_may_change_the_data(claims, reads, writes):
    s = session(Provider(**claims), keycloak_client_id="scorpio")
    assert s.may_write_data() is False  # nobody signed in
    status = await s.connect("op", PASSWORD)
    assert (status["may_read_data"], status["may_write_data"], s.may_write_data()) == (reads, writes, writes)
    assert status["write_role"] == "Factory-Admin on client scorpio"
    await s.close()


async def test_the_data_rights_of_the_signed_in_operator():
    provider = Provider(sub="operator-1", resource_access={"scorpio": {"roles": ["Factory-Reader"]}})
    s = session(provider, keycloak_client_id="scorpio")
    assert s.data_rights() is None
    await s.connect("op", PASSWORD)
    assert s.data_rights() == {
        "operator": "operator-1",
        "read": True,
        "write": False,
        "read_role": "Factory-Admin or Factory-Reader on client scorpio",
        "write_role": "Factory-Admin on client scorpio",
    }
    await s.close()
