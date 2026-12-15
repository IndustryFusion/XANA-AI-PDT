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
"""The Keycloak admin client of user management, against a fake admin API."""

from __future__ import annotations

import logging

import httpx
import pytest

from app.errors import Refused
from app.users.keycloak_admin import NOT_ALLOWED, UNREACHABLE, KeycloakAdmin
from tests.conftest import make_settings
from tests.users_support import ADMIN, ADMIN_CLIENT, ADMIN_SECRET, KEYCLOAK_BODY, TOKEN, URL, AdminRealm


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def admin(realm: AdminRealm, clock: Clock | None = None, **settings) -> KeycloakAdmin:
    configured = make_settings(
        keycloak_url=URL,
        keycloak_user_admin_client_id=ADMIN_CLIENT,
        keycloak_user_admin_client_secret=ADMIN_SECRET,
        **settings,
    )
    return KeycloakAdmin(configured, transport=httpx.MockTransport(realm), clock=clock or Clock())


def secret_free(text: str, realm: AdminRealm) -> None:
    assert ADMIN_SECRET not in text
    assert KEYCLOAK_BODY not in text
    for token in realm.valid_tokens:
        assert token not in text
    assert "admin-access-token" not in text


@pytest.fixture
def debug_log(caplog):
    caplog.set_level(logging.DEBUG)
    return caplog


# Configuration ---------------------------------------------------------------------------------------------------


def test_configured_only_with_the_client_and_an_identity_provider():
    assert admin(AdminRealm()).configured is True
    assert KeycloakAdmin(make_settings()).configured is False
    assert KeycloakAdmin(make_settings(keycloak_url=URL)).configured is False


# The token -------------------------------------------------------------------------------------------------------


async def test_the_token_is_requested_with_client_credentials_and_reused(debug_log):
    realm, clock = AdminRealm(), Clock()
    client = admin(realm, clock)
    async with client.connect() as kc:
        await kc.users(0, 10, None)
        await kc.users(0, 10, None)
    clock.now += 300 - 31  # still more than 30 s left
    async with client.connect() as kc:
        await kc.users(0, 1, None)
    grants = [body for method, path, body in realm.requests if path == TOKEN]
    assert grants == [{"grant_type": "client_credentials", "client_id": ADMIN_CLIENT, "client_secret": ADMIN_SECRET}]
    secret_free(debug_log.text, realm)


async def test_the_token_is_renewed_30_seconds_before_it_runs_out():
    realm, clock = AdminRealm(), Clock()
    client = admin(realm, clock)
    async with client.connect() as kc:
        await kc.users(0, 1, None)
        clock.now += 300 - 29
        await kc.users(0, 1, None)
    assert realm.issued == 2


async def test_a_token_the_provider_no_longer_takes_is_replaced_once():
    realm = AdminRealm()
    client = admin(realm)
    async with client.connect() as kc:
        await kc.users(0, 1, None)
        realm.valid_tokens.clear()  # e.g. Keycloak restarted
        assert len(await kc.users(0, 100, None)) == len(realm.users)
    assert realm.issued == 2


async def test_a_refused_client_is_unavailable_saying_it_may_not(debug_log):
    realm = AdminRealm()
    client = KeycloakAdmin(
        make_settings(
            keycloak_url=URL, keycloak_user_admin_client_id=ADMIN_CLIENT, keycloak_user_admin_client_secret="wrong"
        ),
        transport=httpx.MockTransport(realm),
    )
    with pytest.raises(Refused) as refused:
        async with client.connect() as kc:
            await kc.users(0, 1, None)
    assert (refused.value.kind, refused.value.message) == ("unavailable", NOT_ALLOWED)
    secret_free(str(refused.value) + repr(refused.value.as_dict()) + debug_log.text, realm)
    assert "wrong" not in debug_log.text


@pytest.mark.parametrize("answer", [httpx.Response(200, json=[]), httpx.Response(200, text="<html>")])
async def test_an_unusable_token_answer_is_unavailable(answer):
    client = KeycloakAdmin(
        make_settings(
            keycloak_url=URL, keycloak_user_admin_client_id=ADMIN_CLIENT, keycloak_user_admin_client_secret="x"
        ),
        transport=httpx.MockTransport(lambda request: answer),
    )
    with pytest.raises(Refused) as refused:
        async with client.connect() as kc:
            await kc.users(0, 1, None)
    assert refused.value.kind == "unavailable"


# Reading users and roles -----------------------------------------------------------------------------------------


async def test_users_and_one_user():
    realm = AdminRealm()
    anna = realm.add_user("anna", realm=("kms-admin",), clients={"scorpio": ("Factory-Admin",)})
    realm.add_user("bob.smith")
    async with admin(realm).connect() as kc:
        listed = await kc.users(0, 2, "smith")
        assert [u["username"] for u in listed] == ["bob.smith"]
        assert (await kc.user(anna))["username"] == "anna"
        mappings = await kc.mappings(anna)
        assert [r["name"] for r in mappings["realm"]] == ["kms-admin"]
        assert [r["name"] for r in mappings["clients"]["scorpio"]["roles"]] == ["Factory-Admin"]
        assert mappings["clients"]["scorpio"]["id"] == "uuid-scorpio"
        assert await kc.effective_realm_roles(anna) == {"kms-admin"}
    method, path, _ = next(r for r in realm.requests if r[1] == f"{ADMIN}/users")
    assert method == "GET"


async def test_the_list_asks_for_full_representations():
    seen = []
    realm = AdminRealm()

    def spy(request):
        seen.append(dict(request.url.params))
        return realm(request)

    client = KeycloakAdmin(admin(realm)._s, transport=httpx.MockTransport(spy))
    async with client.connect() as kc:
        await kc.users(25, 26, "x")
    assert {"first": "25", "max": "26", "search": "x", "briefRepresentation": "false"} in seen


async def test_mappings_of_a_user_without_any():
    realm = AdminRealm()
    uid = realm.add_user("plain")
    async with admin(realm).connect() as kc:
        assert await kc.mappings(uid) == {"realm": [], "clients": {}}


async def test_roles_are_found_among_those_the_user_may_be_given():
    realm = AdminRealm()
    uid = realm.add_user("anna", realm=("kms-admin",), clients={"scorpio": ("Factory-Reader",)})
    async with admin(realm).connect() as kc:
        realm_roles = {r["name"]: r for r in await kc.available_realm_roles(uid)}
        assert realm_roles["Tenant-Admin"] == {"id": "realm-Tenant-Admin", "name": "Tenant-Admin"}
        assert "kms-admin" not in realm_roles  # held directly
        found = await kc.available_client_role(uid, "fuseki", "Factory-Reader")
        assert found == ("uuid-fuseki", {"id": "fuseki-Factory-Reader", "name": "Factory-Reader"})
        assert await kc.available_client_role(uid, "scorpio", "Factory-Reader") is None  # held directly
        assert await kc.available_client_role(uid, "fuseki", "Factory-Writer") is None  # not in the realm
        assert await kc.available_client_role(uid, "knowledge", "Factory-Reader") is None  # no such client
    searched = [(p, q) for m, p, q in realm.requests if "/ui-ext/" in p]
    assert searched and all(p == f"/auth/admin/realms/iff/ui-ext/available-roles/users/{uid}" for p, _ in searched)
    # Neither the realm's roles nor its clients are read: the client holds only manage-users.
    assert not [p for _, p, _ in realm.admin_requests() if p.split("/")[5] in ("roles", "clients")]


async def test_client_roles_are_searched_page_by_page(monkeypatch):
    import app.users.keycloak_admin as keycloak_admin

    monkeypatch.setattr(keycloak_admin, "AVAILABLE_PAGE", 2)
    realm = AdminRealm()
    for n in range(5):
        realm.add_client(f"a-{n}", "Factory-Reader")
    uid = realm.add_user("anna")
    pages = []
    realm_call = realm.__call__

    def recording(request):
        if "/ui-ext/" in request.url.path:
            pages.append(dict(request.url.params))
        return realm_call(request)

    async with KeycloakAdmin(admin(realm)._s, transport=httpx.MockTransport(recording)).connect() as kc:
        found = await kc.available_client_role(uid, "scorpio", "Factory-Reader")
    assert found == ("uuid-scorpio", {"id": "scorpio-Factory-Reader", "name": "Factory-Reader"})
    assert [p["first"] for p in pages] == ["0", "2", "4", "6"]
    assert {(p["max"], p["search"]) for p in pages} == {("2", "Factory-Reader")}


async def test_reading_the_realms_roles_or_clients_is_refused_to_the_client():
    """The fake refuses what Keycloak refuses to manage-users alone, so a test fails if XANA reads them again."""
    realm = AdminRealm()
    async with admin(realm).connect() as kc:
        for path in ("/roles/kms-admin", "/clients"):
            with pytest.raises(Refused) as refused:
                await kc._expect("GET", path, 200)
            assert (refused.value.kind, refused.value.message) == ("unavailable", NOT_ALLOWED)


async def test_an_unknown_user_is_not_found():
    realm = AdminRealm()
    async with admin(realm).connect() as kc:
        for call in (kc.user, kc.mappings, kc.effective_realm_roles, kc.available_realm_roles, kc.logout, kc.delete):
            with pytest.raises(Refused) as refused:
                await call("no-such-user")
            assert refused.value.kind == "not_found", call
            assert KEYCLOAK_BODY not in refused.value.message


# Changing users --------------------------------------------------------------------------------------------------


async def test_create_reset_update_map_logout_and_delete(debug_log):
    realm = AdminRealm()
    async with admin(realm).connect() as kc:
        uid = await kc.create(
            {"username": "anna", "firstName": "Anna", "lastName": "Berg", "email": "anna@example.org", "enabled": True}
        )
        assert realm.users[uid]["username"] == "anna"
        await kc.reset_password(uid, "Temp0rary-pw-value")
        assert realm.passwords[uid] == ("Temp0rary-pw-value", True)
        await kc.update(uid, {**realm.users[uid], "enabled": False})
        assert realm.users[uid]["enabled"] is False
        client_uuid, reader = await kc.available_client_role(uid, "scorpio", "Factory-Reader")
        kms = next(r for r in await kc.available_realm_roles(uid) if r["name"] == "kms-admin")
        await kc.add_client_roles(uid, client_uuid, [reader])
        await kc.add_realm_roles(uid, [kms])
        assert realm.held(uid) == {("scorpio", "Factory-Reader"), (None, "kms-admin")}
        await kc.remove_client_roles(uid, client_uuid, [reader])
        await kc.remove_realm_roles(uid, [kms])
        assert realm.held(uid) == set()
        await kc.logout(uid)
        assert realm.logged_out == [uid]
        await kc.delete(uid)
        assert uid not in realm.users
    assert "Temp0rary-pw-value" not in debug_log.text
    mapped = realm.mapping_requests()[0]
    assert mapped[2] == [{"id": "scorpio-Factory-Reader", "name": "Factory-Reader"}]


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        ({"errorMessage": "User exists with same username"}, "The username is taken."),
        ({"errorMessage": "User exists with same email"}, "The e-mail is taken."),
        ({"errorMessage": KEYCLOAK_BODY}, "The username or e-mail is taken."),
        ("not json", "The username or e-mail is taken."),
    ],
)
async def test_a_taken_name_is_a_conflict(answer, message):
    realm = AdminRealm()
    realm.create_status = (409, answer)
    async with admin(realm).connect() as kc:
        with pytest.raises(Refused) as refused:
            await kc.create({"username": "anna"})
    assert (refused.value.kind, refused.value.message) == ("conflict", message)


@pytest.mark.parametrize(
    ("answer", "message", "field"),
    [
        ({"field": "email", "errorMessage": "error-invalid-email"}, "The e-mail is not valid.", "email"),
        ({"field": "username", "errorMessage": KEYCLOAK_BODY}, "The username is not valid.", "username"),
        ({"field": "firstName", "errorMessage": "x"}, "The first name is not valid.", "firstName"),
        ({"field": "lastName", "errorMessage": "x"}, "The last name is not valid.", "lastName"),
        (
            {"field": "secretField", "errorMessage": KEYCLOAK_BODY},
            "The identity provider refused the user's details.",
            None,
        ),
        ([], "The identity provider refused the user's details.", None),
    ],
)
async def test_refused_details_are_invalid_in_our_own_words(answer, message, field):
    realm = AdminRealm()
    realm.create_status = (400, answer)
    async with admin(realm).connect() as kc:
        with pytest.raises(Refused) as refused:
            await kc.create({"username": "anna"})
    assert (refused.value.kind, refused.value.message) == ("invalid", message)
    assert refused.value.details == ({"field": field} if field else None)


async def test_a_creation_without_a_location_is_unavailable():
    realm = AdminRealm()
    realm.create_status = (201, {})
    async with admin(realm).connect() as kc:
        with pytest.raises(Refused) as refused:
            await kc.create({"username": "anna"})
    assert refused.value.kind == "unavailable"


# Mapped failures -------------------------------------------------------------------------------------------------


async def test_an_unreachable_provider_is_unavailable(debug_log):
    realm = AdminRealm()
    realm.down = True
    with pytest.raises(Refused) as refused:
        async with admin(realm).connect() as kc:
            await kc.users(0, 1, None)
    assert (refused.value.kind, refused.value.message) == ("unavailable", UNREACHABLE)


async def test_a_provider_going_down_between_calls_is_unavailable():
    realm = AdminRealm()
    async with admin(realm).connect() as kc:
        await kc.users(0, 1, None)
        realm.down = True
        with pytest.raises(Refused) as refused:
            await kc.users(0, 1, None)
    assert refused.value.message == UNREACHABLE


@pytest.mark.parametrize(
    ("status", "message"),
    [(500, UNREACHABLE), (503, UNREACHABLE), (403, NOT_ALLOWED), (401, NOT_ALLOWED)],
)
async def test_provider_failures_are_mapped(status, message, debug_log):
    realm = AdminRealm()
    realm.fail("GET", "/users", status)
    realm.fail("POST", "/users", status)
    async with admin(realm).connect() as kc:
        for call in (kc.users(0, 1, None), kc.create({"username": "x"})):
            with pytest.raises(Refused) as refused:
                await call
            assert (refused.value.kind, refused.value.message) == ("unavailable", message)
            secret_free(str(refused.value), realm)
    secret_free(debug_log.text, realm)


async def test_an_unexpected_status_is_unavailable_without_the_body():
    realm = AdminRealm()
    realm.fail("GET", "/users", 418)
    async with admin(realm).connect() as kc:
        with pytest.raises(Refused) as refused:
            await kc.users(0, 1, None)
    assert refused.value.kind == "unavailable"
    assert refused.value.message == "The identity provider gave an unexpected answer (HTTP 418)."


@pytest.mark.parametrize("answer", ["not json", {"an": "object"}])
async def test_an_unexpected_body_is_unavailable(answer):
    realm = AdminRealm()

    def odd(request):
        if request.url.path == TOKEN:
            return realm(request)
        return httpx.Response(200, json=answer) if isinstance(answer, dict) else httpx.Response(200, text=answer)

    client = KeycloakAdmin(admin(realm)._s, transport=httpx.MockTransport(odd))
    async with client.connect() as kc:
        for call in (kc.users(0, 1, None), kc.effective_realm_roles("u")):
            with pytest.raises(Refused) as refused:
                await call
            assert refused.value.kind == "unavailable"


async def test_no_log_line_or_error_holds_the_token_secret_or_body(debug_log):
    realm = AdminRealm()
    realm.fail("PUT", "/users/.*/reset-password", 500)
    uid = realm.add_user("anna")
    async with admin(realm).connect() as kc:
        with pytest.raises(Refused) as refused:
            await kc.reset_password(uid, "Another-Temp0rary")
    text = debug_log.text + str(refused.value)
    secret_free(text, realm)
    assert "Another-Temp0rary" not in text
    assert realm.issued == 1  # a token was used, and is not in the text
