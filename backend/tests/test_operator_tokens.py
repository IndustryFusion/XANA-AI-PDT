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
"""Each request carries the token, and is checked with the roles, of the operator who made it."""

import re
import time

import httpx
from fastapi.testclient import TestClient

from app.auth import MAX_SESSIONS_PER_SUBJECT, KeycloakSession
from app.main import create_app
from tests.conftest import make_settings
from tests.session_support import ADMIN, HEADER, READER, URL, Realm, api_sign_in, unverified
from tests.test_kms import Kube, make

COOKIE = "xana_session"
ENTITY = "urn:ngsi-ld:Machine:m1"


class Broker:
    """A context broker that answers anything and records whose token each request carried."""

    def __init__(self):
        self.seen: list[tuple[str, str, str | None]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        auth = request.headers.get("authorization", "")
        who = unverified(auth.removeprefix("Bearer "))["preferred_username"] if auth else None
        self.seen.append((request.method, request.url.path, who))
        if request.method == "GET" and "/entities/" in request.url.path:
            return httpx.Response(200, json={"id": ENTITY, "type": "Machine"})
        if request.method == "GET":
            return httpx.Response(200, json=[])
        return httpx.Response(204)


class History:
    def __init__(self):
        self.seen: list[str | None] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        auth = request.headers.get("authorization", "")
        self.seen.append(unverified(auth.removeprefix("Bearer "))["preferred_username"] if auth else None)
        return httpx.Response(200, json=[])


def make_app(realm=None, **settings):
    configured = make_settings(
        keycloak_url=URL,
        keycloak_client_id="scorpio",
        llm_provider="scripted",
        ngsi_url="http://broker.test",
        pgrest_url="http://pgrest.test",
        **settings,
    )
    app = create_app(configured, session=KeycloakSession(configured, transport=httpx.MockTransport(realm or Realm())))
    app.state.broker._transport = httpx.MockTransport(broker := Broker())
    app.state.attribute_history._transport = httpx.MockTransport(history := History())
    app.state.fake_broker, app.state.fake_history = broker, history
    return app


def signed_in(client, *names):
    cookies = {}
    for name in names:
        client.cookies.clear()
        answer = api_sign_in(client, name)
        assert answer.status_code == 302 and "signin_error" not in answer.headers["location"]
        cookies[name] = answer.cookies[COOKIE]
    return cookies


def use(client, cookie):
    client.cookies.clear()
    client.cookies.set(COOKIE, cookie)


def test_two_operators_reach_the_broker_with_their_own_tokens():
    app = make_app()
    with TestClient(app) as client:
        cookies = signed_in(client, "alice", "bob")
        for name in ("alice", "bob", "alice"):
            use(client, cookies[name])
            before = len(app.state.fake_history.seen)
            assert client.get(f"/api/ngsi/entities/{ENTITY}").status_code == 200
            assert client.get("/api/ngsi/history", params={"entity_id": ENTITY, "attribute": "a"}).status_code == 200
            history = app.state.fake_history.seen[before:]
            assert history and set(history) == {name}
        reads = [who for method, path, who in app.state.fake_broker.seen if path.endswith(ENTITY)]
        assert reads == ["alice", "bob", "alice"]


def test_a_readers_change_is_refused_while_an_administrator_is_signed_in_elsewhere():
    app = make_app()
    with TestClient(app) as client:
        cookies = signed_in(client, "alice", "bob")  # alice: Factory-Admin, bob: Factory-Reader
        use(client, cookies["bob"])
        refused = client.patch(f"/api/ngsi/entities/{ENTITY}/attrs", json={"a": 1}, headers=HEADER)
        assert refused.status_code == 403
        assert refused.json()["error"]["kind"] == "unauthorized"
        assert "Factory-Admin on client scorpio" in refused.json()["error"]["message"]
        assert not [seen for seen in app.state.fake_broker.seen if seen[0] != "GET"]
        use(client, cookies["alice"])
        changed = client.delete(f"/api/ngsi/entities/{ENTITY}", headers=HEADER)
        assert changed.status_code == 204
        assert [who for method, _, who in app.state.fake_broker.seen if method == "DELETE"] == ["alice"]


def test_a_kms_deploy_by_an_operator_without_the_role_creates_no_job(tmp_path):
    (tmp_path / "token").write_text("sa-token")
    realm = Realm(alice=ADMIN, bob=READER)  # only alice has kms-admin
    app = make_app(realm, kms_deploy_enabled=True)
    kube = Kube()
    with TestClient(app) as client:
        app.state.kms = make(kube=kube, session=app.state.session, token_dir=tmp_path)
        cookies = signed_in(client, "alice", "bob")
        body = {"target": "validation", "action": "undeploy", "dry_run": True}
        use(client, cookies["bob"])
        assert client.get("/api/kms").json()["may_deploy"] is False
        refused = client.post("/api/kms/actions", json=body, headers=HEADER)
        assert (refused.status_code, refused.json()["error"]["kind"]) == (403, "unauthorized")
        assert "kms-admin" in refused.json()["error"]["message"]
        assert kube.jobs == []
        use(client, cookies["alice"])
        assert client.get("/api/kms").json()["may_deploy"] is True
        started = client.post("/api/kms/actions", json=body, headers=HEADER)
        assert started.status_code == 200, started.text
        assert started.json()["requested_by"] == "alice"
        assert len(kube.jobs) == 1


def test_contexts_are_changed_with_the_requesting_operators_roles():
    app = make_app()
    with TestClient(app) as client:
        cookies = signed_in(client, "alice", "bob")
        use(client, cookies["bob"])
        assert client.get("/api/ngsi/contexts/risks", params={"url": "https://example.org/c"}).status_code == 403
        use(client, cookies["alice"])
        assert client.get("/api/ngsi/contexts/risks", params={"url": "https://example.org/c"}).status_code == 200


def test_nothing_reaches_the_broker_with_an_operators_token_outside_a_request():
    app = make_app()
    with TestClient(app) as client:
        signed_in(client, "alice")
        assert app.state.session.token() is None
        assert app.state.broker.headers().get("Authorization") is None


def _api_routes(app):
    for path, operations in app.openapi()["paths"].items():
        if path.startswith("/api"):
            for method in sorted(operations):
                yield method.upper(), re.sub(r"\{[^}]+\}", "x", path)


OPEN = {
    ("GET", "/api/auth/config"),
    ("GET", "/api/auth/status"),
    ("GET", "/api/auth/login"),
    ("GET", "/api/auth/callback"),
}


def test_a_request_without_a_cookie_reaches_no_platform_service(monkeypatch):
    """Every route under /api but the open ones: refused before anything is read or written anywhere."""
    app = make_app()
    calls = []
    app.state.ontology._transport = httpx.MockTransport(lambda request: calls.append(request) or httpx.Response(200))

    async def anywhere(self, request):  # any other call the backend makes over the network
        calls.append(request)
        return httpx.Response(503)

    with TestClient(app) as client:
        signed_in(client, "alice")
        client.cookies.clear()
        monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", anywhere)
        routes = [route for route in _api_routes(app) if route not in OPEN]
        assert len(routes) > 60
        for method, path in routes:
            answer = client.request(method, path, headers=HEADER, json={})
            assert answer.status_code == 401, (method, path)
        assert app.state.fake_broker.seen == []
        assert app.state.fake_history.seen == []
        assert calls == []


def test_a_session_ended_by_failed_refreshes_is_refused_at_its_next_request():
    realm = Realm(expires_in=61)
    configured = make_settings(keycloak_url=URL, keycloak_client_id="scorpio", llm_provider="scripted")
    app = create_app(
        configured, session=KeycloakSession(configured, transport=httpx.MockTransport(realm), retry_s=0.01)
    )
    app.state.broker._transport = httpx.MockTransport(broker := Broker())
    with TestClient(app) as client:
        cookies = signed_in(client, "alice", "bob")
        realm.failing.add("alice")
        alices = app.state.session.resolve(cookies["alice"])
        deadline = time.monotonic() + 5
        while not alices.ended:
            assert time.monotonic() < deadline, "alice's session never ended"
            time.sleep(0.02)
        use(client, cookies["alice"])
        refused = client.get(f"/api/ngsi/entities/{ENTITY}")
        assert (refused.status_code, refused.json()["error"]["kind"]) == (401, "unauthorized")
        assert broker.seen == []
        use(client, cookies["bob"])
        assert client.get(f"/api/ngsi/entities/{ENTITY}").status_code == 200
        assert [who for _, _, who in broker.seen] == ["bob"]


def test_the_session_ended_by_the_limit_per_operator_is_refused_at_its_next_request():
    app = make_app(Realm(alice=ADMIN, bob=READER))
    with TestClient(app) as client:
        cookies = signed_in(client, "alice", "bob")
        for _ in range(MAX_SESSIONS_PER_SUBJECT):
            signed_in(client, "alice")  # alice's first session is now her least recently used, and ends
        assert app.state.session.count == MAX_SESSIONS_PER_SUBJECT + 1
        use(client, cookies["alice"])
        refused = client.get(f"/api/ngsi/entities/{ENTITY}")
        assert (refused.status_code, refused.json()["error"]["kind"]) == (401, "unauthorized")
        assert app.state.fake_broker.seen == []
        use(client, cookies["bob"])
        assert client.get(f"/api/ngsi/entities/{ENTITY}").status_code == 200


def test_each_operator_sees_their_own_rights_in_the_session_status():
    app = make_app()
    with TestClient(app) as client:
        cookies = signed_in(client, "alice", "bob")
        expected = {"alice": (True, True), "bob": (True, False)}
        for name in ("alice", "bob", "alice"):
            use(client, cookies[name])
            status = client.get("/api/auth/status").json()
            assert status["user"]["username"] == name
            assert (status["may_read_data"], status["may_write_data"]) == expected[name]
