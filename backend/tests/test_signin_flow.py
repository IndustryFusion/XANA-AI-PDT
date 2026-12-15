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
"""Sign-in on the identity provider's page: the authorization code flow with PKCE (gh-36-operator-sessions, decisions 9
and 12), against a fake identity provider that checks the code, the client's secret and the PKCE verifier as Keycloak
does, and signs its tokens."""

import asyncio
import base64
import hashlib
import json
import logging
import tracemalloc

import httpx
import pytest
from fastapi.testclient import TestClient

from app.auth import (
    MAX_COMPLETED_SIGN_INS,
    MAX_EXCHANGES,
    SIGN_IN_TTL_S,
    KeycloakSession,
    SignInFailed,
    pkce_challenge,
    safe_return_to,
)
from app.main import create_app
from tests.conftest import OPERATOR_SECRET, make_settings
from tests.session_support import (
    HEADER,
    OPERATOR_CLIENT,
    URL,
    Realm,
    api_sign_in,
    make_code,
    query,
    sign_in,
    start_sign_in,
    store,
)

SESSION = "xana_session"
SIGN_IN = "xana_signin"


def make_app(realm=None, clock=None, **settings):
    values = {"keycloak_url": URL, "keycloak_client_id": "scorpio", "llm_provider": "scripted", **settings}
    configured = make_settings(**values)
    extra = {"clock": clock} if clock else {}
    sessions = KeycloakSession(configured, transport=httpx.MockTransport(realm or Realm()), **extra)
    return create_app(configured, session=sessions)


def set_cookies(answer, name):
    """The attributes of the Set-Cookie header for `name`, by lower-case name; the value under "value"."""
    for key, header in answer.headers.multi_items():
        if key == "set-cookie" and header.startswith(f"{name}="):
            name_value, *attributes = [part.strip() for part in header.split(";")]
            found = {a.split("=")[0].lower(): (a.split("=", 1)[1] if "=" in a else True) for a in attributes}
            return {"value": name_value.split("=", 1)[1], **found}
    return None


def return_with(client, given, **params):
    return client.get("/api/auth/callback", params=params, follow_redirects=False)


def pending_of(sessions, sealed):
    """The pending sign-in a sign-in cookie holds, as the backend decodes it."""
    return json.loads(sessions._sealer.decrypt(sealed.encode()))


def exchanges(realm):
    return [c for c in realm.calls if c[1].get("grant_type") == "authorization_code"]


# The start ---------------------------------------------------------------------------------------------------------


def test_the_start_redirects_to_the_providers_page_with_pkce_state_and_nonce():
    with TestClient(make_app(keycloak_realm="iff")) as client:
        answer = client.get("/api/auth/login", follow_redirects=False)
    assert answer.status_code == 302
    address = answer.headers["location"]
    assert address.startswith(f"{URL}/realms/iff/protocol/openid-connect/auth?")
    given = query(address)
    assert given["response_type"] == "code"
    assert given["client_id"] == OPERATOR_CLIENT
    assert given["redirect_uri"] == "http://testserver/api/auth/callback"
    assert given["scope"] == "openid"  # no offline_access
    assert given["code_challenge_method"] == "S256"
    assert len(given["state"]) >= 32 and len(given["nonce"]) >= 32 and given["state"] != given["nonce"]
    assert len(given["code_challenge"]) == 43  # base64url of a SHA-256, without padding
    assert answer.headers["cache-control"] == "no-store"


def test_each_start_has_its_own_state_nonce_and_challenge():
    with TestClient(make_app()) as client:
        first, second = start_sign_in(client), start_sign_in(client)
    for key in ("state", "nonce", "code_challenge"):
        assert first[key] != second[key]


def test_the_challenge_is_the_s256_of_the_verifier_which_stays_in_the_backend():
    s = store(Realm())
    sealed, address = s.begin_sign_in()
    verifier = pending_of(s, sealed)["verifier"]
    given = query(address)
    expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    assert given["code_challenge"] == expected == pkce_challenge(verifier)
    assert 43 <= len(verifier) <= 128
    assert verifier not in address and sealed not in address


def test_the_sign_in_cookie_over_plain_http():
    with TestClient(make_app()) as client:
        answer = client.get("/api/auth/login", follow_redirects=False)
    cookie = set_cookies(answer, SIGN_IN)
    assert cookie["httponly"] is True and cookie["samesite"].lower() == "lax"
    assert cookie["path"] == "/api/auth" and cookie["max-age"] == str(SIGN_IN_TTL_S)
    assert "secure" not in cookie
    given = query(answer.headers["location"])
    assert cookie["value"] not in (given["state"], given["nonce"]) and len(cookie["value"]) >= 22
    assert set_cookies(answer, "__Secure-xana_signin") is None


def test_the_sign_in_cookie_holds_nothing_readable():
    s = store(Realm())
    sealed, address = s.begin_sign_in("/incidents", replacing="the-browsers-session-identifier")
    pending = pending_of(s, sealed)
    raw = base64.urlsafe_b64decode(sealed + "=" * (-len(sealed) % 4))
    for value in (pending["state"], pending["nonce"], pending["verifier"], "/incidents", pending["replacing"]):
        assert value.encode() not in raw and value not in sealed
    assert pending["return_to"] == "/incidents" and pending["replacing"] == "the-browsers-session-identifier"


def test_the_sign_in_cookie_is_secure_when_xana_is_reached_over_https():
    with TestClient(make_app(public_url="https://xana.example.org"), base_url="https://xana.example.org") as client:
        answer = client.get("/api/auth/login", follow_redirects=False)
    cookie = set_cookies(answer, "__Secure-xana_signin")
    assert cookie["secure"] is True and cookie["httponly"] is True and cookie["samesite"].lower() == "lax"
    assert cookie["path"] == "/api/auth" and cookie["max-age"] == str(SIGN_IN_TTL_S)
    assert set_cookies(answer, SIGN_IN) is None
    assert query(answer.headers["location"])["redirect_uri"] == "https://xana.example.org/api/auth/callback"


def test_plain_http_xana_gives_the_plain_cookie_whatever_the_forwarded_scheme():
    with TestClient(make_app()) as client:
        answer = client.get("/api/auth/login", headers={"X-Forwarded-Proto": "https"}, follow_redirects=False)
    cookie = set_cookies(answer, SIGN_IN)
    assert cookie is not None and "secure" not in cookie


def test_the_browser_goes_to_the_address_it_reaches_and_the_backend_to_its_own():
    realm = Realm()
    s = store(realm, keycloak_url="http://keycloak:8080", keycloak_public_url="http://localhost:8081/")
    key, address = s.begin_sign_in()
    assert address.startswith("http://localhost:8081/realms/iff/protocol/openid-connect/auth?")


async def test_the_exchange_goes_to_the_backends_address():
    realm = Realm()
    s = store(realm, keycloak_url="http://keycloak:8080", keycloak_public_url="http://localhost:8081")
    await sign_in(s, "alice")
    [(path, form)] = [c for c in realm.calls if c[1].get("grant_type") == "authorization_code"]
    assert path == "/realms/iff/protocol/openid-connect/token"
    assert form["client_secret"] == OPERATOR_SECRET and form["redirect_uri"] == "http://testserver/api/auth/callback"
    await s.close()


def test_the_start_with_sign_in_off_is_a_conflict():
    with TestClient(create_app(make_settings(llm_provider="scripted"))) as client:
        answer = client.get("/api/auth/login", follow_redirects=False)
    assert (answer.status_code, answer.json()["error"]["kind"]) == (409, "conflict")


async def test_starting_100000_sign_ins_keeps_nothing_in_the_backend():
    s = store(Realm())
    first, first_address = s.begin_sign_in()
    tracemalloc.start()
    before = tracemalloc.take_snapshot()
    for _ in range(100_000):
        s.begin_sign_in()
    after = tracemalloc.take_snapshot()
    tracemalloc.stop()
    grown = sum(stat.size_diff for stat in after.compare_to(before, "filename"))
    assert grown < 256 * 1024, f"the backend's memory grew by {grown} bytes"
    assert s.count == 0 and s.completed_sign_ins == 0
    # Every earlier start is still good, and an operator's sign-in completes.
    given = query(first_address)
    session, _ = await s.complete_sign_in(
        first, given["state"], make_code("alice", given["nonce"], given["code_challenge"])
    )
    assert session.valid and (await sign_in(s, "bob")).valid
    await s.close()


# The return --------------------------------------------------------------------------------------------------------


def test_a_successful_return_starts_the_session_and_goes_to_the_requested_screen():
    realm = Realm()
    app = make_app(realm)
    with TestClient(app) as client:
        answer = api_sign_in(client, "alice", return_to="/explorer?type=Machine")
        assert (answer.status_code, answer.headers["location"]) == (302, "/explorer?type=Machine")
        session = set_cookies(answer, SESSION)
        assert session["samesite"].lower() == "strict" and session["httponly"] is True
        cleared = set_cookies(answer, SIGN_IN)
        assert cleared["value"] in ("", '""') and cleared["max-age"] == "0" and cleared["path"] == "/api/auth"
        status = client.get("/api/auth/status").json()
        assert status["valid"] is True and status["user"]["username"] == "alice"
    [(_, exchange)] = [c for c in realm.calls if c[1].get("grant_type") == "authorization_code"]
    assert (exchange["client_id"], exchange["client_secret"]) == (OPERATOR_CLIENT, OPERATOR_SECRET)
    assert exchange["code_verifier"] and exchange["redirect_uri"] == "http://testserver/api/auth/callback"


@pytest.mark.parametrize(
    "target", ["https://evil.example/", "//evil.example/", "/\\evil.example", "evil", "/%0d%0aSet-Cookie:x", ""]
)
def test_a_return_address_of_another_site_is_ignored(target):
    with TestClient(make_app()) as client:
        answer = api_sign_in(client, "alice", return_to=target)
    assert answer.headers["location"] == "/"


@pytest.mark.parametrize(
    "target",
    [
        "%2F%2Fevil.example",
        "/%2F%2Fevil.example",
        "/%252F%252Fevil.example",
        "/%5Cevil.example",
        "/%09/evil.example",
        "/%0A/evil.example",
        "/%0D/evil.example",
        "/" + "a" * 1024,
    ],
)
def test_encoded_slashes_backslashes_and_control_characters_end_on_the_start(target):
    """`return_to` as the browser's address carries it: percent-encoded once more by the query."""
    with TestClient(make_app()) as client:
        answer = api_sign_in(client, "alice", return_to=target)
    assert answer.headers["location"] == "/"


def test_the_return_address_is_never_sent_to_the_provider():
    with TestClient(make_app()) as client:
        answer = client.get("/api/auth/login", params={"return_to": "/incidents"}, follow_redirects=False)
    assert "incidents" not in answer.headers["location"]
    given = query(answer.headers["location"])
    assert len(given["state"]) >= 32 and "incidents" not in base64.urlsafe_b64decode(given["state"] + "==").hex()


@pytest.mark.parametrize(
    ("value", "kept"),
    [
        ("/", "/"),
        ("/users", "/users"),
        ("/explorer?type=Machine#a", "/explorer?type=Machine#a"),
        ("//evil.example", "/"),
        ("/\\evil.example", "/"),
        ("https://evil.example", "/"),
        ("javascript:alert(1)", "/"),
        ("/a\nb", "/"),
        ("/a\tb", "/"),
        ("/%2F/evil.example", "/"),
        ("/%25252F%25252Fevil.example", "/"),
        ("/%5C", "/"),
        ("/explorer?type=a%20b", "/explorer?type=a%20b"),
        ("/" + "a" * 1023, "/" + "a" * 1023),
        ("/" + "a" * 1024, "/"),
        (None, "/"),
    ],
)
def test_safe_return_to(value, kept):
    assert safe_return_to(value) == kept


def test_a_different_state_is_refused_without_an_exchange():
    realm = Realm()
    with TestClient(make_app(realm)) as client:
        given = start_sign_in(client)
        code = make_code("alice", given["nonce"], given["code_challenge"])
        answer = return_with(client, given, code=code, state="another-state")
        assert answer.headers["location"] == "/?signin_error=state"
        assert SESSION not in client.cookies and client.get("/api/auth/status").json()["valid"] is False
    assert not exchanges(realm)


@pytest.mark.parametrize("change", ["altered", "another process", "garbage"])
def test_a_sign_in_cookie_that_does_not_decode_is_no_pending_sign_in(change):
    realm = Realm()
    app = make_app(realm)
    with TestClient(app) as client:
        given = start_sign_in(client)
        sealed = client.cookies[SIGN_IN]
        if change == "altered":
            middle = len(sealed) // 2
            forged = sealed[:middle] + ("A" if sealed[middle] != "A" else "B") + sealed[middle + 1 :]
        elif change == "another process":
            # A restart, or another backend: its key is not this process's.
            forged, other = store(Realm()).begin_sign_in()
            given = query(other)
        else:
            forged = "not-a-sealed-sign-in"
        client.cookies.clear()
        client.cookies.set(SIGN_IN, forged, path="/api/auth")
        code = make_code("alice", given["nonce"], given["code_challenge"])
        answer = return_with(client, given, code=code, state=given["state"])
        assert answer.headers["location"] == "/?signin_error=state"
        assert app.state.session.count == 0
    assert not exchanges(realm)


def test_the_return_clears_the_sign_in_cookie_on_failure_too():
    with TestClient(make_app()) as client:
        given = start_sign_in(client)
        answer = return_with(client, given, state="wrong")
    cleared = set_cookies(answer, SIGN_IN)
    assert cleared["max-age"] == "0" and cleared["path"] == "/api/auth"
    assert answer.headers["cache-control"] == "no-store"


def test_a_return_without_the_sign_in_cookie_is_refused():
    realm = Realm()
    with TestClient(make_app(realm)) as client:
        given = start_sign_in(client)
        client.cookies.clear()  # another browser, or a link someone was sent
        code = make_code("alice", given["nonce"], given["code_challenge"])
        answer = return_with(client, given, code=code, state=given["state"])
    assert answer.headers["location"] == "/?signin_error=state"
    assert realm.calls == []


def test_a_return_after_ten_minutes_is_refused():
    now = [1000.0]
    realm = Realm()
    with TestClient(make_app(realm, clock=lambda: now[0])) as client:
        given = start_sign_in(client)
        now[0] += SIGN_IN_TTL_S + 1
        code = make_code("alice", given["nonce"], given["code_challenge"])
        answer = return_with(client, given, code=code, state=given["state"])
    assert answer.headers["location"] == "/?signin_error=state"
    assert realm.calls == []


def test_a_return_is_used_once():
    realm = Realm()
    app = make_app(realm)
    with TestClient(app) as client:
        given = start_sign_in(client)
        cookie = client.cookies[SIGN_IN]
        code = make_code("alice", given["nonce"], given["code_challenge"])
        first = return_with(client, given, code=code, state=given["state"])
        assert first.headers["location"] == "/"
        calls = len(realm.calls)
        client.cookies.set(SIGN_IN, cookie, path="/api/auth")
        again = return_with(client, given, code=code, state=given["state"])
        assert again.headers["location"] == "/?signin_error=state"
        assert app.state.session.count == 1
        assert len(realm.calls) == calls, "a replay of a completed sign-in reaches the provider"


def test_a_replay_after_a_failure_is_refused_by_the_provider():
    realm = Realm()
    realm.id_token_claims = {"nonce": "not-this-sign-ins"}  # the first return fails after the exchange
    app = make_app(realm)
    with TestClient(app) as client:
        given = start_sign_in(client)
        cookie = client.cookies[SIGN_IN]
        code = make_code("alice", given["nonce"], given["code_challenge"])
        assert (
            return_with(client, given, code=code, state=given["state"]).headers["location"] == "/?signin_error=failed"
        )
        realm.id_token_claims = {}
        client.cookies.set(SIGN_IN, cookie, path="/api/auth")
        again = return_with(client, given, code=code, state=given["state"])
        assert again.headers["location"] == "/?signin_error=failed"
        assert app.state.session.count == 0
    assert len(exchanges(realm)) == 2  # the provider refused the used code


async def test_completed_sign_ins_are_remembered_until_they_expire_at_most_1000():
    now = [1_000_000.0]
    realm = Realm()
    configured = make_settings(keycloak_url=URL, keycloak_client_id="scorpio")
    s = KeycloakSession(configured, transport=httpx.MockTransport(realm), clock=lambda: now[0])
    for _ in range(3):
        session = await sign_in(s, "alice")
        await s.end(session)
    assert s.completed_sign_ins == 3
    now[0] += SIGN_IN_TTL_S + 1
    s._completed_before("anything")
    assert s.completed_sign_ins == 0
    for number in range(MAX_COMPLETED_SIGN_INS + 5):
        s._complete(f"id-{number}", now[0])
    assert s.completed_sign_ins == MAX_COMPLETED_SIGN_INS
    assert not s._completed_before("id-0") and s._completed_before(f"id-{MAX_COMPLETED_SIGN_INS + 4}")
    await s.close()


async def test_at_most_8_exchanges_run_at_once_the_others_are_unavailable():
    realm = Realm()
    held = asyncio.Event()
    running = [0]
    most = [0]
    blocking = [False]

    async def slow(request):
        if blocking[0] and request.url.path.endswith("/token"):
            running[0] += 1
            most[0] = max(most[0], running[0])
            await held.wait()
            running[0] -= 1
        return realm(request)

    s = store(slow)
    existing = await sign_in(s, "bob")
    blocking[0] = True
    starts = [s.begin_sign_in() for _ in range(MAX_EXCHANGES + 1)]

    async def complete(sealed, address):
        given = query(address)
        code = make_code("alice", given["nonce"], given["code_challenge"])
        try:
            await s.complete_sign_in(sealed, given["state"], code)
        except SignInFailed as failed:
            return failed.kind
        return "ok"

    tasks = [asyncio.create_task(complete(*start)) for start in starts]
    while running[0] < MAX_EXCHANGES:
        await asyncio.sleep(0.01)
    done, _ = await asyncio.wait(tasks, timeout=0.5, return_when=asyncio.FIRST_COMPLETED)
    assert [task.result() for task in done] == ["unavailable"]
    held.set()
    results = await asyncio.gather(*tasks)
    assert most[0] == MAX_EXCHANGES
    assert sorted(results) == ["ok"] * MAX_EXCHANGES + ["unavailable"]
    assert existing.valid
    await s.close()


@pytest.mark.parametrize(
    "claims",
    [
        {"nonce": "another-nonce"},
        {"nonce": None},
        {"iss": "https://other.example/realms/iff"},
        {"iss": "http://keycloak.test/auth/realms/other"},
        {"aud": "another-client"},
        {"aud": ["another-client", OPERATOR_CLIENT], "azp": "another-client"},
        {"azp": "another-client"},
        {"typ": "Bearer"},
        {"exp": 1},
    ],
)
def test_an_id_token_that_does_not_match_is_refused(claims):
    realm = Realm()
    realm.id_token_claims = claims
    app = make_app(realm)
    with TestClient(app) as client:
        answer = api_sign_in(client, "alice")
        assert answer.headers["location"] == "/?signin_error=failed"
        assert client.get("/api/auth/status").json()["valid"] is False
        assert app.state.session.count == 0


def test_several_audiences_with_the_operator_client_as_azp_are_accepted():
    realm = Realm()
    realm.id_token_claims = {"aud": [OPERATOR_CLIENT, "mqtt-broker"], "azp": OPERATOR_CLIENT}
    with TestClient(make_app(realm)) as client:
        assert api_sign_in(client, "alice").headers["location"] == "/"


async def test_the_issuer_may_be_the_address_browsers_reach():
    realm = Realm()
    realm.id_token_claims = {"iss": "http://localhost:8081/realms/iff"}
    s = store(realm, keycloak_url="http://keycloak:8080", keycloak_public_url="http://localhost:8081")
    assert (await sign_in(s, "alice")).valid
    await s.close()


async def test_no_id_token_is_refused():
    def without_id_token(request):
        answer = Realm()(request)
        body = answer.json()
        body.pop("id_token", None)
        return httpx.Response(answer.status_code, json=body)

    s = store(without_id_token)
    with pytest.raises(SignInFailed) as refused:
        await sign_in(s, "alice")
    assert refused.value.kind == "failed"


def test_access_denied_is_shown_without_the_providers_description(caplog):
    realm = Realm()
    with caplog.at_level(logging.DEBUG), TestClient(make_app(realm)) as client:
        given = start_sign_in(client)
        description = "<script>alert('the user said no')</script>"
        answer = return_with(client, given, error="access_denied", error_description=description, state=given["state"])
    assert answer.headers["location"] == "/?signin_error=denied"
    assert "alert" not in answer.text and "alert" not in answer.headers["location"]
    backend = [r.getMessage() for r in caplog.records if "http://testserver" not in r.getMessage()]
    assert not any("alert" in line for line in backend)
    assert realm.calls == []


@pytest.mark.parametrize(
    ("error", "kind"),
    [("temporarily_unavailable", "failed"), ("login_required", "failed"), ("server_error<b>", "failed")],
)
def test_other_errors_of_the_provider(error, kind):
    with TestClient(make_app()) as client:
        given = start_sign_in(client)
        answer = return_with(client, given, error=error, error_description="Something <b>bad</b>", state=given["state"])
    assert answer.headers["location"] == f"/?signin_error={kind}"
    assert "bad" not in answer.text


def test_an_error_with_a_code_exchanges_nothing():
    realm = Realm()
    with TestClient(make_app(realm)) as client:
        given = start_sign_in(client)
        code = make_code("alice", given["nonce"], given["code_challenge"])
        answer = return_with(client, given, error="access_denied", code=code, state=given["state"])
    assert answer.headers["location"] == "/?signin_error=denied"
    assert not exchanges(realm)


def test_an_error_with_another_state_is_a_state_failure():
    realm = Realm()
    with TestClient(make_app(realm)) as client:
        start_sign_in(client)
        answer = client.get(
            "/api/auth/callback", params={"error": "access_denied", "state": "another"}, follow_redirects=False
        )
    assert answer.headers["location"] == "/?signin_error=state"
    assert realm.calls == []


def test_a_refused_exchange_fails():
    with TestClient(make_app()) as client:
        given = start_sign_in(client)
        code = make_code("alice", given["nonce"], "not-the-challenge")  # a verifier that doesn't fit
        answer = return_with(client, given, code=code, state=given["state"])
    assert answer.headers["location"] == "/?signin_error=failed"


def test_a_wrong_client_secret_fails():
    with TestClient(make_app(keycloak_operator_client_secret="wrong-secret")) as client:
        assert api_sign_in(client, "alice").headers["location"] == "/?signin_error=failed"


def test_the_provider_down_at_the_exchange_is_unavailable():
    realm = Realm()
    with TestClient(make_app(realm)) as client:
        given = start_sign_in(client)
        realm.down = True
        code = make_code("alice", given["nonce"], given["code_challenge"])
        answer = return_with(client, given, code=code, state=given["state"])
    assert answer.headers["location"] == "/?signin_error=unavailable"


def test_a_return_without_a_code_fails():
    realm = Realm()
    with TestClient(make_app(realm)) as client:
        given = start_sign_in(client)
        assert return_with(client, given, state=given["state"]).headers["location"] == "/?signin_error=failed"
    assert realm.calls == []


def test_the_earlier_session_of_the_browser_ends_once_the_new_one_is_granted():
    realm = Realm()
    app = make_app(realm)
    with TestClient(app) as client:
        first = api_sign_in(client, "alice").cookies[SESSION]
        # The start carries the Strict cookie (a navigation from XANA's page); the return from the provider doesn't.
        given = start_sign_in(client)
        client.cookies.delete(SESSION)
        code = make_code("bob", given["nonce"], given["code_challenge"])
        answer = return_with(client, given, code=code, state=given["state"])
        assert answer.headers["location"] == "/"
        assert app.state.session.resolve(first) is None
        assert app.state.session.resolve(answer.cookies[SESSION]).username == "bob"
    assert realm.ended() == ["refresh-alice-1"]


def test_a_failed_return_keeps_the_earlier_session():
    realm = Realm()
    app = make_app(realm)
    with TestClient(app) as client:
        first = api_sign_in(client, "alice").cookies[SESSION]
        given = start_sign_in(client)
        answer = return_with(client, given, error="access_denied", state=given["state"])
        assert answer.headers["location"] == "/?signin_error=denied"
        assert app.state.session.resolve(first) is not None
    assert realm.ended() == []


def test_the_return_with_sign_in_off_is_a_conflict():
    with TestClient(create_app(make_settings(llm_provider="scripted"))) as client:
        answer = client.get("/api/auth/callback", params={"code": "c", "state": "s"}, follow_redirects=False)
    assert answer.status_code == 409


# Sign-out ----------------------------------------------------------------------------------------------------------


def test_the_sign_out_answers_the_providers_end_session_address():
    realm = Realm()
    app = make_app(realm, keycloak_url="http://keycloak:8080", keycloak_public_url="http://localhost:8081")
    with TestClient(app) as client:
        cookie = api_sign_in(client, "alice").cookies[SESSION]
        id_token = app.state.session.resolve(cookie)._tokens.id_token
        answer = client.post("/api/auth/logout", headers=HEADER)
    assert answer.status_code == 200 and answer.headers["cache-control"] == "no-store"
    address = answer.json()["end_session_url"]
    assert address.startswith("http://localhost:8081/realms/iff/protocol/openid-connect/logout?")
    assert query(address) == {
        "id_token_hint": id_token,
        "post_logout_redirect_uri": "http://testserver/",
        "client_id": OPERATOR_CLIENT,
    }
    # The backend also ended the session at the provider, with the operator client.
    [(path, form)] = [c for c in realm.calls if c[0].endswith("/logout")]
    assert (form["client_id"], form["client_secret"]) == (OPERATOR_CLIENT, OPERATOR_SECRET)


async def test_a_refresh_keeps_the_latest_id_token_for_the_sign_out():
    realm = Realm(expires_in=61)
    s = store(realm)
    alice = await sign_in(s, "alice")
    first = alice._tokens.id_token
    assert await alice._refresh() == "granted"
    assert alice._tokens.id_token != first
    assert query(s.end_session_url(alice))["id_token_hint"] == alice._tokens.id_token
    await s.close()


async def test_a_refresh_without_an_id_token_keeps_the_one_it_had():
    realm = Realm(expires_in=61)
    s = store(realm)
    alice = await sign_in(s, "alice")
    first = alice._tokens.id_token

    def without_id_token(request):
        answer = realm(request)
        body = answer.json()
        body.pop("id_token", None)
        return httpx.Response(200, json=body)

    s._transport, s._http = httpx.MockTransport(without_id_token), None
    assert await alice._refresh() == "granted"
    assert alice._tokens.id_token == first
    await s.close()


async def test_refreshes_use_the_operator_client():
    realm = Realm(expires_in=61)
    s = store(realm)
    alice = await sign_in(s, "alice")
    assert await alice._refresh() == "granted"
    [(_, form)] = [c for c in realm.calls if c[1].get("grant_type") == "refresh_token"]
    assert (form["client_id"], form["client_secret"]) == (OPERATOR_CLIENT, OPERATOR_SECRET)
    await s.close()


# The development realm ---------------------------------------------------------------------------------------------


def test_the_development_realm_has_the_operator_client():
    import json
    from pathlib import Path

    from tests.keycloak_flow import OPERATOR_CLIENT as LOCAL

    realm = json.loads((Path(__file__).parents[1] / "keycloak" / "realm-iff.json").read_text())
    [client] = [c for c in realm["clients"] if c["clientId"] == "xana-operator"]
    assert client["publicClient"] is False and client["secret"] == LOCAL["keycloak_operator_client_secret"]
    assert client["standardFlowEnabled"] is True
    assert client["directAccessGrantsEnabled"] is False and client["implicitFlowEnabled"] is False
    assert client["attributes"]["pkce.code.challenge.method"] == "S256"
    assert "offline_access" not in client["defaultClientScopes"] + client["optionalClientScopes"]
    assert {
        "http://localhost:5173/api/auth/callback",
        "http://127.0.0.1:5175/api/auth/callback",
        "http://localhost:8000/api/auth/callback",
    } <= set(client["redirectUris"])
    assert set(client["attributes"]["post.logout.redirect.uris"].split("##")) >= {
        "http://localhost:5173/",
        "http://127.0.0.1:5175/",
    }
    scorpio = next(c for c in realm["clients"] if c["clientId"] == "scorpio")
    assert {m["name"] for m in client["protocolMappers"]} == {m["name"] for m in scorpio["protocolMappers"]}


def test_the_development_realms_service_account_reads_and_subscribes():
    import json
    from pathlib import Path

    realm = json.loads((Path(__file__).parents[1] / "keycloak" / "realm-iff.json").read_text())
    [account] = [u for u in realm["users"] if u["username"] == "service-account-xana-events"]
    assert set(account["clientRoles"]["scorpio"]) >= {"Factory-Reader", "Subscriber"}
    assert "Factory-Admin" not in account["clientRoles"]["scorpio"]
    [reader] = [u for u in realm["users"] if u["username"] == "reader"]
    assert reader["clientRoles"]["scorpio"] == ["Factory-Reader"]
