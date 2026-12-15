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
import logging
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from app.auth import KeycloakSession, SignInFailed, acting_as
from app.errors import Refused
from app.health import HealthService
from app.main import AgentDeps, Database, create_app
from app.memory.migrate import Migrator
from app.runs.machines import MachineResolver
from tests.conftest import OPERATOR_SECRET, make_settings
from tests.session_support import (
    OPERATOR_CLIENT,
    Realm,
    api_sign_in,
    check_code,
    form_of,
    issuer_of,
    query,
    sign_in,
    unverified,
)
from tests.session_support import jwt as id_jwt
from tests.token_support import jwks
from xana_agent import NgsiContextSource
from xana_agent.sources.base import SourceUnavailable

HEADER = {"X-XANA-Request": "1"}
URL = "http://keycloak.test/auth"


def jwt(n=1, iss=f"{URL}/realms/iff", **claims):
    """An access token of the operator client, signed with the realm's published key."""
    body = {
        "iss": iss,
        "typ": "Bearer",
        "azp": OPERATOR_CLIENT,
        "sub": "id-op",
        "preferred_username": "op",
        "name": "Op Erator",
        "email": "op@example.org",
        "n": n,
        **claims,
    }
    return id_jwt(**body)


class Provider:
    """A fake identity provider that records calls and hands out numbered tokens."""

    def __init__(self, expires_in=300, **claims):
        self.expires_in = expires_in
        self.claims = claims
        self.calls = []
        self.issued = 0
        self.refresh_fails = False  # the provider refuses refreshes: invalid_grant
        self.refresh_down = False  # the provider can't be reached for refreshes
        self.down = False
        self.used_codes = set()

    def __call__(self, request):
        if request.url.path.endswith("/certs"):
            if self.down:
                raise httpx.ConnectError("refused")
            return httpx.Response(200, json=jwks())
        form = form_of(request)
        self.calls.append((request.url.path, form))
        if self.down:
            raise httpx.ConnectError("refused")
        if request.url.path.endswith("/logout"):
            return httpx.Response(204)
        nonce = None
        if form["grant_type"] == "authorization_code":
            refused, content = check_code(request, form, self.used_codes)
            if refused is not None:
                return refused
            nonce = content["nonce"]
        if form["grant_type"] == "refresh_token" and self.refresh_fails:
            return httpx.Response(400, json={"error": "invalid_grant"})
        if form["grant_type"] == "refresh_token" and self.refresh_down:
            raise httpx.ConnectError("refused")
        self.issued += 1
        id_claims = {"iss": issuer_of(request), "typ": "ID", "aud": OPERATOR_CLIENT, "azp": OPERATOR_CLIENT}
        id_claims["sub"] = self.claims.get("sub", "id-op")  # both tokens name one user
        id_token = id_jwt(**id_claims, **({"nonce": nonce} if nonce else {}), n=self.issued)
        return httpx.Response(
            200,
            json={
                "access_token": jwt(self.issued, iss=issuer_of(request), **self.claims),
                "refresh_token": f"refresh-{self.issued}",
                "id_token": id_token,
                "expires_in": self.expires_in,
            },
        )


def session(provider, retry_s=0.01, **settings):
    s = make_settings(**{"keycloak_url": URL, **settings})
    return KeycloakSession(s, transport=httpx.MockTransport(provider), retry_s=retry_s)


async def test_sign_in_shows_user_factory_and_company():
    s = session(Provider(ifric_factory_id="urn:f", ifric_company_id="urn:c"))
    status = (await sign_in(s, "op")).status()
    await s.close()
    assert status["valid"] is True
    assert status["user"] == {"username": "op", "name": "Op Erator", "email": "op@example.org"}
    assert (status["factory_id"], status["company_id"]) == ("urn:f", "urn:c")
    assert 0 < status["token_expires_in_s"] <= 300


async def test_sign_in_uses_the_configured_realm_and_the_operator_client():
    provider = Provider()
    s = session(provider, keycloak_realm="other", keycloak_client_id="my-client")
    await sign_in(s, "op")
    await s.close()
    path, form = provider.calls[0]
    assert path == "/auth/realms/other/protocol/openid-connect/token"
    assert form["grant_type"] == "authorization_code"
    assert (form["client_id"], form["client_secret"]) == (OPERATOR_CLIENT, OPERATOR_SECRET)


async def test_configured_factory_is_the_fallback():
    s = session(Provider(), factory_id="urn:configured")
    assert (await sign_in(s, "op")).status()["factory_id"] == "urn:configured"
    await s.close()


async def test_unreachable_provider_is_unavailable():
    provider = Provider()
    provider.down = True
    s = session(provider)
    with pytest.raises(SignInFailed) as refused:
        await sign_in(s, "op")
    assert refused.value.kind == "unavailable"
    assert s.count == 0


async def test_turned_off_without_an_address():
    s = KeycloakSession(make_settings())
    assert s.config() == {"enabled": False, "provider": "Keycloak"}
    assert s.status()["valid"] is False
    with pytest.raises(Refused) as refused:
        await sign_in(s, "op")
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
    op = await sign_in(s, "op")
    first = op.token()
    await until(lambda: op.token() != first)
    assert unverified(op.token())["n"] > unverified(first)["n"]
    assert op.status()["valid"] is True
    assert any(form.get("grant_type") == "refresh_token" for _, form in provider.calls)
    await s.close()


async def test_a_passing_failure_keeps_the_session():
    provider = Provider(expires_in=61)
    s = session(provider)
    op = await sign_in(s, "op")
    provider.refresh_down = True
    refreshes = lambda: sum(form.get("grant_type") == "refresh_token" for _, form in provider.calls)  # noqa: E731
    await until(lambda: refreshes() >= 2)
    assert op.status()["valid"] is True
    provider.refresh_down = False
    before = provider.issued
    await until(lambda: provider.issued > before)
    assert op.status()["valid"] is True
    await s.close()


async def test_a_refused_refresh_ends_the_session_at_once(caplog):
    provider = Provider(expires_in=61)
    provider.refresh_fails = True  # invalid_grant: the provider's session ended
    s = session(provider)
    op = await sign_in(s, "op")
    with caplog.at_level(logging.WARNING):
        await until(lambda: op.token() is None, within=5)
    await asyncio.sleep(0.05)
    assert sum(form.get("grant_type") == "refresh_token" for _, form in provider.calls) == 1
    assert op.status()["valid"] is False
    assert s.resolve(op.id) is None
    assert "refused its refresh" in caplog.text
    await s.close()


@pytest.mark.parametrize(
    "answer",
    [
        lambda: httpx.Response(401, json={"error": "invalid_client"}),
        lambda: httpx.Response(400, json={"error": "invalid_client"}),
        lambda: httpx.Response(400, json={"error": "invalid_grant", "error_description": "Session not active"}),
    ],
)
async def test_each_refusal_of_a_refresh_ends_the_session_without_another_try(answer, caplog):
    provider = Answering(answer, expires_in=61)
    s = session(provider)
    op = await sign_in(s, "op")
    with caplog.at_level(logging.DEBUG):
        await until(lambda: op.token() is None, within=5)
    await asyncio.sleep(0.05)
    assert len([c for c in provider.calls if c[1].get("grant_type") == "refresh_token"]) == 1
    assert "Session not active" not in caplog.text
    await s.close()


async def test_refreshes_that_cant_reach_the_provider_are_tried_every_12_seconds_until_the_token_runs_out():
    clock = Clock()
    provider = Provider(expires_in=300)
    s = KeycloakSession(make_settings(keycloak_url=URL), transport=httpx.MockTransport(provider), clock=clock)
    op = await sign_in(s, "op")
    other = await sign_in(s, "other")
    provider.refresh_down = True
    tries = []

    async def sleep(seconds):
        clock.now += seconds
        tries.append(seconds)

    await op._stop_refresh()
    await other._stop_refresh()  # its own refreshes would run on the shared clock
    other_tokens = other._tokens
    s.sleep = sleep
    await op._keep_fresh()
    # Due 60 s before expiry, then every 12 s while the token lasts: 5 tries, and the session ends at its expiry.
    assert tries[0] == 240 and tries[1:6] == [12, 12, 12, 12, 12]
    assert sum(form.get("grant_type") == "refresh_token" for _, form in provider.calls) == 5
    assert op.ended and s.resolve(op.id) is None
    assert other._tokens is other_tokens and not other.ended
    await s.close()


async def test_an_expired_token_is_not_used():
    clock = Clock()
    s = clocked(Provider(expires_in=300), clock)
    op = await sign_in(s, "op")
    assert op.token()
    assert s.resolve(op.id) is op
    clock.now += 301
    assert op.token() is None
    assert op.status()["valid"] is False
    assert s.resolve(op.id) is None
    await s.close()


async def test_sign_out_tells_the_provider():
    provider = Provider()
    s = session(provider)
    op = await sign_in(s, "op")
    await s.logout(op)
    path, form = provider.calls[-1]
    assert path.endswith("/logout")
    assert form["refresh_token"] == "refresh-1"
    assert op.token() is None


async def test_sign_out_ends_the_session_when_the_provider_is_down():
    provider = Provider()
    s = session(provider)
    op = await sign_in(s, "op")
    provider.down = True
    await s.logout(op)
    assert op.status()["valid"] is False
    assert s.resolve(op.id) is None


async def test_steps_after_sign_in_run_and_cannot_stop_it(caplog):
    s = session(Provider())
    ran = []

    async def good():
        ran.append("good")

    async def bad():
        raise RuntimeError("no")

    s.on_sign_in += [bad, good]
    with caplog.at_level(logging.ERROR):
        status = (await sign_in(s, "op")).status()
    await s.close()
    assert status["valid"] is True
    assert ran == ["good"]
    assert "A step after sign-in failed" in caplog.text


def test_api_and_nothing_secret_in_responses_or_logs(caplog):
    """Two operators sign in, their tokens are refreshed, and they sign out: no body, redirect or backend log line
    holds a token, a code, a verifier, the client's secret or a session's identifier; only the sign-in's cookie holds
    the identifier, and only the sign-out's end-session address the ID token."""
    realm = Realm(expires_in=61)
    s = make_settings(keycloak_url=URL, keycloak_client_id="scorpio", llm_provider="scripted", log_level="DEBUG")
    app = create_app(s, session=KeycloakSession(s, transport=httpx.MockTransport(realm)))
    bodies, secrets = [], [OPERATOR_SECRET]
    with caplog.at_level(logging.DEBUG), TestClient(app) as client:
        assert client.get("/api/auth/config").json() == {"enabled": True, "provider": "Keycloak"}
        assert client.get("/api/auth/status").json()["valid"] is False
        refused = api_sign_in(client, "nobody-known")
        assert refused.headers["location"] == "/?signin_error=failed"
        bodies += [refused.text, refused.headers["location"]]
        cookies = {}
        for name in ("alice", "bob"):
            client.cookies.clear()
            signed_in = api_sign_in(client, name)
            assert signed_in.status_code == 302
            cookies[name] = signed_in.cookies["xana_session"]
            assert cookies[name] not in signed_in.text
            bodies += [signed_in.text, signed_in.headers["location"], client.get("/api/auth/status").text]
            assert client.get("/api/auth/status").json()["user"]["username"] == name
        secrets += [form["code"] for _, form in realm.calls if form.get("grant_type") == "authorization_code"]
        secrets += [form["code_verifier"] for _, form in realm.calls if "code_verifier" in form]
        sessions = {name: app.state.session.resolve(cookie) for name, cookie in cookies.items()}
        first = {name: session.token() for name, session in sessions.items()}
        deadline = time.monotonic() + 5
        while any(session.token() == first[name] for name, session in sessions.items()):
            assert time.monotonic() < deadline, "the tokens were not refreshed"  # about a second after issue
            time.sleep(0.02)
        assert realm.refreshes("alice") and realm.refreshes("bob")
        secrets += [*first.values(), *(session.token() for session in sessions.values()), *cookies.values()]
        secrets += list(realm.owners)  # every refresh token
        for name, cookie in cookies.items():
            client.cookies.clear()
            client.cookies.set("xana_session", cookie)
            bodies.append(client.get("/api/auth/status").text)
            bodies.append(client.get("/api/diagnostics").text)
            id_token = sessions[name]._tokens.id_token
            signed_out = client.post("/api/auth/logout", headers=HEADER)
            assert signed_out.status_code == 200
            # The one token a response holds: the session's ID token, for the provider's end-session page.
            end_session = signed_out.json()["end_session_url"]
            assert end_session.startswith(URL) and query(end_session)["id_token_hint"] == id_token
            bodies.append(end_session.replace(id_token, ""))
            client.cookies.set("xana_session", cookie)
            assert client.get("/api/auth/status").json()["valid"] is False
            gone = client.get("/api/agent/runs")
            assert gone.status_code == 401
            bodies.append(gone.text)
    # The test client's own log lines show the addresses it asked, the code too: they are no line of the backend's.
    backend_lines = [r.getMessage() for r in caplog.records if "http://testserver" not in r.getMessage()]
    everything = "\n".join(bodies + backend_lines)
    for secret in secrets:
        assert secret not in everything


def test_a_restart_has_no_session():
    provider = Provider()
    settings = make_settings(keycloak_url=URL, llm_provider="scripted")
    with TestClient(
        create_app(settings, session=KeycloakSession(settings, transport=httpx.MockTransport(provider)))
    ) as c:
        api_sign_in(c, "op")
        assert c.get("/api/auth/status").json()["valid"] is True
        cookie = c.cookies["xana_session"]
    restarted = create_app(settings, session=KeycloakSession(settings, transport=httpx.MockTransport(provider)))
    with TestClient(restarted, cookies={"xana_session": cookie}) as c:
        assert c.get("/api/auth/status").json()["valid"] is False
        refused = c.get("/api/agent/runs")
        assert (refused.status_code, refused.json()["error"]["kind"]) == (401, "unauthorized")


def test_turned_off_api():
    with TestClient(create_app(make_settings(llm_provider="scripted"))) as client:
        assert client.get("/api/auth/config").json()["enabled"] is False
        assert client.get("/api/auth/login", follow_redirects=False).status_code == 409
        assert client.get("/api/auth/callback", params={"code": "c", "state": "s"}).status_code == 409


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
        if request.url.path.endswith("/certs"):
            return super().__call__(request)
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
async def test_an_unexpected_sign_in_answer_fails_and_keeps_the_session(answer):
    provider = Answering(answer, grant="authorization_code")
    s = session(provider)
    with pytest.raises(SignInFailed) as refused:
        await sign_in(s, "op")
    assert refused.value.kind == "failed"
    assert s.status()["valid"] is False

    good = Provider()
    s = session(good)
    op = await sign_in(s, "op")
    token = op.token()
    task = op._task
    s._transport, s._http = httpx.MockTransport(provider), None
    with pytest.raises(SignInFailed):
        await sign_in(s, "op", replacing=op.id)
    assert op.token() == token and s.resolve(op.id) is op
    assert op._task is task and not task.done()
    assert s.count == 1
    await s.close()


@pytest.mark.parametrize("answer", UNEXPECTED)
async def test_an_unusable_refresh_answer_ends_the_session_at_once(answer, caplog):
    provider = Answering(answer, expires_in=61)
    s = session(provider)
    op = await sign_in(s, "op")
    secret = op.token()
    with caplog.at_level(logging.WARNING):
        await until(lambda: op.token() is None, within=4)
    await asyncio.sleep(0.05)
    refreshes = [c for c in provider.calls if c[1].get("grant_type") == "refresh_token"]
    assert len(refreshes) == 1
    assert "failed a check" in caplog.text
    assert secret not in caplog.text
    await s.logout(op)
    await s.close()


async def test_sign_out_and_close_work_after_a_failed_refresh():
    provider = Answering(UNEXPECTED[0], expires_in=61)
    s = session(provider)
    op = await sign_in(s, "op")
    await until(lambda: len([c for c in provider.calls if c[1].get("grant_type") == "refresh_token"]) >= 1, within=4)
    await s.logout(op)
    assert op.status()["valid"] is False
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


async def test_claims_of_the_wrong_type_are_not_shown():
    s = session(Provider(ifric_factory_id=["f"], ifric_company_id={"a": 1}))
    status = (await sign_in(s, "op")).status()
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


async def test_two_sign_ins_at_once_keep_one_refresh_loop_each():
    provider = Slow(expires_in=300)
    s = slow_session(provider)
    before = {t for t in asyncio.all_tasks()}
    both = asyncio.gather(sign_in(s, "op"), sign_in(s, "op"))
    await until(lambda: provider.waiting >= 2)
    provider.gate.set()
    first, second = await both
    loops = [t for t in asyncio.all_tasks() - before if t.get_coro().__qualname__.endswith("_keep_fresh")]
    assert set(loops) == {first._task, second._task}
    await s.logout(first)
    await s.logout(second)
    assert first._task is None and second._task is None
    assert not [t for t in asyncio.all_tasks() - before if t.get_coro().__qualname__.endswith("_keep_fresh")]


async def test_a_sign_out_during_anothers_sign_in_leaves_the_new_session():
    provider = Slow(expires_in=300)
    s = slow_session(provider)
    provider.gate.set()
    earlier = await sign_in(s, "op")
    provider.gate.clear()
    signing_in = asyncio.create_task(sign_in(s, "op"))
    await until(lambda: provider.waiting >= 2)
    signing_out = asyncio.create_task(s.logout(earlier))
    await asyncio.sleep(0.01)
    provider.gate.set()
    new = await signing_in
    await signing_out
    assert earlier.status()["valid"] is False and earlier._task is None
    assert new.status()["valid"] is True
    await s.close()


async def test_a_refresh_cannot_bring_back_a_signed_out_session():
    provider = Slow(expires_in=61)
    s = slow_session(provider)
    provider.gate.set()
    op = await sign_in(s, "op")
    provider.gate.clear()
    await until(lambda: provider.waiting >= 2, within=4)
    signing_out = asyncio.create_task(s.logout(op))
    await asyncio.sleep(0.01)
    provider.gate.set()
    await signing_out
    assert op.status()["valid"] is False
    assert op.token() is None


async def test_a_replaced_session_is_ended_at_the_provider():
    provider = Provider()
    s = session(provider)
    first = await sign_in(s, "op")
    second = await sign_in(s, "op", replacing=first.id)
    assert unverified(second.token())["n"] == 2
    await s.close()
    ended = [form["refresh_token"] for path, form in provider.calls if path.endswith("/logout")]
    assert ended == ["refresh-1"]


async def test_a_replaced_session_that_shares_the_providers_session_ends_at_the_backend_only():
    # Signing in again in one browser: the provider answers from its own session there (`sid`), without a password.
    # Ending that one at the provider would end the new sign-in's tokens as well.
    provider = Provider()
    provider.claims["sid"] = "the-browsers-provider-session"
    s = session(provider)
    first = await sign_in(s, "op")
    second = await sign_in(s, "op", replacing=first.id)
    assert first.ended and second.valid
    assert not [c for c in provider.calls if c[0].endswith("/logout")]
    await s.logout(second)
    assert len([c for c in provider.calls if c[0].endswith("/logout")]) == 1  # a sign-out still ends it there
    await s.close()


async def test_a_replaced_session_of_another_provider_session_is_ended_at_the_provider():
    provider = Provider()
    provider.claims["sid"] = "one"
    s = session(provider)
    first = await sign_in(s, "op")
    provider.claims["sid"] = "another"
    await sign_in(s, "op", replacing=first.id)
    assert [f["refresh_token"] for path, f in provider.calls if path.endswith("/logout")] == ["refresh-1"]
    await s.close()


async def test_a_failed_sign_in_does_not_end_the_session_at_the_provider():
    provider = Provider()
    s = session(provider)
    op = await sign_in(s, "op")
    with pytest.raises(SignInFailed):
        await sign_in(s, "op", replacing=op.id, challenge="not-the-challenge")
    assert op.status()["valid"] is True
    await s.close()
    assert not [c for c in provider.calls if c[0].endswith("/logout")]


# ── Refusals and limits ─────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("status", "body", "kind"),
    [
        (400, {"error": "invalid_grant", "error_description": "Code not valid"}, "failed"),
        (401, {"error": "invalid_client", "error_description": "Invalid client credentials"}, "failed"),
        (400, {"error": "unauthorized_client"}, "failed"),
        (400, None, "failed"),
        (500, None, "unavailable"),
        (503, {"error": "temporarily_unavailable", "error_description": "Down for maintenance"}, "unavailable"),
    ],
)
async def test_refusals_of_the_exchange_name_no_description(status, body, kind, caplog):
    def answer():
        return httpx.Response(status, json=body) if body else httpx.Response(status, text="<b>no</b>")

    s = session(Answering(answer, grant="authorization_code"))
    with caplog.at_level(logging.DEBUG), pytest.raises(SignInFailed) as refused:
        await sign_in(s, "op")
    assert refused.value.kind == kind
    description = (body or {}).get("error_description")
    assert not description or description not in str(refused.value) + caplog.text
    assert s.count == 0


def test_retries_fill_the_refresh_margin():
    from app.auth import PROVIDER_TIMEOUT_S, REFRESH_MARGIN_S, REFRESH_RETRY_S

    # With the platform's 300-second token: 5 tries over the last minute, as before, bounded by time.
    assert REFRESH_MARGIN_S // REFRESH_RETRY_S == 5
    assert PROVIDER_TIMEOUT_S > make_settings().health_timeout_s


async def test_the_operators_roles_on_the_platforms_client():
    s = session(
        Provider(resource_access={"scorpio": {"roles": ["Factory-Admin"]}, "other": {"roles": ["x"]}}),
        keycloak_client_id="scorpio",
    )
    assert s.client_roles() == []
    op = await sign_in(s, "op")
    assert s.client_id == "scorpio" and op.client_roles() == ["Factory-Admin"]
    with acting_as(op):
        assert s.client_roles() == ["Factory-Admin"]
    assert s.client_roles() == []  # nobody's request
    await s.logout(op)
    assert op.client_roles() == []
    await s.close()


@pytest.mark.parametrize(
    "access",
    [None, {}, {"scorpio": "x"}, {"scorpio": {"roles": "Factory-Admin"}}, {"other": {"roles": ["Factory-Admin"]}}],
)
async def test_no_roles_without_them_on_the_client(access):
    s = session(Provider(**({"resource_access": access} if access is not None else {})))
    op = await sign_in(s, "op")
    assert op.client_roles() == []
    await s.close()


@pytest.mark.parametrize(
    ("roles", "may"),
    [(["Factory-Admin"], True), (["Factory-Reader"], True), (["kms-admin"], False), ([], False)],
)
async def test_the_session_says_whether_the_operator_may_read_the_data(roles, may):
    s = session(Provider(resource_access={"scorpio": {"roles": roles}}), keycloak_client_id="scorpio")
    assert s.status()["may_read_data"] is None  # nobody signed in
    status = (await sign_in(s, "op")).status()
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
    op = await sign_in(s, "op")
    status = op.status()
    assert (status["may_read_data"], status["may_write_data"], op.may_write_data()) == (reads, writes, writes)
    assert status["write_role"] == "Factory-Admin on client scorpio"
    await s.close()


async def test_the_data_rights_of_the_signed_in_operator():
    provider = Provider(sub="operator-1", resource_access={"scorpio": {"roles": ["Factory-Reader"]}})
    s = session(provider, keycloak_client_id="scorpio")
    assert s.data_rights() is None
    op = await sign_in(s, "op")
    assert op.data_rights() == {
        "operator": "operator-1",
        "read": True,
        "write": False,
        "read_role": "Factory-Admin or Factory-Reader on client scorpio",
        "write_role": "Factory-Admin on client scorpio",
    }
    await s.close()


# The right to manage users (tenant-user-management) --------------------------------------------------------------


async def test_a_tenant_superuser_may_manage_users():
    s = session(Provider(realm_access={"roles": ["Tenant-Admin"]}), keycloak_client_id="scorpio")
    op = await sign_in(s, "op")
    status, may = op.status(), op.may_manage_users()
    await s.close()
    assert may is True
    assert (status["may_manage_users"], status["manage_users_role"]) == (True, "realm role Tenant-Admin")


async def test_the_role_on_a_client_does_not_count():
    claims = {"resource_access": {"scorpio": {"roles": ["Tenant-Admin", "Factory-Admin"]}}}
    s = session(Provider(**claims), keycloak_client_id="scorpio")
    op = await sign_in(s, "op")
    status, may = op.status(), op.may_manage_users()
    await s.close()
    assert may is False and status["may_manage_users"] is False


async def test_the_superuser_role_gives_no_data_rights():
    s = session(Provider(realm_access={"roles": ["Tenant-Admin"]}), keycloak_client_id="scorpio")
    status = (await sign_in(s, "op")).status()
    await s.close()
    assert status["may_manage_users"] is True
    assert (status["may_read_data"], status["may_write_data"]) == (False, False)


async def test_the_configured_superuser_role_is_used():
    s = session(Provider(realm_access={"roles": ["Tenant-Admin"]}), tenant_admin_role="Factory-Superuser")
    status = (await sign_in(s, "op")).status()
    await s.close()
    assert (status["may_manage_users"], status["manage_users_role"]) == (False, "realm role Factory-Superuser")


async def test_without_a_signed_in_operator_nobody_may_manage_users():
    s = session(Provider(realm_access={"roles": ["Tenant-Admin"]}))
    assert (s.status()["may_manage_users"], s.status()["manage_users_role"]) == (False, "realm role Tenant-Admin")
    op = await sign_in(s, "op")
    await s.logout(op)
    assert op.may_manage_users() is False and op.status()["may_manage_users"] is False
    await s.close()
