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
"""The session cookie, the sign-out of one operator, the routes that need a session, and the request header."""

import re

import httpx
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.api.operator import NO_HEADER, NO_SESSION
from app.auth import KeycloakSession
from app.main import create_app
from tests.conftest import make_settings
from tests.session_support import HEADER, URL, Realm, api_sign_in

COOKIE = "xana_session"
ORIGIN = {"origin": "http://testserver"}
OPEN = {
    ("GET", "/api/auth/config"),
    ("GET", "/api/auth/status"),
    ("GET", "/api/auth/login"),
    ("GET", "/api/auth/callback"),
}


def make_app(realm=None, **settings):
    configured = make_settings(keycloak_url=URL, keycloak_client_id="scorpio", llm_provider="scripted", **settings)
    return create_app(configured, session=KeycloakSession(configured, transport=httpx.MockTransport(realm or Realm())))


def sign_in(client, name, **headers):
    client.cookies.clear()
    answer = api_sign_in(client, name, headers=headers or None)
    assert answer.status_code == 302 and "signin_error" not in answer.headers["location"], answer.headers
    return answer


def use(client, cookie):
    client.cookies.clear()
    if cookie:
        client.cookies.set(COOKIE, cookie)


def cookie_attributes(answer, name=COOKIE):
    header = next(v for k, v in answer.headers.multi_items() if k == "set-cookie" and v.startswith(f"{name}="))
    name_value, *attributes = [part.strip() for part in header.split(";")]
    return name_value.split("=", 1)[1], {
        a.split("=")[0].lower(): (a.split("=", 1)[1] if "=" in a else True) for a in attributes
    }


# The cookie ------------------------------------------------------------------------------------------------------


def test_sign_in_over_plain_http_sets_an_httponly_strict_cookie_without_secure():
    app = make_app()
    with TestClient(app) as client:
        answer = sign_in(client, "alice")
        value, attributes = cookie_attributes(answer)
        assert attributes["httponly"] is True
        assert attributes["samesite"].lower() == "strict"
        assert attributes["path"] == "/"
        assert "secure" not in attributes
        session = app.state.session.resolve(value)
        assert session is not None and session.username == "alice"
        assert value != session.token() and session.token() not in answer.headers["set-cookie"]
        assert "alice" not in value and "Factory" not in value
        assert answer.headers["location"] == "/"
        assert client.get("/api/auth/status").json()["user"]["username"] == "alice"


HTTPS = "https://xana.example.org"
HOST_COOKIE = "__Host-xana_session"


@pytest.mark.parametrize("forwarded", [None, "http", "https"])
def test_an_https_public_url_gives_the_host_prefixed_secure_cookie_whatever_is_forwarded(forwarded):
    app = make_app(public_url=HTTPS)
    with TestClient(app, base_url=HTTPS) as client:
        headers = {"X-Forwarded-Proto": forwarded} if forwarded else {}
        answer = sign_in(client, "alice", **headers)
        value, attributes = cookie_attributes(answer, HOST_COOKIE)
        assert attributes["secure"] is True and attributes["httponly"] is True
        assert attributes["samesite"].lower() == "strict" and attributes["path"] == "/"
        assert "domain" not in attributes
        assert not any(v.startswith(f"{COOKIE}=") for k, v in answer.headers.multi_items() if k == "set-cookie")
        assert app.state.session.resolve(value).username == "alice"
        assert client.get("/api/agent/runs").status_code != 401


def test_a_forwarded_https_changes_nothing_for_a_plain_http_public_url():
    with TestClient(make_app()) as client:
        _, attributes = cookie_attributes(sign_in(client, "alice", **{"X-Forwarded-Proto": "https"}))
        assert "secure" not in attributes and attributes["httponly"] is True


def test_the_cookie_of_the_other_scheme_is_no_session():
    app = make_app(public_url=HTTPS)
    with TestClient(app, base_url=HTTPS) as client:
        value, _ = cookie_attributes(sign_in(client, "alice"), HOST_COOKIE)
        client.cookies.clear()
        client.cookies.set(COOKIE, value)  # a valid session's identifier, under the plain name
        answer = client.get("/api/agent/runs")
        assert answer.status_code == 401
        assert client.get("/api/auth/status").json()["valid"] is False


def test_sign_out_clears_the_cookie_of_its_scheme():
    with TestClient(make_app(public_url=HTTPS), base_url=HTTPS) as client:
        sign_in(client, "alice")
        answer = client.post("/api/auth/logout", headers=HEADER)
        value, attributes = cookie_attributes(answer, HOST_COOKIE)
        assert value in ("", '""') and attributes["max-age"] == "0" and attributes["secure"] is True
        assert answer.headers["cache-control"] == "no-store"


def test_session_identifiers_are_256_bits_and_never_repeat():
    app = make_app(realm=Realm(**{f"user{n}": {} for n in range(40)}))
    with TestClient(app) as client:
        values = {cookie_attributes(sign_in(client, f"user{n}"))[0] for n in range(40)}
    assert len(values) == 40
    assert all(len(value) == 43 for value in values)  # 32 bytes, base64url without padding


def test_a_failed_sign_in_sets_no_session_cookie():
    with TestClient(make_app()) as client:
        answer = api_sign_in(client, "nobody-known")
        assert answer.headers["location"] == "/?signin_error=failed"
        assert not any(v.startswith(f"{COOKIE}=") for k, v in answer.headers.multi_items() if k == "set-cookie")


def test_sign_out_clears_the_cookie():
    with TestClient(make_app()) as client:
        sign_in(client, "alice")
        answer = client.post("/api/auth/logout", headers=HEADER)
        assert answer.status_code == 200 and answer.json()["end_session_url"].startswith(URL)
        value, attributes = cookie_attributes(answer)
        assert value in ("", '""') and attributes["max-age"] == "0" and attributes["path"] == "/"
        assert COOKIE not in client.cookies
        assert client.get("/api/auth/status").json()["valid"] is False


def test_signing_in_again_in_one_browser_ends_its_earlier_session():
    realm = Realm()
    app = make_app(realm)
    with TestClient(app) as client:
        first = sign_in(client, "alice").cookies[COOKIE]
        use(client, first)
        second = api_sign_in(client, "bob")
        assert second.cookies[COOKIE] != first
        assert app.state.session.resolve(first) is None
        assert realm.ended() == ["refresh-alice-1"]
        use(client, second.cookies[COOKIE])
        assert client.get("/api/auth/status").json()["user"]["username"] == "bob"


# Sign-out of one operator -------------------------------------------------------------------------------------


def test_sign_out_ends_only_the_callers_session():
    realm = Realm()
    app = make_app(realm)
    with TestClient(app) as client:
        alice = sign_in(client, "alice").cookies[COOKIE]
        bob = sign_in(client, "bob").cookies[COOKIE]
        bobs = app.state.session.resolve(bob)
        bobs_token = bobs.token()
        use(client, alice)
        assert client.post("/api/auth/logout", headers=HEADER).status_code == 200
        assert realm.ended() == ["refresh-alice-1"]
        # Bob stays signed in, with his token.
        use(client, bob)
        status = client.get("/api/auth/status").json()
        assert status["valid"] is True and status["user"]["username"] == "bob"
        assert app.state.session.resolve(bob) is bobs and bobs.token() == bobs_token
        assert client.get("/api/ngsi/subscription-health").status_code == 200
        # Alice's old cookie is refused.
        use(client, alice)
        refused = client.get("/api/ngsi/subscription-health")
        assert (refused.status_code, refused.json()["error"]) == (401, {"kind": "unauthorized", "message": NO_SESSION})
        assert client.post("/api/auth/logout", headers=HEADER).status_code == 401


@pytest.mark.parametrize("stale", ["ended", "unknown"])
def test_a_sign_out_with_a_stale_cookie_is_refused_and_clears_the_cookie(stale):
    """The cookie of a session that ended, or one this backend never made, is refused as any request with it is (spec:
    "A cookie after sign-out"), and the browser is told to drop it."""
    realm = Realm()
    app = make_app(realm)
    with TestClient(app) as client:
        bob = sign_in(client, "bob").cookies[COOKIE]
        alice = sign_in(client, "alice").cookies[COOKIE]
        if stale == "ended":
            assert client.post("/api/auth/logout", headers=HEADER).status_code == 200
        use(client, alice if stale == "ended" else "not-a-session")
        ended_before = realm.ended()
        answer = client.post("/api/auth/logout", headers=HEADER)
        assert (answer.status_code, answer.json()["error"]) == (401, {"kind": "unauthorized", "message": NO_SESSION})
        value, attributes = cookie_attributes(answer)
        assert value in ("", '""') and attributes["max-age"] == "0" and attributes["path"] == "/"
        assert attributes["httponly"] is True and attributes["samesite"].lower() == "strict"
        assert realm.ended() == ended_before  # nothing more to end at the provider
        assert app.state.session.resolve(bob) is not None


def test_a_sign_out_with_a_stale_cookie_and_without_the_header_changes_nothing():
    with TestClient(make_app()) as client:
        use(client, "not-a-session")
        answer = client.post("/api/auth/logout")
        # No session: refused as any request without one, and the dead cookie cleared; nothing else happens.
        assert answer.status_code == 401 and answer.json()["error"]["message"] == NO_SESSION


def test_sign_out_with_the_provider_down_still_ends_the_session():
    realm = Realm()
    app = make_app(realm)
    with TestClient(app) as client:
        alice = sign_in(client, "alice").cookies[COOKIE]
        realm.down = True
        assert client.post("/api/auth/logout", headers=HEADER).status_code == 200
        assert app.state.session.resolve(alice) is None


# Which routes need a session ------------------------------------------------------------------------------------


def _path(template):
    return re.sub(r"\{[^}]+\}", "x", template)


def _api_routes(app):
    """Every HTTP route under `/api`, from the route table as the schema lists it."""
    for path, operations in app.openapi()["paths"].items():
        if path.startswith("/api"):
            for method in sorted(operations):
                yield method.upper(), path


def test_every_api_route_but_the_open_ones_refuses_a_request_without_a_session():
    app = make_app()
    routes = list(_api_routes(app))
    assert len(routes) > 60 and OPEN <= set(routes)
    with TestClient(app) as client:
        for method, template in routes:
            if (method, template) in OPEN:
                continue
            answer = client.request(method, _path(template), headers=HEADER)
            assert answer.status_code == 401, (method, template, answer.status_code)
            assert answer.json()["error"] == {"kind": "unauthorized", "message": NO_SESSION}, (method, template)
        # Without the header too: the session is checked first.
        assert client.post("/api/agent/run", json={"machine_id": "m", "issue": "i"}).status_code == 401


def test_the_open_routes_answer_without_a_session():
    with TestClient(make_app()) as client:
        assert client.get("/api/auth/config").json() == {"enabled": True, "provider": "Keycloak"}
        assert client.get("/api/auth/status").json()["valid"] is False
        assert client.get("/api/auth/login", follow_redirects=False).status_code == 302
        answer = client.get("/api/auth/callback", params={"code": "c", "state": "s"}, follow_redirects=False)
        assert (answer.status_code, answer.headers["location"]) == (302, "/?signin_error=state")


@pytest.mark.parametrize("path", ["/api/ngsi/ws", "/ws/run/some-run"])
def test_the_streams_refuse_a_socket_without_a_session(path):
    with TestClient(make_app()) as client:
        with pytest.raises(WebSocketDisconnect) as refused, client.websocket_connect(path, headers=ORIGIN) as socket:
            socket.receive_json()
        assert refused.value.code == 4401
        client.cookies.set(COOKIE, "not-a-session")
        with pytest.raises(WebSocketDisconnect), client.websocket_connect(path, headers=ORIGIN) as socket:
            socket.receive_json()


def test_the_run_stream_opens_with_a_session():
    with TestClient(make_app()) as client:
        sign_in(client, "alice")
        with client.websocket_connect("/ws/run/no-such-run", headers=ORIGIN) as socket:
            # Past the session check: the run manager answers (here: the memory database is not reachable).
            assert socket.receive_json()["type"] == "error"


def test_webhooks_the_deployers_routes_and_healthz_keep_their_own_checks():
    secret = "the-webhook-secret"
    with TestClient(make_app(event_webhook_secret=secret, kms_deploy_enabled=True)) as client:
        assert client.get("/healthz").json() == {"status": "ok"}
        # No cookie, no header: the webhook's own secret decides.
        refused = client.post("/events/ngsi", json={"data": []})
        assert refused.status_code == 401 and refused.json()["error"]["message"] != NO_SESSION
        accepted = client.post("/events/ngsi", json={"data": []}, headers={"Authorization": f"Bearer {secret}"})
        assert accepted.status_code == 202
        alert = client.post(
            "/events/alert", json={"text": "not an alert"}, headers={"Authorization": f"Bearer {secret}"}
        )
        assert alert.json()["error"]["kind"] == "invalid"  # past the secret, read as an alert
        deployer = client.get("/internal/kms/packages/sha256:abc")
        assert deployer.status_code in (401, 403) and deployer.json()["error"]["message"] != NO_SESSION


def test_with_sign_in_off_nothing_is_refused_for_want_of_a_session():
    app = create_app(make_settings(llm_provider="scripted"))
    with TestClient(app, raise_server_exceptions=False) as client:
        for method, template in _api_routes(app):
            if template in ("/api/agent/run", "/api/ngsi/delete-by-types", "/api/ngsi/import/fetch"):
                continue  # these would act; that they pass the check is shown below
            answer = client.request(method, _path(template))
            assert answer.status_code not in (401, 403) or NO_SESSION not in answer.text, (method, template)
            assert NO_HEADER not in answer.text, (method, template)
        assert client.get("/api/auth/status").json()["valid"] is False
        assert client.post("/api/auth/logout").json() == {"end_session_url": None}
        # A change without the header and without a session passes the checks (and fails later, here for the model).
        started = client.post("/api/agent/run", json={"machine_id": "m", "issue": "i"})
        assert started.status_code not in (401, 403)
        with client.websocket_connect("/api/ngsi/ws") as socket:
            socket.close()


# The request header -------------------------------------------------------------------------------------------


def test_a_change_without_the_header_is_forbidden_and_changes_nothing():
    realm = Realm()
    app = make_app(realm)
    with TestClient(app) as client:
        alice = sign_in(client, "alice").cookies[COOKIE]
        use(client, alice)
        for method, path in [
            ("POST", "/api/agent/run"),
            ("POST", "/api/auth/logout"),
            ("PATCH", "/api/ngsi/entities/urn:x/attrs"),
            ("DELETE", "/api/kms/packages/sha256:abc"),
            ("PUT", "/api/alerta/alert/a/action"),
        ]:
            answer = client.request(method, path, json={})
            assert answer.status_code == 403, (method, path)
            assert answer.json()["error"] == {"kind": "forbidden", "message": NO_HEADER}
        wrong = client.post("/api/auth/logout", headers={"X-XANA-Request": "yes"})
        assert wrong.status_code == 403
        # The sign-out was refused, so the session goes on.
        assert app.state.session.resolve(alice) is not None
        assert client.get("/api/auth/status").json()["valid"] is True


def test_the_sign_in_is_a_navigation_without_the_header():
    """The sign-in's start and return are browser navigations: no header, the state bound to the cookie instead."""
    with TestClient(make_app()) as client:
        answer = api_sign_in(client, "alice")
        assert answer.status_code == 302 and answer.cookies[COOKIE]


def test_reads_need_no_header():
    with TestClient(make_app()) as client:
        sign_in(client, "alice")
        assert client.get("/api/ngsi/subscription-health").status_code == 200
        assert client.head("/api/auth/status").status_code in (200, 405)


def test_the_live_stream_still_checks_the_origin():
    with TestClient(make_app()) as client:
        sign_in(client, "alice")
        with (
            pytest.raises(WebSocketDisconnect) as refused,
            client.websocket_connect("/api/ngsi/ws", headers={"Origin": "https://evil.example"}) as socket,
        ):
            socket.receive_json()
        assert refused.value.code == 4403
