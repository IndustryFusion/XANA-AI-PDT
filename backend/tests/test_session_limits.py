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
"""The limits on a session's life: idle and absolute, enforced by the backend itself (gh-36-operator-sessions,
decision 8).

The store's clock is a fake one; tokens last far longer than the limits, so that only the limits end a session.
"""

import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.api import ngsi
from app.auth import KeycloakSession
from app.config import ConfigError, load_settings
from app.main import create_app
from tests.conftest import make_settings
from tests.session_support import ADMIN, READER, URL, Realm, api_sign_in, until
from tests.session_support import sign_in as store_sign_in

IDLE, MAX = 100, 250
LIMITS = {"session_idle_timeout_s": IDLE, "session_max_lifespan_s": MAX}
COOKIE = "xana_session"
# A route that needs a session, and nothing else of the test setup.
ROUTE = "/api/ngsi/subscription-health"


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def limited(realm: Realm, clock: Clock, **settings) -> KeycloakSession:
    configured = make_settings(keycloak_url=URL, keycloak_client_id="scorpio", **(LIMITS | settings))
    return KeycloakSession(configured, transport=httpx.MockTransport(realm), clock=clock, retry_s=0.01)


# Settings ----------------------------------------------------------------------------------------------------------


def test_the_defaults_are_the_platform_realms():
    s = load_settings(_env_file=None)
    assert (s.session_idle_timeout_s, s.session_max_lifespan_s) == (28800, 86400)


@pytest.mark.parametrize("variable", ["SESSION_IDLE_TIMEOUT_S", "SESSION_MAX_LIFESPAN_S"])
@pytest.mark.parametrize("value", ["0", "-5"])
def test_zero_or_negative_is_refused_naming_the_setting(monkeypatch, variable, value):
    monkeypatch.setenv(variable, value)
    with pytest.raises(ConfigError) as error:
        load_settings(_env_file=None)
    assert variable in str(error.value)


def test_idle_above_the_maximum_is_refused_naming_both(monkeypatch):
    monkeypatch.setenv("SESSION_IDLE_TIMEOUT_S", "7200")
    monkeypatch.setenv("SESSION_MAX_LIFESPAN_S", "3600")
    with pytest.raises(ConfigError) as error:
        load_settings(_env_file=None)
    assert "SESSION_IDLE_TIMEOUT_S" in str(error.value) and "SESSION_MAX_LIFESPAN_S" in str(error.value)


def test_idle_equal_to_the_maximum_is_allowed(monkeypatch):
    monkeypatch.setenv("SESSION_IDLE_TIMEOUT_S", "3600")
    monkeypatch.setenv("SESSION_MAX_LIFESPAN_S", "3600")
    assert load_settings(_env_file=None).session_idle_timeout_s == 3600


# The store -----------------------------------------------------------------------------------------------------------


async def test_an_idle_session_ends_and_the_provider_is_told():
    realm, clock = Realm(expires_in=10_000), Clock()
    s = limited(realm, clock)
    op = await store_sign_in(s, "alice")
    refresh = next(token for token, user in realm.owners.items() if user == "alice")
    clock.now += IDLE + 1
    assert s.resolve(op.id) is None
    assert s.ended_reason(op.id) == "session_idle"
    assert op.ended and op.token() is None
    await until(lambda: refresh in realm.ended())
    assert s.count == 0
    await s.close()


async def test_a_request_resets_the_idle_time():
    clock = Clock()
    s = limited(Realm(expires_in=10_000), clock, session_max_lifespan_s=1000)
    op = await store_sign_in(s, "alice")
    clock.now += IDLE - 10
    assert s.resolve(op.id) is op  # a request: activity
    clock.now += IDLE - 10
    assert s.resolve(op.id) is op  # 180 s after sign-in, 90 s after the last request
    clock.now += IDLE + 1
    assert s.resolve(op.id) is None
    assert s.ended_reason(op.id) == "session_idle"
    await s.close()


async def test_the_status_is_no_activity():
    clock = Clock()
    s = limited(Realm(expires_in=10_000), clock)
    op = await store_sign_in(s, "alice")
    for _ in range(IDLE // 20):
        clock.now += 20
        assert s.resolve(op.id, active=False) is op  # the UI's status check, every 20 s here
    clock.now += 1
    assert s.resolve(op.id, active=False) is None
    assert s.ended_reason(op.id) == "session_idle"
    await s.close()


async def test_the_absolute_limit_ends_a_busy_session():
    clock = Clock()
    s = limited(Realm(expires_in=10_000), clock)
    op = await store_sign_in(s, "alice")
    while clock.now + 50 < 1000 + MAX:
        clock.now += 50
        assert s.resolve(op.id) is op
    clock.now = 1000 + MAX + 1
    assert s.resolve(op.id) is None
    assert s.ended_reason(op.id) == "session_expired"
    await s.close()


async def test_a_limit_ends_only_that_session():
    clock = Clock()
    s = limited(Realm(expires_in=10_000), clock)
    alice = await store_sign_in(s, "alice")
    clock.now += 50
    bob = await store_sign_in(s, "bob")
    clock.now += 60  # alice idle 110 s, bob 60 s
    assert s.resolve(alice.id) is None
    assert s.resolve(bob.id) is bob and bob.token()
    await s.close()


async def test_the_background_refresh_stops_once_idle_and_ends_the_session():
    # A token for 61 s is refreshed after about a second of real time; the fake clock then jumps beyond the idle time.
    realm, clock = Realm(expires_in=61), Clock()
    s = limited(realm, clock)
    op = await store_sign_in(s, "alice")
    await until(lambda: realm.refreshes("alice") >= 1)
    clock.now += IDLE + 1
    await until(lambda: op.ended, within=5)  # without any request
    refreshes = realm.refreshes("alice")
    assert s.ended_reason(op.id) == "session_idle"
    assert realm.ended()  # the provider was told
    await asyncio.sleep(1.2)
    assert realm.refreshes("alice") == refreshes
    await s.close()


async def test_the_status_says_when_the_limits_are_reached():
    clock = Clock()
    s = limited(Realm(expires_in=10_000), clock)
    op = await store_sign_in(s, "alice")
    clock.now += 30
    status = op.status()
    assert (status["session_idle_expires_in_s"], status["session_expires_in_s"]) == (IDLE - 30, MAX - 30)
    assert s.no_session()["ended"] is None
    await s.close()


# The API -------------------------------------------------------------------------------------------------------------


def make_app(realm=None, clock=None, **settings):
    configured = make_settings(
        keycloak_url=URL, keycloak_client_id="scorpio", llm_provider="scripted", **(LIMITS | settings)
    )
    transport = httpx.MockTransport(realm or Realm(expires_in=10_000))
    return create_app(configured, session=KeycloakSession(configured, transport=transport, clock=clock))


def sign_in(client, name):
    client.cookies.clear()
    answer = api_sign_in(client, name)
    assert answer.status_code == 302 and "signin_error" not in answer.headers["location"], answer.headers
    return answer.cookies[COOKIE]


def use(client, cookie):
    client.cookies.clear()
    client.cookies.set(COOKIE, cookie)


def cleared(answer) -> bool:
    headers = [v for k, v in answer.headers.multi_items() if k == "set-cookie" and v.startswith(f"{COOKIE}=")]
    return bool(headers) and ("Max-Age=0" in headers[0] or "expires=Thu, 01 Jan 1970" in headers[0])


@pytest.mark.parametrize(
    ("advance", "reason", "words"),
    [(IDLE + 1, "session_idle", "without activity"), (None, "session_expired", "after you signed in")],
)
def test_the_next_request_is_refused_with_the_reason_and_clears_the_cookie(advance, reason, words):
    clock = Clock()
    app = make_app(clock=clock)
    with TestClient(app) as client:
        cookie = sign_in(client, "alice")
        use(client, cookie)
        if advance is None:  # busy all the time, until the absolute limit
            while clock.now + 50 < 1000 + MAX:
                clock.now += 50
                assert client.get(ROUTE).status_code == 200
            clock.now = 1000 + MAX + 1
        else:
            clock.now += advance
        answer = client.get(ROUTE)
        assert answer.status_code == 401
        error = answer.json()["error"]
        assert error["kind"] == "unauthorized" and error["details"]["reason"] == reason
        assert words in error["message"] and "Sign in again" in error["message"]
        assert cleared(answer)


def test_a_cookie_of_no_session_is_refused_and_cleared():
    app = make_app(clock=Clock())
    with TestClient(app) as client:
        use(client, "no-such-session")
        answer = client.get(ROUTE)
        assert answer.status_code == 401
        assert "details" not in answer.json()["error"]
        assert cleared(answer)


def test_status_polling_keeps_no_session_alive_and_then_tells_why():
    clock = Clock()
    app = make_app(clock=clock)
    with TestClient(app) as client:
        use(client, sign_in(client, "alice"))
        assert client.get(ROUTE).status_code == 200
        for _ in range(IDLE // 25):
            clock.now += 25
            status = client.get("/api/auth/status").json()
            assert status["valid"] is True
        assert status["session_idle_expires_in_s"] == 0
        clock.now += 1
        status = client.get("/api/auth/status").json()
        assert status["valid"] is False and status["ended"] == {"reason": "session_idle", "after_s": IDLE}


def test_requests_keep_the_session_alive():
    clock = Clock()
    app = make_app(clock=clock, session_max_lifespan_s=1000)
    with TestClient(app) as client:
        use(client, sign_in(client, "alice"))
        for _ in range(4):
            clock.now += IDLE - 1
            assert client.get(ROUTE).status_code == 200
        assert client.get("/api/auth/status").json()["session_idle_expires_in_s"] == IDLE


def test_opening_a_websocket_is_activity():
    clock = Clock()
    app = make_app(clock=clock)
    with TestClient(app) as client:
        cookie = sign_in(client, "alice")
        use(client, cookie)
        clock.now += IDLE - 10
        with client.websocket_connect("/api/ngsi/ws", headers={"origin": "http://testserver"}):
            pass
        clock.now += IDLE - 10
        assert client.get("/api/auth/status").json()["valid"] is True


SERVICE = {"keycloak_service_client_id": "xana", "keycloak_service_client_secret": "service-secret"}


def test_a_limit_closes_the_operators_live_stream_with_4401_and_not_anothers():
    from tests.test_live_updates import _next_change, notification

    # Tokens for 61 s: the background refresh wakes about every second, and finds the limit without a request.
    clock = Clock()
    app = make_app(Realm(expires_in=61, alice=ADMIN, bob=READER), clock=clock, **SERVICE)
    with TestClient(app) as client:
        alice = sign_in(client, "alice")
        clock.now += 50
        bob = sign_in(client, "bob")
        use(client, alice)
        alices = client.websocket_connect(
            "/api/ngsi/ws", headers={"origin": "http://testserver"}
        )  # alice's activity at 1050
        use(client, bob)
        bobs = client.websocket_connect("/api/ngsi/ws", headers={"origin": "http://testserver"})
        with alices as alices, bobs as bobs:
            app.state.live.deliver(notification("urn:a"))
            assert _next_change(alices)["entity_id"] == "urn:a"
            assert _next_change(bobs)["entity_id"] == "urn:a"
            clock.now = 1100  # within the 61 s of bob's token
            assert client.get(ROUTE).status_code == 200  # bob's activity
            clock.now = 1050 + IDLE + 1  # alice idle, no request of hers arrives
            with pytest.raises(WebSocketDisconnect) as closed:
                _next_change(alices)
            assert closed.value.code == ngsi.SESSION_ENDED_CODE == 4401
            app.state.live.deliver(notification("urn:b"))
            assert _next_change(bobs)["entity_id"] == "urn:b"
        assert app.state.session.ended_reason(alice) == "session_idle"
