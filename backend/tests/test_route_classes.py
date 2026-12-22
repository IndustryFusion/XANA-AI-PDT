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
"""Each route's class, as code (gh-36-operator-sessions, decision 13): the route table, the roles each class needs,
a refusal before the route does anything, safe reads, no CORS, and the streams' origin (decision 4)."""

from __future__ import annotations

import re
from typing import Any

import httpx
import pytest
from fastapi.routing import APIRoute, APIWebSocketRoute
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.api.operator import CLASSES, Operator, access_class, public_origin
from app.auth import KeycloakSession
from app.main import create_app
from tests.conftest import make_settings
from tests.session_support import ADMIN, HEADER, NOBODY, READER, URL, Realm, api_sign_in

ORIGIN = {"origin": "http://testserver"}

# Decision 13's table, route by route. The test fails for a route that isn't here, or has another class.
TABLE: dict[tuple[str, str], str] = {
    ("GET", "/api/auth/config"): "open",
    ("GET", "/api/auth/status"): "open",
    ("GET", "/api/auth/login"): "open",
    ("GET", "/api/auth/callback"): "open",
    ("POST", "/api/auth/logout"): "session",
    ("GET", "/api/config"): "read",
    ("GET", "/api/diagnostics"): "read",
    # Explorer reads.
    **{
        ("GET", f"/api/ngsi/{path}"): "read"
        for path in (
            "types",
            "attributes",
            "contexts",
            "prefixes",
            "stats",
            "entities",
            "entities/{entity_id:path}",
            "referenced-by",
            "deletions",
            "history",
            "attr-status",
            "timeshift/types",
            "timeshift/entities",
            "subscription-health",
        )
    },
    **{("POST", f"/api/ngsi/{path}"): "read" for path in ("entities-by-id", "count-by-types", "attr-status-by-id")},
    ("GET", "/api/shacl/hints"): "read",
    ("GET", "/api/shacl/units"): "read",
    ("WS", "/api/ngsi/ws"): "read",
    # Explorer changes.
    ("PATCH", "/api/ngsi/entities/{entity_id:path}/attrs"): "write",
    ("POST", "/api/ngsi/entities/{entity_id:path}/attrs"): "write",
    ("DELETE", "/api/ngsi/entities/{entity_id:path}/attrs"): "write",
    ("DELETE", "/api/ngsi/entities/{entity_id:path}"): "write",
    ("POST", "/api/ngsi/delete-by-types"): "write",
    ("POST", "/api/ngsi/import"): "write",
    ("POST", "/api/ngsi/import/fetch"): "write",
    # The allowed contexts. Their risks are a read (a GET changes nothing, decision 4) that the route itself still
    # answers only to Factory-Admin on the platform's client, as before.
    ("GET", "/api/ngsi/contexts/risks"): "read",
    ("POST", "/api/ngsi/contexts"): "admin",
    ("DELETE", "/api/ngsi/contexts"): "admin",
    # Runs.
    **{
        ("GET", f"/api/agent/{path}"): "read"
        for path in (
            "runs",
            "status/{run_id}",
            "escalate-preflight/{run_id}",
            "outbox-status/{run_id}",
            "related-entities/{run_id}",
            "message-files/{run_id}/{message_id}",
        )
    },
    ("WS", "/ws/run/{run_id}"): "read",
    **{
        ("POST", f"/api/agent/{path}"): "read"
        for path in ("run", "clarify/{run_id}", "ask/{run_id}", "refresh-conversation/{run_id}")
    },
    ("POST", "/api/incidents/{incident_id}/reopen"): "read",
    **{
        ("POST", f"/api/agent/{name}/{{run_id}}"): "write"
        for name in (
            "confirm-resolution",
            "stop",
            "archive",
            "reopen",
            "escalate",
            "conversation-act",
            "approve-data-request",
            "recommendation-reply",
            "record-close",
        )
    },
    ("GET", "/api/incidents"): "read",
    ("GET", "/api/incidents/{incident_id}"): "read",
    **{
        ("GET", f"/api/alerta/{path}"): "read"
        for path in ("config", "alerts", "alerts/count", "alert/{alert_id}", "environments", "services")
    },
    ("PUT", "/api/alerta/alert/{alert_id}/action"): "write",
    **{
        ("GET", f"/api/gateway/{path}"): "read"
        for path in (
            "config",
            "status",
            "token-claims",
            "peers",
            "peers/{peer_id:path}/capabilities",
            "access-levels",
            "policies",
            "capabilities/requests",
        )
    },
    ("POST", "/api/gateway/connect"): "write",
    ("POST", "/api/gateway/disconnect"): "write",
    ("POST", "/api/gateway/capabilities/requests"): "write",
    ("POST", "/api/gateway/capabilities/policy"): "write",
    ("PATCH", "/api/gateway/capabilities/requests/{request_id}"): "write",
    **{("GET", f"/api/ifric/{path}"): "read" for path in ("config", "status", "factory")},
    **{("POST", f"/api/ifric/{path}"): "read" for path in ("resolve", "resolve-machines", "resolve-builders")},
    ("GET", "/api/streaming/flink"): "read",
    ("GET", "/api/streaming/flink/jobs/{job_id}/backpressure"): "read",
    ("GET", "/api/streaming/flink/jobs/{job_id}/exceptions"): "read",
    ("GET", "/api/streaming/kafka/lag"): "read",
    # The KMS area: its reads also for the deployer's role, the one named GET with an effect (decision 4).
    ("GET", "/api/kms"): "kms_read",
    ("GET", "/api/kms/actions/{job}"): "kms_read",
    ("GET", "/api/kms/history"): "kms_read",
    ("POST", "/api/kms/packages"): "kms",
    ("DELETE", "/api/kms/packages/{digest}"): "kms",
    ("POST", "/api/kms/actions"): "kms",
    # The machine manuals: reads for the factory roles, changes for Factory-Admin, both for a tenant superuser.
    ("GET", "/api/manuals"): "manuals_read",
    ("GET", "/api/manuals/jobs/{job_id}"): "manuals_read",
    ("POST", "/api/manuals/search"): "manuals_read",
    ("POST", "/api/manuals"): "manuals",
    ("PUT", "/api/manuals/{name}/description"): "manuals",
    ("DELETE", "/api/manuals/{name}"): "manuals",
    # The Users area, reads included: only for a tenant superuser (gh-196-tenant-user-management, decision 6).
    ("GET", "/api/users"): "superuser",
    ("GET", "/api/users/actions"): "superuser",
    ("POST", "/api/users"): "superuser",
    ("PUT", "/api/users/{user_id}/roles"): "superuser",
    ("POST", "/api/users/{user_id}/disable"): "superuser",
    ("POST", "/api/users/{user_id}/enable"): "superuser",
    ("POST", "/api/users/{user_id}/reset-password"): "superuser",
    ("DELETE", "/api/users/{user_id}"): "superuser",
}
# Outside the table, with their own checks.
OWN_CHECKS = {"/healthz", "/events/ngsi", "/events/alert", "/internal/kms/packages/{digest}/prepared"}
OWN_CHECKS |= {"/internal/kms/packages/{digest}"}
SAFE_CLASSES = {"open", "session", "read", "manuals_read"}
# The one GET whose class is not open, session or read: reading the KMS area records an ended Job's outcome.
GET_EXCEPTIONS = {("GET", "/api/kms"): "kms_read", ("GET", "/api/kms/actions/{job}"): "kms_read"}
# The history of KMS actions changes nothing; it is read with the KMS area's class, as the record is.
GET_EXCEPTIONS |= {("GET", "/api/kms/history"): "kms_read"}
# The Users area's reads change nothing, but show the realm's users to a tenant superuser only.
GET_EXCEPTIONS |= {("GET", "/api/users"): "superuser", ("GET", "/api/users/actions"): "superuser"}


class Served:
    """A route as the app serves it: what the request runs is the dependant of its inclusion (with the router's own
    dependencies, if any), not only the route's."""

    def __init__(self, dependant) -> None:
        self.dependant = dependant


def routes(app) -> list[tuple[str, str, Any]]:
    """Every HTTP route and WebSocket of the app, as (method, path, served route), through included routers."""
    found = []
    for route in app.routes:
        contexts = route.effective_route_contexts() if hasattr(route, "effective_route_contexts") else [None]
        for context in contexts:
            original = context.original_route if context is not None else route
            path = (context.path if context is not None else "") or original.path
            if isinstance(original, APIWebSocketRoute):
                served = getattr(context, "starlette_route", None) or original
                found.append(("WS", path, Served(served.dependant)))
            elif isinstance(original, APIRoute):
                dependant = getattr(context, "dependant", None) or original.dependant
                found.extend((method, path, Served(dependant)) for method in sorted(original.methods))
    return found


def classes_of(dependant) -> list[str]:
    found = []
    for dependency in dependant.dependencies:
        if (kind := access_class(dependency.call)) is not None:
            found.append(kind)
        found += classes_of(dependency)
    return found


def make_app(**settings):
    configured = make_settings(keycloak_url=URL, keycloak_client_id="scorpio", llm_provider="scripted", **settings)
    realm = Realm(admin={**ADMIN}, reader=READER, nobody=NOBODY)
    return create_app(configured, session=KeycloakSession(configured, transport=httpx.MockTransport(realm)))


def sign_in(client, name):
    client.cookies.clear()
    answer = api_sign_in(client, name)
    assert answer.status_code == 302 and "signin_error" not in answer.headers["location"], answer.headers
    return answer.cookies["xana_session"]


def concrete(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "x", path)


APP = make_app()  # for the table only: each test that runs requests makes its own
ALL = routes(APP)
UNDER_API = [(m, p, r) for m, p, r in ALL if p.startswith(("/api", "/ws"))]


# The table -----------------------------------------------------------------------------------------------------


def test_every_route_under_api_and_ws_has_exactly_one_class():
    for method, path, route in UNDER_API:
        found = classes_of(route.dependant)
        assert len(found) == 1, f"{method} {path} has the classes {found}"
        assert found[0] in CLASSES


def test_the_classes_are_decision_13s_table():
    declared = {(method, path): classes_of(route.dependant)[0] for method, path, route in UNDER_API}
    assert declared == TABLE


def test_routes_outside_api_keep_their_own_checks_and_have_no_class():
    outside = {path for method, path, route in ALL if not path.startswith(("/api", "/ws"))}
    assert outside - {"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"} == OWN_CHECKS
    for _, path, route in ALL:
        if path in OWN_CHECKS:
            assert classes_of(route.dependant) == []


def test_every_get_and_head_route_is_open_session_or_read_but_the_named_ones():
    for method, path, route in UNDER_API:
        if method in ("GET", "HEAD"):
            kind = classes_of(route.dependant)[0]
            assert kind in SAFE_CLASSES or GET_EXCEPTIONS.get((method, path)) == kind, f"{method} {path}: {kind}"


def test_the_route_table_test_finds_a_route_without_a_class_or_a_get_that_changes():
    from fastapi import APIRouter, FastAPI

    from app.api.operator import READ, WRITE

    app = FastAPI()
    router = APIRouter(prefix="/api/added")
    router.add_api_route("/nothing", lambda: None, methods=["POST"])
    router.add_api_route("/twice", lambda: None, methods=["POST"], dependencies=[READ, WRITE])
    router.add_api_route("/get-that-writes", lambda: None, methods=["GET"], dependencies=[WRITE])
    app.include_router(router)
    found = {(m, p): classes_of(r.dependant) for m, p, r in routes(app)}
    assert found[("POST", "/api/added/nothing")] == []
    assert found[("POST", "/api/added/twice")] == ["read", "write"]
    assert found[("GET", "/api/added/get-that-writes")] == ["write"]


# Each class's role, refused before the route does anything ---------------------------------------------------------


def route_of(app, method, path):
    [route] = [r for m, p, r in routes(app) if (m, p) == (method, path)]
    return route


def _spy(route, answer=None):
    """Replaces the route's handler with one that records being called."""
    called = []

    async def handler(**kwargs):
        called.append(kwargs)
        return answer

    original = route.dependant.call
    object.__setattr__(route.dependant, "call", handler)
    return called, lambda: object.__setattr__(route.dependant, "call", original)


# Who lacks each class's role: a reader may not write, administer or deploy; an account without roles may not read.
LACKING = {
    "read": "nobody",
    "write": "reader",
    "admin": "reader",
    "kms": "reader",
    "kms_read": "nobody",
    "superuser": "admin",
    "manuals": "reader",
    "manuals_read": "nobody",
}
NAMED = {
    "read": "Factory-Admin or Factory-Reader on client scorpio",
    "write": "Factory-Admin on client scorpio",
    "admin": "Factory-Admin on client scorpio",
    "kms": "kms-admin or Factory-Admin",
    "kms_read": "kms-admin",
    "superuser": "the realm role Tenant-Admin",
    "manuals": "Factory-Admin on client scorpio, or the realm role Tenant-Admin",
    "manuals_read": "Factory-Admin or Factory-Reader on client scorpio, or the realm role Tenant-Admin",
}


@pytest.mark.parametrize(
    ("method", "path", "route"),
    [entry for entry in UNDER_API if entry[0] != "WS" and TABLE[entry[:2]] in LACKING],
    ids=lambda value: value if isinstance(value, str) else "",
)
def test_a_session_without_the_classs_role_is_refused_with_403_and_the_route_does_nothing(method, path, route):
    kind = TABLE[(method, path)]
    app = make_app()
    called, restore = _spy(route_of(app, method, path))
    try:
        with TestClient(app, headers=HEADER) as client:
            sign_in(client, LACKING[kind])
            answer = client.request(method, concrete(path))
            assert answer.status_code == 403, (method, path, answer.text)
            error = answer.json()["error"]
            assert error["kind"] == "unauthorized" and NAMED[kind] in error["message"]
            assert called == []
            # The operator stays signed in: a missing role is not a missing session.
            assert client.get("/api/auth/status").json()["valid"] is True
    finally:
        restore()


def test_the_spy_sees_a_call_that_passes():
    app = make_app()
    called, restore = _spy(route_of(app, "GET", "/api/agent/runs"), answer=[])
    try:
        with TestClient(app, headers=HEADER) as client:
            sign_in(client, "reader")
            assert client.get("/api/agent/runs").status_code == 200
        assert len(called) == 1
    finally:
        restore()


@pytest.mark.parametrize("path", ["/api/ngsi/ws", "/ws/run/x"])
def test_a_stream_refuses_a_session_without_a_read_role_naming_the_roles(path):
    with TestClient(make_app()) as client:
        sign_in(client, "nobody")
        with pytest.raises(WebSocketDisconnect) as refused, client.websocket_connect(path, headers=ORIGIN) as socket:
            socket.receive_json()
    assert refused.value.code == 4403
    assert "Factory-Admin or Factory-Reader on client scorpio" in refused.value.reason


WRITES = [entry for entry in UNDER_API if TABLE[entry[:2]] in ("write", "admin")]


@pytest.mark.parametrize(("method", "path", "route"), WRITES, ids=lambda v: v if isinstance(v, str) else "")
def test_a_reader_is_refused_every_change(method, path, route):
    with TestClient(make_app(), headers=HEADER) as client:
        sign_in(client, "reader")
        answer = client.request(method, concrete(path), json={})
        assert answer.status_code == 403 and "Factory-Admin" in answer.json()["error"]["message"]


READS = [entry for entry in UNDER_API if entry[0] != "WS" and TABLE[entry[:2]] == "read"]


@pytest.mark.parametrize(("method", "path", "route"), READS, ids=lambda v: v if isinstance(v, str) else "")
def test_a_session_without_a_factory_role_is_refused_every_read(method, path, route):
    with TestClient(make_app(), headers=HEADER) as client:
        sign_in(client, "nobody")
        answer = client.request(method, concrete(path), json={})
        assert answer.status_code == 403, answer.text
        assert "Factory-Admin or Factory-Reader" in answer.json()["error"]["message"]


@pytest.mark.parametrize("path", ["/api/agent/run", "/api/agent/clarify/x", "/api/agent/ask/x"])
def test_a_reader_passes_the_class_of_a_diagnosis(path):
    with TestClient(make_app(), headers=HEADER) as client:
        sign_in(client, "reader")
        answer = client.post(path, json={})
        assert answer.status_code not in (401, 403), answer.text


def test_an_administrator_passes_every_class_but_the_kms_deployers():
    with TestClient(make_app(), headers=HEADER) as client:
        sign_in(client, "admin")
        for method, path, _ in UNDER_API:
            if method == "WS" or TABLE[(method, path)] == "open":
                continue
            answer = client.request(method, concrete(path), json={})
            refused = answer.status_code == 403 and "Only an operator with" in answer.text
            assert not refused, (method, path, answer.text)


def test_with_sign_in_off_no_route_checks_a_role():
    app = create_app(make_settings(llm_provider="scripted"))
    with TestClient(app) as client:
        for method, path, _ in routes(app):
            if method == "WS" or not path.startswith("/api"):
                continue
            answer = client.request(method, concrete(path), json={})
            assert answer.status_code not in (401,), (method, path)
            assert "Only an operator with" not in answer.text and "Sign in first" not in answer.text, (method, path)


# Reads change nothing ---------------------------------------------------------------------------------------------


# No CORS ----------------------------------------------------------------------------------------------------------


def test_the_app_installs_no_cors_middleware():
    from starlette.middleware.cors import CORSMiddleware

    assert not [m for m in APP.user_middleware if m.cls is CORSMiddleware]


@pytest.mark.parametrize("path", ["/api/agent/run", "/api/auth/logout", "/api/ngsi/import", "/api/agent/runs"])
def test_a_preflight_from_another_origin_gets_no_cors_header(path):
    with TestClient(make_app()) as client:
        answer = client.options(
            path,
            headers={
                "Origin": "https://evil.example",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "x-xana-request, content-type",
            },
        )
    assert not [name for name in answer.headers if name.lower().startswith("access-control-")]


def test_a_credentialed_request_from_another_origin_gets_no_cors_header():
    with TestClient(make_app()) as client:
        sign_in(client, "reader")
        answer = client.get("/api/agent/runs", headers={"Origin": "https://evil.example"})
        assert answer.status_code == 503  # past the checks: the memory database isn't reachable here
        assert "access-control-allow-origin" not in answer.headers
        assert "access-control-allow-credentials" not in answer.headers


# The streams' origin ----------------------------------------------------------------------------------------------


STREAMS = ["/api/ngsi/ws", "/ws/run/x"]


@pytest.mark.parametrize("path", STREAMS)
@pytest.mark.parametrize(
    "headers",
    [
        {"origin": "https://evil.example"},
        {"origin": "https://evil.example", "host": "evil.example"},  # a forged host decides nothing
        {"origin": "https://other.example.org"},  # a sibling site, with the Strict cookie
        {"origin": "http://testserver:8080"},  # another port is another origin
        {},  # no origin at all
    ],
    ids=["foreign", "forged-host", "sibling", "other-port", "missing"],
)
def test_a_stream_refuses_a_page_of_another_origin_or_none_with_a_valid_session(path, headers):
    with TestClient(make_app()) as client:
        sign_in(client, "admin")
        with pytest.raises(WebSocketDisconnect) as refused, client.websocket_connect(path, headers=headers) as socket:
            socket.receive_json()
    assert refused.value.code == 4403


@pytest.mark.parametrize("path", STREAMS)
def test_the_origin_is_checked_before_the_session(path):
    with TestClient(make_app()) as client:
        with pytest.raises(WebSocketDisconnect) as refused, client.websocket_connect(path) as socket:
            socket.receive_json()
    assert refused.value.code == 4403


def test_the_uis_page_and_a_listed_origin_open_the_live_stream():
    app = make_app(ws_allowed_origins="https://screen.example.org")
    with TestClient(app) as client:
        sign_in(client, "reader")
        for origin in ("http://testserver", "https://screen.example.org"):
            with client.websocket_connect("/api/ngsi/ws", headers={"origin": origin}) as socket:
                socket.close()


def test_the_run_stream_with_sign_in_off_keeps_the_live_streams_rule():
    app = create_app(make_settings(llm_provider="scripted"))
    with TestClient(app) as client:
        with pytest.raises(WebSocketDisconnect) as refused:
            with client.websocket_connect("/ws/run/x", headers={"origin": "https://evil.example"}) as socket:
                socket.receive_json()
        assert refused.value.code == 4403
        # The UI through its own proxy or the development server: the backend's own host.
        with client.websocket_connect("/ws/run/x", headers={"origin": "http://testserver"}) as socket:
            assert socket.receive_json()["type"] == "error"  # past the origin: the run manager answers


@pytest.mark.parametrize(
    ("public_url", "origin"),
    [
        ("https://xana.example.org", "https://xana.example.org"),
        ("https://xana.example.org:443/", "https://xana.example.org"),
        ("http://localhost:5173", "http://localhost:5173"),
        ("https://XANA.example.org/app", "https://xana.example.org"),
        ("http://[::1]:8000", "http://[::1]:8000"),
        (None, None),
    ],
)
def test_public_url_s_origin(public_url, origin):
    assert public_origin(public_url) == origin


def test_a_route_reads_its_operator_through_one_dependency_after_its_class():
    from fastapi import APIRouter, FastAPI

    from app.api.operator import READ

    seen = []
    router = APIRouter(prefix="/api/added")

    @router.get("/who", dependencies=[READ])
    async def who(operator: Operator) -> dict:
        seen.append(operator)
        return {"username": operator.username if operator else None}

    app = make_app()
    app.include_router(router)
    [(_, _, served)] = [entry for entry in routes(app) if entry[1] == "/api/added/who"]
    assert classes_of(served.dependant) == ["read"]
    with TestClient(app) as client:
        assert client.get("/api/added/who").status_code == 401
        sign_in(client, "reader")
        assert client.get("/api/added/who").json() == {"username": "reader"}
    assert [operator.username for operator in seen] == ["reader"]
    off = FastAPI()
    off.state.session = None
    off.include_router(router)
    with TestClient(off) as client:
        assert client.get("/api/added/who").json() == {"username": None}
