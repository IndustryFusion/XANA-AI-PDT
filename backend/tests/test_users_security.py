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
"""The guards of user management (task 3.6), written before them.

(a) Only the three role sets are ever granted, even when Keycloak would map any role (as `xana-user-admin`'s
`manage-users` does for the roles it holds); (b) every route refuses whoever isn't a tenant superuser before Keycloak
is asked anything; (c) no tenant superuser, the caller included, is created or changed through the API.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.api.operator import NO_SESSION
from tests.users_support import HEADER, AdminRealm, sign_in, users_app

NOT_SUPERUSER = "Only an operator with the realm role Tenant-Admin can do this."
INSTALLER = "Tenant superusers are managed by the installer."

# Every user management route. A route added without being listed here fails `test_every_route_is_listed`.
ROUTES = [
    ("GET", "/api/users"),
    ("POST", "/api/users"),
    ("GET", "/api/users/actions"),
    ("PUT", "/api/users/{user_id}/roles"),
    ("POST", "/api/users/{user_id}/disable"),
    ("POST", "/api/users/{user_id}/enable"),
    ("POST", "/api/users/{user_id}/reset-password"),
    ("DELETE", "/api/users/{user_id}"),
]
NEW_USER = {"username": "anna", "firstName": "Anna", "lastName": "Berg", "email": "anna@example.org"}


def call(client, method, template, user_id="id-somebody", body=None):
    path = template.replace("{user_id}", user_id)
    if body is None:
        body = {
            ("POST", "/api/users"): {**NEW_USER, "roleSets": ["factory-reader"]},
            ("PUT", "/api/users/{user_id}/roles"): {"roleSets": ["factory-reader"]},
            ("DELETE", "/api/users/{user_id}"): {"confirm": "somebody"},
        }.get((method, template))
    return client.request(method, path, json=body, headers=HEADER)


def test_every_route_is_listed():
    app = users_app()
    listed = {
        (method.upper(), path)
        for path, operations in app.openapi()["paths"].items()
        if path == "/api/users" or path.startswith("/api/users/")
        for method in operations
    }
    assert listed == set(ROUTES)


# (b) Only a tenant superuser, before anything reaches Keycloak ----------------------------------------------------


@pytest.mark.parametrize(("method", "template"), ROUTES)
def test_without_a_session_every_route_answers_401_and_asks_keycloak_nothing(method, template):
    realm = AdminRealm()
    realm.accept_any_mapping = True
    with TestClient(users_app(realm)) as client:
        answer = call(client, method, template, realm.add_user("somebody"))
    assert answer.status_code == 401
    assert answer.json()["error"] == {"kind": "unauthorized", "message": NO_SESSION}
    assert realm.requests == []


@pytest.mark.parametrize("operator", ["admin", "reader", "kms", "client-tenant"])
@pytest.mark.parametrize(("method", "template"), ROUTES)
def test_whoever_is_not_a_tenant_superuser_is_refused_before_keycloak(method, template, operator):
    realm = AdminRealm()
    realm.accept_any_mapping = True
    somebody = realm.add_user("somebody")
    with TestClient(users_app(realm)) as client:
        sign_in(client, operator)
        answer = call(client, method, template, somebody)
    assert answer.status_code == 403, answer.text  # signed in, but without the role: 401 stays for no session
    assert answer.json()["error"] == {"kind": "unauthorized", "message": NOT_SUPERUSER}
    assert realm.requests == []
    assert realm.users[somebody]["enabled"] is True and "anna" not in {u["username"] for u in realm.users.values()}


@pytest.mark.parametrize(("method", "template"), [r for r in ROUTES if r[0] != "GET"])
def test_a_change_without_the_request_header_is_refused_before_keycloak(method, template):
    realm = AdminRealm()
    with TestClient(users_app(realm)) as client:
        sign_in(client, "tenant")
        answer = client.request(method, template.replace("{user_id}", "id-x"), json={})
    assert answer.status_code == 403
    assert realm.requests == []


# (a) Nothing outside the allowlist, even when Keycloak would map it -----------------------------------------------

OUTSIDE = [
    "Factory-Writer",
    "Tenant-Admin",
    "realm-admin",
    "manage-users",
    "no-such-set",
    {"client": "alerta", "role": "admin"},
    {"client": "realm-management", "role": "manage-users"},
    "Factory-Admin",  # a role's name is not a role set
]


@pytest.mark.parametrize("role", OUTSIDE)
def test_creating_with_a_role_outside_the_sets_is_refused_and_nothing_reaches_keycloak(role):
    realm = AdminRealm()
    realm.accept_any_mapping = True
    with TestClient(users_app(realm)) as client:
        sign_in(client, "tenant")
        answer = client.post("/api/users", json={**NEW_USER, "roleSets": ["factory-reader", role]}, headers=HEADER)
    assert answer.status_code == 422, answer.text
    assert answer.json()["error"]["kind"] == "invalid"
    assert realm.admin_requests() == [] and realm.mapping_requests() == []
    assert "anna" not in {u["username"] for u in realm.users.values()}


@pytest.mark.parametrize("role", OUTSIDE)
def test_changing_to_a_role_outside_the_sets_is_refused_and_nothing_is_mapped(role):
    realm = AdminRealm()
    realm.accept_any_mapping = True
    anna = realm.add_user("anna", clients={"scorpio": ("Factory-Reader",), "fuseki": ("Factory-Reader",)})
    with TestClient(users_app(realm)) as client:
        sign_in(client, "tenant")
        answer = client.put(f"/api/users/{anna}/roles", json={"roleSets": [role]}, headers=HEADER)
    assert answer.status_code == 422, answer.text
    assert answer.json()["error"]["kind"] == "invalid"
    assert realm.mapping_requests() == []
    assert realm.held(anna) == {("scorpio", "Factory-Reader"), ("fuseki", "Factory-Reader")}


@pytest.mark.parametrize("body", [{"roleSets": "factory-reader"}, {"roleSets": None}, {}, [], "x"])
def test_role_sets_in_another_form_are_refused(body):
    realm = AdminRealm()
    realm.accept_any_mapping = True
    anna = realm.add_user("anna")
    with TestClient(users_app(realm)) as client:
        sign_in(client, "tenant")
        answer = client.put(f"/api/users/{anna}/roles", json=body, headers=HEADER)
    assert answer.json()["error"]["kind"] == "invalid"
    assert realm.mapping_requests() == []


def test_only_the_sets_roles_are_ever_mapped():
    realm = AdminRealm()
    realm.accept_any_mapping = True
    with TestClient(users_app(realm)) as client:
        sign_in(client, "tenant")
        created = client.post(
            "/api/users",
            json={**NEW_USER, "roleSets": ["factory-admin", "factory-reader", "kms-deployer"]},
            headers=HEADER,
        )
        assert created.status_code == 201, created.text
        anna = created.json()["user"]["id"]
        assert client.put(f"/api/users/{anna}/roles", json={"roleSets": []}, headers=HEADER).status_code == 200
    mapped = {(path.rsplit("/", 1)[-1], role["name"]) for _, path, body in realm.mapping_requests() for role in body}
    assert mapped == {
        ("uuid-scorpio", "Factory-Admin"),
        ("uuid-fuseki", "Factory-Admin"),
        ("uuid-scorpio", "Factory-Reader"),
        ("uuid-fuseki", "Factory-Reader"),
        ("realm", "kms-admin"),
    }


# (c) Tenant superusers can't be made or changed through the API ----------------------------------------------------

CHANGES = [
    ("PUT", "/api/users/{user_id}/roles", {"roleSets": []}),
    ("PUT", "/api/users/{user_id}/roles", {"roleSets": ["factory-admin"]}),
    ("POST", "/api/users/{user_id}/disable", None),
    ("POST", "/api/users/{user_id}/enable", None),
    ("POST", "/api/users/{user_id}/reset-password", None),
    ("DELETE", "/api/users/{user_id}", "confirm"),
]


def test_a_tenant_superuser_cant_be_created():
    realm = AdminRealm()
    realm.accept_any_mapping = True
    with TestClient(users_app(realm)) as client:
        sign_in(client, "tenant")
        answer = client.post("/api/users", json={**NEW_USER, "roleSets": ["Tenant-Admin"]}, headers=HEADER)
    assert answer.json()["error"]["kind"] == "invalid"
    assert realm.admin_requests() == []


def _changes_sent(realm):
    return [r for r in realm.admin_requests() if r[0] != "GET"]


@pytest.mark.parametrize(("method", "template", "body"), CHANGES)
@pytest.mark.parametrize("target", ["tenant", "other-tenant", "composite"])
def test_a_tenant_superuser_cant_be_changed_the_caller_included(method, template, body, target):
    realm = AdminRealm()
    realm.accept_any_mapping = True
    realm.add_realm_role("superusers")
    realm.composites["superusers"] = {"Tenant-Admin"}
    composite = realm.add_user("composite", realm=("superusers",), clients={"scorpio": ("Factory-Admin",)})
    target_id = composite if target == "composite" else f"id-{target}"
    app = users_app(realm)
    before = (dict(realm.users[target_id]), realm.held(target_id))
    with TestClient(app) as client:
        sign_in(client, "tenant")
        payload = {"confirm": realm.users[target_id]["username"]} if body == "confirm" else body
        answer = call(client, method, template, target_id, payload)
    assert answer.status_code == 409, answer.text
    assert answer.json()["error"] == {"kind": "conflict", "message": INSTALLER}
    assert _changes_sent(realm) == []
    assert (realm.users[target_id], realm.held(target_id)) == before
    assert target_id not in realm.passwords and target_id not in realm.logged_out


def test_the_caller_cant_change_themselves_even_when_the_realm_says_otherwise():
    """A caller whose token says Tenant-Admin, while their user in the realm lost the role: still oneself."""
    realm = AdminRealm()
    with TestClient(users_app(realm)) as client:
        realm.realm_mappings["id-tenant"].clear()
        sign_in(client, "tenant")
        answer = client.post("/api/users/id-tenant/disable", headers=HEADER)
    assert answer.json()["error"] == {"kind": "conflict", "message": INSTALLER}
    assert _changes_sent(realm) == []


# (d) Holders of a realm-management role, and a caller without a `sub` ---------------------------------------------

REALM_ADMIN = "This user administers the realm and is managed by the installer."


@pytest.mark.parametrize(("method", "template", "body"), CHANGES)
@pytest.mark.parametrize("held", [("view-users",), ("manage-users", "query-users"), ("realm-admin",)])
def test_a_holder_of_a_realm_management_role_cant_be_changed(method, template, body, held):
    """The installer's realm user holds manage-users directly: XANA must not change it, nor any other holder."""
    realm = AdminRealm()
    realm.accept_any_mapping = True
    target_id = realm.add_user("installer", clients={"realm-management": held, "scorpio": ("Factory-Admin",)})
    before = (dict(realm.users[target_id]), realm.held(target_id))
    with TestClient(users_app(realm)) as client:
        sign_in(client, "tenant")
        payload = {"confirm": "installer"} if body == "confirm" else body
        answer = call(client, method, template, target_id, payload)
    assert answer.status_code == 409, answer.text
    assert answer.json()["error"] == {"kind": "conflict", "message": REALM_ADMIN}
    assert _changes_sent(realm) == []
    assert (realm.users[target_id], realm.held(target_id)) == before


CHANGES = [r for r in ROUTES if r[0] != "GET" and "{user_id}" in r[1]]


@pytest.mark.parametrize(("method", "template"), CHANGES)
def test_a_realm_administrator_through_a_group_is_refused_every_change(method, template):
    """The user's own mappings don't show it, as a group's member holds nothing directly."""
    realm = AdminRealm()
    ines = realm.add_user("ines")
    realm.group_roles[ines] = {("realm-management", "view-users")}
    with TestClient(users_app(realm)) as client:
        sign_in(client, "tenant")
        answer = call(client, method, template, ines)
        (listed,) = [u for u in client.get("/api/users").json()["users"] if u["id"] == ines]
    assert answer.status_code == 409 and answer.json()["error"]["kind"] == "conflict", answer.text
    assert listed["readOnly"] is True
    assert _changes_sent(realm) == []


def test_other_roles_through_a_group_make_nobody_an_administrator():
    realm = AdminRealm()
    anna = realm.add_user("anna")
    realm.group_roles[anna] = {("scorpio", "Factory-Reader")}
    with TestClient(users_app(realm)) as client:
        sign_in(client, "tenant")
        assert client.post(f"/api/users/{anna}/disable", headers=HEADER).status_code == 200


def test_more_effective_roles_than_can_be_read_count_as_an_administrator():
    realm = AdminRealm()
    anna = realm.add_user("anna")
    realm.add_client("many", *(f"r{n:04}" for n in range(1001)))
    realm.group_roles[anna] = {("many", f"r{n:04}") for n in range(1001)}
    with TestClient(users_app(realm)) as client:
        sign_in(client, "tenant")
        assert client.post(f"/api/users/{anna}/disable", headers=HEADER).status_code == 409


@pytest.mark.parametrize(("method", "template"), [r for r in ROUTES if r[0] != "GET"])
def test_a_caller_whose_token_names_no_subject_is_refused_every_change(method, template):
    realm = AdminRealm()
    somebody = realm.add_user("somebody", user_id="id-somebody")
    with TestClient(users_app(realm)) as client:
        sign_in(client, "tenant")
        # Both tokens of the sign-in name the user, or it fails; should that ever slip, nothing is changed.
        (session,) = client.app.state.session._sessions.values()
        session.subject = ""
        answer = call(client, method, template, somebody)
        assert client.get("/api/users").status_code == 200  # reading stays
    assert answer.status_code == 409, answer.text
    assert answer.json()["error"]["kind"] == "conflict"
    assert "doesn't name the operator" in answer.json()["error"]["message"]
    assert _changes_sent(realm) == []


def test_the_last_check_before_a_mapping_refuses_a_role_outside_the_sets():
    """Even when a role outside the sets reached the mapping step, it is not sent."""
    import asyncio

    import httpx

    from app.errors import Refused
    from app.users.keycloak_admin import KeycloakAdmin
    from app.users.record import UserAdminLog
    from app.users.roles import RoleRef
    from app.users.service import Act, UserManagement
    from tests.conftest import make_settings
    from tests.users_support import ADMIN_CLIENT, ADMIN_SECRET, URL

    settings = make_settings(
        keycloak_url=URL, keycloak_user_admin_client_id=ADMIN_CLIENT, keycloak_user_admin_client_secret=ADMIN_SECRET
    )
    realm = AdminRealm()
    realm.accept_any_mapping = True
    anna = realm.add_user("anna")
    users = UserManagement(
        settings, KeycloakAdmin(settings, transport=httpx.MockTransport(realm)), UserAdminLog(None), True
    )

    async def map_outside(role: RoleRef, client_uuid: str | None) -> None:
        async with users.admin.connect() as kc:
            await users._add(kc, Act("roles"), anna, [(role, client_uuid, {"id": "x", "name": role.name})])

    for role, client_uuid in [
        (RoleRef("Tenant-Admin"), None),
        (RoleRef("manage-users", "realm-management"), "uuid-realm-management"),
        (RoleRef("Factory-Writer", "scorpio"), "uuid-scorpio"),
    ]:
        with pytest.raises(Refused) as refused:
            asyncio.run(map_outside(role, client_uuid))
        assert refused.value.kind == "invalid" and role.label in refused.value.message
    assert realm.mapping_requests() == []
