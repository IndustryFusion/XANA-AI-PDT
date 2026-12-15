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
"""The audit record and access logs without sign-in codes (gh-36-operator-sessions, decisions 15 and 16)."""

from __future__ import annotations

import asyncio
import json
import logging
import socket
from dataclasses import replace
from datetime import UTC, datetime

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient

from app.audit import SERVICE, audit
from app.auth import KeycloakSession
from app.main import SignInQueryFilter, configure_logging, create_app
from app.runs.manager import RunManager, RunRecord
from app.runs.model import OPERATOR, RunState
from tests.conftest import OPERATOR_SECRET, make_settings
from tests.session_support import ADMIN, HEADER, READER, URL, Realm, api_sign_in, make_code, query, start_sign_in

ORIGIN = {"origin": "http://testserver"}


class Lines(logging.Handler):
    """Every log line, as written."""

    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.lines: list[str] = []
        self.setFormatter(logging.Formatter("%(name)s %(levelname)s %(message)s"))

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(self.format(record))

    def audit(self) -> list[dict]:
        found = []
        for line in self.lines:
            if line.startswith("xana.audit INFO audit "):
                found.append(json.loads(line.removeprefix("xana.audit INFO audit ")))
        return found


@pytest.fixture
def lines():
    handler = Lines()
    root = logging.getLogger()
    root.addHandler(handler)
    yield handler
    root.removeHandler(handler)


def make_app(realm=None, **settings):
    configured = make_settings(keycloak_url=URL, keycloak_client_id="scorpio", llm_provider="scripted", **settings)
    realm = realm or Realm(alice=ADMIN, bob=READER)
    return create_app(configured, session=KeycloakSession(configured, transport=httpx.MockTransport(realm)))


def sign_in(client, name):
    client.cookies.clear()
    answer = api_sign_in(client, name)
    assert answer.status_code == 302 and "signin_error" not in answer.headers["location"], answer.headers
    return answer


# The line ---------------------------------------------------------------------------------------------------------


def test_an_audit_line_is_audit_and_one_json_object(lines):
    class Who:
        subject, username = "id-alice", "alice"

    audit("request", Who(), method="POST", route="/api/agent/stop/{run_id}", run_id="R", status=202)
    [line] = [line for line in lines.lines if line.startswith("xana.audit")]
    assert line.startswith("xana.audit INFO audit {")
    [record] = lines.audit()
    assert list(record) == ["time", "event", "sub", "username", "method", "route", "run_id", "status"]
    assert record["event"] == "request" and record["sub"] == "id-alice" and record["username"] == "alice"
    assert datetime.fromisoformat(record["time"].replace("Z", "+00:00")).tzinfo == UTC


def test_nobody_and_the_service_identity():
    audit("request")  # no error without anyone
    record = {}

    class Capture(logging.Handler):
        def emit(self, entry):
            record.update(json.loads(entry.getMessage().removeprefix("audit ")))

    handler = Capture()
    logging.getLogger("xana.audit").addHandler(handler)
    try:
        audit("round", SERVICE, run_id="R", outcome="started")
    finally:
        logging.getLogger("xana.audit").removeHandler(handler)
    assert (record["sub"], record["username"]) == ("service", "service")


# Requests ---------------------------------------------------------------------------------------------------------


def test_a_refused_change_names_the_reader_the_route_template_the_run_and_403(lines):
    with TestClient(make_app(), headers=HEADER) as client:
        sign_in(client, "bob")
        answer = client.post("/api/agent/confirm-resolution/R-1", json={})
        assert answer.status_code == 403
    [record] = [r for r in lines.audit() if r["event"] == "request"]
    assert record == {
        "time": record["time"],
        "event": "request",
        "sub": "id-bob",
        "username": "bob",
        "method": "POST",
        "route": "/api/agent/confirm-resolution/{run_id}",
        "run_id": "R-1",
        "status": 403,
    }


def test_a_change_without_a_session_and_one_without_the_header_are_recorded_too(lines):
    with TestClient(make_app()) as client:
        assert client.post("/api/agent/stop/R-2").status_code == 401
        sign_in(client, "alice")
        assert client.post("/api/agent/stop/R-2").status_code == 403  # no request header
    requests = [r for r in lines.audit() if r["event"] == "request"]
    assert [(r["sub"], r["status"]) for r in requests] == [("", 401), ("id-alice", 403)]


def test_reads_write_no_request_line(lines):
    with TestClient(make_app(), headers=HEADER) as client:
        sign_in(client, "alice")
        client.get("/api/agent/runs")
        client.get("/api/auth/status")
        client.options("/api/agent/runs")
    assert not [r for r in lines.audit() if r["event"] == "request"]


def test_no_path_parameter_but_the_run_id_and_no_query_or_body(lines):
    with TestClient(make_app(), headers=HEADER) as client:
        sign_in(client, "alice")
        client.patch(
            "/api/ngsi/entities/urn:ngsi-ld:Machine:secret-line-7/attrs",
            params={"force": "true", "q": "secret-query"},
            json={"secret-attribute": {"type": "Property", "value": "secret-value"}},
        )
        client.put("/api/alerta/alert/alert-secret-9/action", json={"action": "close", "text": "secret-text"})
    requests = [r for r in lines.audit() if r["event"] == "request"]
    assert [r["route"] for r in requests] == [
        "/api/ngsi/entities/{entity_id:path}/attrs",
        "/api/alerta/alert/{alert_id}/action",
    ]
    assert all("run_id" not in r for r in requests)
    text = json.dumps(requests)
    for secret in (
        "secret-line-7",
        "secret-query",
        "secret-attribute",
        "secret-value",
        "alert-secret-9",
        "secret-text",
    ):
        assert secret not in text


def test_with_sign_in_off_changes_are_recorded_without_anyone(lines):
    with TestClient(create_app(make_settings(llm_provider="scripted"))) as client:
        client.post("/api/agent/stop/R-3")
    [record] = [r for r in lines.audit() if r["event"] == "request"]
    assert (record["sub"], record["username"], record["run_id"]) == ("", "", "R-3")


def test_the_audit_line_is_written_with_log_level_warning():
    root = logging.getLogger()
    saved_handlers, saved_level = root.handlers[:], root.level
    settings = make_settings(
        keycloak_url=URL, keycloak_client_id="scorpio", llm_provider="scripted", log_level="WARNING"
    )
    try:
        configure_logging(settings, settings.redactor())
        handler = Lines()
        root.addHandler(handler)
        app = create_app(settings, session=KeycloakSession(settings, transport=httpx.MockTransport(Realm())))
        with TestClient(app, headers=HEADER) as client:
            sign_in(client, "alice")
            client.patch("/api/ngsi/entities/urn:x/attrs", json={"a": {"type": "Property", "value": 1}})
        assert any(r["event"] == "request" and r["method"] == "PATCH" for r in handler.audit())
        assert any(r["event"] == "sign_in" for r in handler.audit())
        # Other INFO lines stay quiet at WARNING.
        assert not [line for line in handler.lines if " INFO " in line and not line.startswith("xana.audit")]
    finally:
        root.handlers[:] = saved_handlers
        root.setLevel(saved_level)


# Sign-in, sign-out and the end of a session --------------------------------------------------------------------


@pytest.mark.parametrize("reload", [True, False])
def test_the_reloaders_process_configures_logging_itself(monkeypatch, reload):
    # uvicorn's reloader builds the application in another process than `python -m app`, which configured logging.
    configured = []
    monkeypatch.setattr("app.main.configure_logging", lambda *args: configured.append(args))
    create_app(make_settings(backend_reload=reload))
    assert len(configured) == (1 if reload else 0)


def test_sign_in_a_failed_sign_in_and_sign_out_are_recorded_without_a_code_state_or_cookie(lines):
    with TestClient(make_app(), headers=HEADER) as client:
        signed_in = sign_in(client, "alice")
        cookie = signed_in.cookies["xana_session"]
        given = start_sign_in(client)
        code = make_code("alice", given["nonce"], given["code_challenge"])
        failed = client.get("/api/auth/callback", params={"code": code, "state": "wrong"}, follow_redirects=False)
        assert failed.headers["location"] == "/?signin_error=state"
        client.cookies.set("xana_session", cookie)
        assert client.post("/api/auth/logout").status_code == 200
    records = lines.audit()
    events = [(r["event"], r.get("outcome"), r["username"]) for r in records if r["event"] != "request"]
    assert events == [("sign_in", "ok", "alice"), ("sign_in", "state", ""), ("sign_out", "signed_out", "alice")]
    text = json.dumps(records)
    for secret in (cookie, code, given["state"], given["nonce"], "wrong"):
        assert secret not in text


async def test_a_session_ended_by_a_limit_or_a_refused_refresh_is_recorded(lines):
    from tests.session_support import sign_in as store_sign_in
    from tests.session_support import store, until

    realm = Realm(expires_in=61)
    s = store(realm)
    alice = await store_sign_in(s, "alice")
    realm.failing.add("alice")
    await until(lambda: alice.ended, within=5)
    bob = await store_sign_in(s, "bob")
    await s.expire(bob, "session_idle")
    ends = [(r["username"], r["outcome"]) for r in lines.audit() if r["event"] == "session_end"]
    assert ends == [("alice", "refresh_refused"), ("bob", "session_idle")]
    await s.close()


# Run rounds -------------------------------------------------------------------------------------------------------


class _Manager(RunManager):
    """Only the audit around a round: the round itself sets the run's status."""

    def __init__(self) -> None:
        pass

    async def _run_round(self, rec, work):
        await asyncio.sleep(0)
        rec.state = replace(rec.state, status="awaiting_input")


def _record(source):
    now = datetime.now(UTC).isoformat()
    return RunRecord(RunState("R-9", "m1", "issue", "running", started_at=now, updated_at=now, source=source))


async def test_an_operators_round_names_the_operator_at_its_start_and_end(lines):
    class Alice:
        subject, username = "id-alice", "alice"

        def token(self):
            return None

    await _Manager()._round(_record(OPERATOR), "analyse", Alice())
    rounds = [(r["sub"], r["username"], r["run_id"], r["outcome"]) for r in lines.audit() if r["event"] == "round"]
    assert rounds == [("id-alice", "alice", "R-9", "started"), ("id-alice", "alice", "R-9", "awaiting_input")]


async def test_a_triggered_round_names_the_service_identity_and_no_operator(lines):
    await _Manager()._round(_record("machine_event"), "analyse", None)
    rounds = [(r["sub"], r["username"], r["outcome"]) for r in lines.audit() if r["event"] == "round"]
    assert rounds == [("service", "service", "started"), ("service", "service", "awaiting_input")]


async def test_a_round_that_fails_records_its_end_too(lines):
    class Failing(_Manager):
        async def _run_round(self, rec, work):
            raise RuntimeError("the round broke")

    with pytest.raises(RuntimeError):
        await Failing()._round(_record(OPERATOR), "analyse", None)
    assert [r["outcome"] for r in lines.audit() if r["event"] == "round"] == ["started", "cancelled"]


# Nothing secret in a full session -----------------------------------------------------------------------------------


def test_a_full_session_leaves_no_secret_in_any_log_line_or_answer(lines):
    realm = Realm(expires_in=61, alice=ADMIN, bob=READER)
    app = make_app(realm)
    answers = []
    with TestClient(app, headers=HEADER) as client:
        given = start_sign_in(client)
        sign_in_cookie = client.cookies["xana_signin"]
        code = make_code("alice", given["nonce"], given["code_challenge"])
        returned = client.get(
            "/api/auth/callback", params={"code": code, "state": given["state"]}, follow_redirects=False
        )
        answers.append(returned)
        cookie = returned.cookies["xana_session"]
        session = app.state.session.resolve(cookie)
        tokens = [session._tokens.access, session._tokens.refresh, session._tokens.id_token]
        verifier = json.loads(app.state.session._sealer.decrypt(sign_in_cookie.encode()))["verifier"]
        answers.append(client.patch("/api/ngsi/entities/urn:x/attrs", json={"a": {"type": "Property", "value": 1}}))
        answers.append(client.post("/api/agent/run", json={"machine_id": "m", "issue": "i"}))
        answers.append(client.get("/api/auth/status"))
        # A second operator at once, in another browser (the same client, with bob's cookie for a moment).
        bobs = sign_in(client, "bob")
        bob_cookie = bobs.cookies["xana_session"]
        bob = app.state.session.resolve(bob_cookie)
        tokens += [bob._tokens.access, bob._tokens.refresh, bob._tokens.id_token]
        answers += [bobs, client.post("/api/agent/run", json={"machine_id": "m", "issue": "i"})]
        assert client.get("/api/auth/status").json()["user"]["username"] == "bob"
        client.cookies.clear()
        client.cookies.set("xana_session", cookie)
        assert client.portal.call(session._refresh) == "granted"  # the token is refreshed
        tokens += [session._tokens.access, session._tokens.refresh, session._tokens.id_token]
        answers.append(client.get("/api/auth/status"))
        logged_out = client.post("/api/auth/logout")
    end_session = logged_out.json()["end_session_url"]
    secrets = [
        *tokens,
        code,
        given["state"],
        given["nonce"],
        verifier,
        cookie,
        bob_cookie,
        sign_in_cookie,
        OPERATOR_SECRET,
    ]
    logged = "\n".join(lines.lines)
    for secret in secrets:
        assert secret not in logged
        for answer in answers:
            assert secret not in answer.text and secret not in answer.headers.get("location", "")
    # The ID token only in the sign-out's end-session address, as `id_token_hint`.
    assert query(end_session)["id_token_hint"] == tokens[-1]  # alice's latest
    for secret in [*tokens[:-1], code, cookie, bob_cookie, OPERATOR_SECRET]:
        assert secret not in logged_out.text


# Access logs ------------------------------------------------------------------------------------------------------


def test_the_filter_drops_the_query_of_auth_paths_only():
    record = logging.LogRecord(
        "uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:1", "GET", "/api/auth/callback?code=c0de&state=st4te&error_description=bad", "1.1", 302), None,
    )  # fmt: skip
    assert SignInQueryFilter().filter(record)
    assert record.getMessage() == '127.0.0.1:1 - "GET /api/auth/callback HTTP/1.1" 302'
    other = logging.LogRecord(
        "uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:1", "GET", "/api/ngsi/entities?type=Machine", "1.1", 200), None,
    )  # fmt: skip
    SignInQueryFilter().filter(other)
    assert "?type=Machine" in other.getMessage()


async def test_uvicorns_access_log_holds_no_code_or_state_of_a_real_sign_in():
    app = make_app()
    access = logging.getLogger("uvicorn.access")
    handler = Lines()
    access.addHandler(handler)
    level = access.level
    access.setLevel(logging.INFO)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, log_config=None, access_log=True, lifespan="on"))
    serving = asyncio.create_task(server.serve(sockets=[sock]))
    try:
        while not server.started:
            await asyncio.sleep(0.01)
        base = f"http://127.0.0.1:{port}"
        async with httpx.AsyncClient(base_url=base) as client:
            start = await client.get("/api/auth/login", follow_redirects=False)
            given = query(start.headers["location"])
            code = make_code("alice", given["nonce"], given["code_challenge"])
            returned = await client.get(
                "/api/auth/callback",
                params={"code": code, "state": given["state"], "session_state": "s3ssion", "iss": "x"},
                follow_redirects=False,
            )
            assert "signin_error" not in returned.headers["location"]
            denied = await client.get(
                "/api/auth/callback",
                params={"error": "access_denied", "error_description": "no-thanks", "state": "st4te"},
                follow_redirects=False,
            )
            assert denied.status_code == 302
            await client.get("/api/ngsi/types", params={"kept": "yes"})
    finally:
        server.should_exit = True
        await serving
        access.removeHandler(handler)
        access.setLevel(level)
    callbacks = [line for line in handler.lines if "/api/auth/callback" in line]
    assert len(callbacks) == 2 and all('"GET /api/auth/callback HTTP/1.1" 302' in line for line in callbacks)
    logged = "\n".join(handler.lines)
    for secret in (code, given["state"], "st4te", "no-thanks", "s3ssion", "code=", "state=", "error_description"):
        assert secret not in logged
    assert "/api/ngsi/types?kept=yes" in logged
