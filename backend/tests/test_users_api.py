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
"""The user management routes against a fake Keycloak admin API: who may use them, listing, the lifecycle of a user,
the identity provider's answers and the record's log line. The guards' own tests are in `test_users_security.py`."""

from __future__ import annotations

import json
import logging
import string

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.main import create_app
from app.users import service
from app.users.keycloak_admin import NOT_ALLOWED, UNREACHABLE
from app.users.service import INSTALLER, NO_CLIENT, SIGN_IN_OFF, temporary_password
from tests.conftest import make_settings
from tests.users_support import (
    ADMIN,
    ADMIN_SECRET,
    HEADER,
    KEYCLOAK_BODY,
    AdminRealm,
    sign_in,
    users_app,
)

NOT_SUPERUSER = "Only an operator with the realm role Tenant-Admin can do this."
ANNA = {"username": "anna", "firstName": "Anna", "lastName": "Berg", "email": "anna@example.org"}
BOTH_READER = {"scorpio": ("Factory-Reader",), "fuseki": ("Factory-Reader",)}


@pytest.fixture
def log(caplog):
    caplog.set_level(logging.DEBUG)
    return caplog


def records(caplog):
    return [
        json.loads(r.getMessage().split(" ", 1)[1]) for r in caplog.records if r.getMessage().startswith("user_admin ")
    ]


def nothing_secret(text, realm, *passwords):
    assert ADMIN_SECRET not in text
    assert KEYCLOAK_BODY not in text
    assert "admin-access-token" not in text
    for password in passwords:
        assert password not in text


@pytest.fixture
def realm():
    return AdminRealm()


@pytest.fixture
def tenant(realm):
    """A client signed in as the tenant superuser."""
    with TestClient(users_app(realm)) as client:
        sign_in(client, "tenant")
        yield client


# Only a tenant superuser -----------------------------------------------------------------------------------------


def test_another_browsers_superuser_does_not_count(realm):
    with TestClient(users_app(realm)) as client:
        sign_in(client, "tenant")
        assert client.app.state.session.count == 1
        client.cookies.clear()  # another browser, without that session's cookie
        answer = client.post("/api/users", json={**ANNA, "roleSets": []}, headers=HEADER)
        assert answer.status_code == 401
    assert "anna" not in {u["username"] for u in realm.users.values()}
    assert realm.requests == []


def test_a_factory_admin_is_refused_which_the_audit_log_records(realm, log, caplog):
    """Not the Users area's own record: it holds what superusers did, and nobody else can write to it."""
    with caplog.at_level("INFO", logger="xana.audit"), TestClient(users_app(realm)) as client:
        sign_in(client, "admin")
        caplog.clear()
        answer = client.post("/api/users", json={**ANNA, "roleSets": ["factory-reader"]}, headers=HEADER)
    assert answer.status_code == 403  # signed in without the role, as a reader's write
    assert answer.json()["error"] == {"kind": "unauthorized", "message": NOT_SUPERUSER}
    assert realm.requests == [] and records(log) == []
    (line,) = [r.getMessage() for r in caplog.records if '"event":"request"' in r.getMessage()]
    entry = json.loads(line.removeprefix("audit "))
    assert (entry["sub"], entry["username"], entry["method"], entry["route"], entry["status"]) == (
        "id-admin", "admin", "POST", "/api/users", 403,
    )  # fmt: skip


def test_a_superuser_lists_the_users(tenant, realm):
    answer = tenant.get("/api/users")
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["configured"] is True and body["reason"] is None
    assert "tenant" in {u["username"] for u in body["users"]}


def test_without_the_admin_client_it_is_not_configured(realm):
    with TestClient(users_app(realm, configured=False)) as client:
        sign_in(client, "tenant")
        listed = client.get("/api/users").json()
        created = client.post("/api/users", json={**ANNA, "roleSets": []}, headers=HEADER)
        actions = client.get("/api/users/actions")
        disabled = client.post("/api/users/id-x/disable", headers=HEADER)
    assert (listed["configured"], listed["reason"], listed["users"]) == (False, NO_CLIENT, [])
    assert len(listed["roleSets"]) == 3
    assert created.status_code == 409 and created.json()["error"] == {"kind": "conflict", "message": NO_CLIENT}
    assert actions.status_code == 409 and disabled.status_code == 409
    assert realm.requests == []


def test_without_the_admin_client_a_non_superuser_is_still_refused_first(realm):
    with TestClient(users_app(realm, configured=False)) as client:
        sign_in(client, "reader")
        assert client.get("/api/users").json()["error"]["message"] == NOT_SUPERUSER


def test_with_sign_in_off_it_is_not_configured(log):
    app = create_app(make_settings(llm_provider="scripted"))
    with TestClient(app) as client:
        listed = client.get("/api/users").json()
        created = client.post("/api/users", json={**ANNA, "roleSets": []})
    assert (listed["configured"], listed["reason"]) == (False, SIGN_IN_OFF)
    assert created.status_code == 409 and created.json()["error"]["message"] == SIGN_IN_OFF
    assert records(log)[0]["outcome"] == "refused"


# List and search -------------------------------------------------------------------------------------------------


def test_the_list_names_the_three_role_sets(tenant):
    sets = tenant.get("/api/users").json()["roleSets"]
    assert [(s["id"], s["name"], [r["label"] for r in s["roles"]]) for s in sets] == [
        ("factory-admin", "Factory-Admin", ["Factory-Admin on scorpio", "Factory-Admin on fuseki"]),
        ("factory-reader", "Factory-Reader", ["Factory-Reader on scorpio", "Factory-Reader on fuseki"]),
        ("kms-deployer", "KMS deployer", ["realm role kms-admin"]),
    ]


def test_130_users_a_page_of_100_says_more_follow(realm):
    for n in range(130):
        realm.add_user(f"a-user-{n:03}")
    with TestClient(users_app(realm)) as client:
        sign_in(client, "tenant")
        first = client.get("/api/users", params={"max": 100}).json()
        second = client.get("/api/users", params={"first": 100, "max": 100}).json()
        default = client.get("/api/users").json()
    assert len(first["users"]) == 100 and first["more"] is True
    # The realm's service account of the user management client is in neither the pages nor the total.
    people = len([u for u in realm.users.values() if not u.get("serviceAccountClientId")])
    assert (first["first"], first["max"], first["total"]) == (0, 100, people)
    assert len(second["users"]) == people - 100
    assert [u["username"] for u in first["users"]][:2] == ["a-user-000", "a-user-001"]
    assert second["more"] is False and "a-user-129" in {u["username"] for u in second["users"]}
    assert len(default["users"]) == 25 and default["max"] == 25


@pytest.mark.parametrize("params", [{"max": 101}, {"max": 0}, {"first": -1}, {"max": "many"}, {"search": "x" * 201}])
def test_paging_out_of_bounds_is_invalid(tenant, realm, params):
    answer = tenant.get("/api/users", params=params)
    assert answer.status_code == 422 and answer.json()["error"]["kind"] == "invalid"
    assert realm.admin_requests() == []


def test_search(tenant, realm):
    realm.add_user("jsmith")
    realm.add_user("mary", last="Smithson")
    realm.add_user("zoe", email="zoe@smith.example")
    realm.add_user("nobody")
    listed = tenant.get("/api/users", params={"search": "smith"}).json()["users"]
    assert {u["username"] for u in listed} == {"jsmith", "mary", "zoe"}


def test_each_user_with_its_details_and_role_sets(tenant, realm):
    anna = realm.add_user(
        "anna",
        first="Anna",
        last="Berg",
        clients={"scorpio": ("Factory-Admin", "Factory-Writer"), "fuseki": ("Factory-Reader",)},
        realm=("kms-admin",),
        required=("UPDATE_PASSWORD",),
        enabled=False,
    )
    listed = {u["username"]: u for u in tenant.get("/api/users").json()["users"]}
    assert listed["anna"] == {
        "id": anna,
        "username": "anna",
        "firstName": "Anna",
        "lastName": "Berg",
        "email": "anna@example.org",
        "enabled": False,
        "passwordChangePending": True,
        "tenantAdmin": False,
        "readOnly": False,
        "roleSets": {
            "factory-admin": {"state": "partial", "missing": ["Factory-Admin on fuseki"], "inherited": []},
            "factory-reader": {"state": "partial", "missing": ["Factory-Reader on scorpio"], "inherited": []},
            "kms-deployer": {"state": "held", "missing": [], "inherited": []},
        },
    }
    assert listed["tenant"]["tenantAdmin"] is True and listed["other-tenant"]["tenantAdmin"] is True
    assert listed["tenant"]["readOnly"] is True and listed["other-tenant"]["readOnly"] is True
    assert listed["reader"]["tenantAdmin"] is False and listed["reader"]["readOnly"] is False


def test_a_realm_administrator_is_listed_read_only(tenant, realm):
    realm.add_user("installer", clients={"realm-management": ("manage-users", "view-users")})
    listed = {u["username"]: u for u in tenant.get("/api/users", params={"max": 100}).json()["users"]}
    assert (listed["installer"]["tenantAdmin"], listed["installer"]["readOnly"]) == (False, True)


def test_service_accounts_count_neither_in_the_total_nor_in_a_page(realm):
    # Service accounts that match the search and sort first, where Keycloak's own paging would count them.
    for client in ("aa", "ab", "ac"):
        realm.add_service_account(client)
        realm.users[realm.by_name(f"service-account-{client}")]["username"] = f"a-person-sa-{client}"
    for n in range(4):
        realm.add_user(f"b-person-{n}")
    with TestClient(users_app(realm)) as client:
        sign_in(client, "tenant")
        first = client.get("/api/users", params={"search": "person", "max": 3}).json()
        second = client.get("/api/users", params={"search": "person", "first": 3, "max": 3}).json()
        everybody = client.get("/api/users", params={"max": 100}).json()
    people = sorted(u["username"] for u in realm.users.values() if not u.get("serviceAccountClientId"))
    assert [u["username"] for u in first["users"]] == ["b-person-0", "b-person-1", "b-person-2"]
    assert (first["total"], first["more"]) == (4, True)
    assert ([u["username"] for u in second["users"]], second["more"]) == (["b-person-3"], False)
    assert everybody["total"] == len(people) == len(everybody["users"])
    assert sorted(u["username"] for u in everybody["users"]) == people


def test_a_scan_that_stops_early_says_more_follow(realm, monkeypatch):
    monkeypatch.setattr(service, "SCAN_PAGE", 2)
    monkeypatch.setattr(service, "SCAN_PAGES", 2)
    for n in range(6):
        realm.add_user(f"c-person-{n}")
    with TestClient(users_app(realm)) as client:
        sign_in(client, "tenant")
        answer = client.get("/api/users", params={"search": "c-person", "max": 100}).json()
    assert (len(answer["users"]), answer["total"], answer["more"]) == (4, 4, True)


def test_service_accounts_are_not_listed_and_not_found(tenant, realm):
    account = realm.add_service_account("xana")
    listed = {u["id"] for u in tenant.get("/api/users", params={"max": 100}).json()["users"]}
    assert account not in listed
    for method, path, body in [
        ("PUT", f"/api/users/{account}/roles", {"roleSets": []}),
        ("POST", f"/api/users/{account}/disable", None),
        ("POST", f"/api/users/{account}/enable", None),
        ("POST", f"/api/users/{account}/reset-password", None),
        ("DELETE", f"/api/users/{account}", {"confirm": "service-account-xana"}),
    ]:
        answer = tenant.request(method, path, json=body, headers=HEADER)
        assert answer.status_code == 404 and answer.json()["error"]["kind"] == "not_found", path
    assert realm.users[account]["enabled"] is True and account not in realm.logged_out


# Create ----------------------------------------------------------------------------------------------------------


def test_create_a_reader(tenant, realm, log):
    answer = tenant.post("/api/users", json={**ANNA, "roleSets": ["factory-reader"]}, headers=HEADER)
    assert answer.status_code == 201, answer.text
    body = answer.json()
    password = body["temporaryPassword"]
    anna = realm.by_name("anna")
    assert body["user"] == {
        "id": anna,
        "username": "anna",
        "firstName": "Anna",
        "lastName": "Berg",
        "email": "anna@example.org",
        "enabled": True,
        "passwordChangePending": True,
        "tenantAdmin": False,
        "readOnly": False,
        "roleSets": {
            "factory-admin": {
                "state": "none",
                "missing": ["Factory-Admin on scorpio", "Factory-Admin on fuseki"],
                "inherited": [],
            },
            "factory-reader": {"state": "held", "missing": [], "inherited": []},
            "kms-deployer": {"state": "none", "missing": ["realm role kms-admin"], "inherited": []},
        },
    }
    assert realm.users[anna]["enabled"] is True and realm.users[anna]["requiredActions"] == ["UPDATE_PASSWORD"]
    assert realm.held(anna) == {("scorpio", "Factory-Reader"), ("fuseki", "Factory-Reader")}
    assert realm.passwords[anna] == (password, True)
    # Handed over once: no later answer, log line or record holds it.
    later = tenant.get("/api/users").text + tenant.get("/api/users/actions").text
    nothing_secret(later + log.text, realm, password)
    (entry,) = records(log)
    assert (entry["action"], entry["targetId"], entry["targetUsername"], entry["outcome"]) == (
        "create",
        anna,
        "anna",
        "succeeded",
    )
    assert (entry["setsBefore"], entry["setsAfter"]) == ([], ["factory-reader"])
    assert entry["rolesGranted"] == ["Factory-Reader on scorpio", "Factory-Reader on fuseki"]
    assert entry["rolesRemoved"] == []
    assert (entry["operatorId"], entry["operatorUsername"]) == ("id-tenant", "tenant")
    # The user first, then its roles, looked up for it: never the realm's roles or clients.
    paths = [(m, p.removeprefix(ADMIN)) for m, p, _ in realm.admin_requests()]
    created = paths.index(("POST", "/users"))
    assert all(i > created for i, (_, p) in enumerate(paths) if "available" in p)
    assert not [p for _, p in paths if p.startswith(("/roles", "/clients"))]


def test_the_temporary_password_is_20_secure_letters_and_digits(monkeypatch):
    drawn = []
    real = service.secrets.choice

    def choice(alphabet):
        drawn.append(alphabet)
        return real(alphabet)

    monkeypatch.setattr(service.secrets, "choice", choice)
    passwords = {temporary_password() for _ in range(200)}
    assert len(passwords) == 200
    for password in passwords:
        assert len(password) == 20 >= 16
        assert set(password) <= set(string.ascii_letters + string.digits)
        assert any(c.isdigit() for c in password) and any(c.isupper() for c in password)
    assert drawn and set(drawn) == {string.ascii_letters + string.digits}


@pytest.mark.parametrize(
    ("missing", "named"),
    [("username", "username"), ("firstName", "first name"), ("lastName", "last name"), ("email", "e-mail")],
)
@pytest.mark.parametrize("empty", [None, "", "   "])
def test_a_field_missing_is_invalid_and_keycloak_is_not_asked(tenant, realm, missing, named, empty):
    body = {**ANNA, "roleSets": []}
    if empty is None:
        del body[missing]
    else:
        body[missing] = empty
    answer = tenant.post("/api/users", json=body, headers=HEADER)
    assert answer.status_code == 422
    assert answer.json()["error"] == {
        "kind": "invalid",
        "message": f"The {named} is required.",
        "details": {"field": missing},
    }
    assert realm.admin_requests() == []


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"email": "not-an-address"}, "The e-mail is not valid."),
        ({"username": "anna berg"}, "The username must not contain spaces."),
        ({"lastName": "x" * 256}, "The last name is too long."),
    ],
)
def test_invalid_fields_are_named(tenant, realm, change, message):
    answer = tenant.post("/api/users", json={**ANNA, **change, "roleSets": []}, headers=HEADER)
    assert answer.json()["error"]["message"] == message
    assert realm.admin_requests() == []


def test_a_body_that_is_not_an_object_is_invalid(tenant, realm):
    assert tenant.post("/api/users", json=["anna"], headers=HEADER).json()["error"]["kind"] == "invalid"
    assert realm.admin_requests() == []


def test_without_role_sets_the_user_has_none(tenant, realm):
    answer = tenant.post("/api/users", json=ANNA, headers=HEADER)
    assert answer.status_code == 201
    assert realm.held(realm.by_name("anna")) == set() and realm.mapping_requests() == []


def test_a_taken_username_is_a_conflict_and_nothing_changes(tenant, realm, log):
    realm.add_user("anna", email="first-anna@example.org")
    count = len(realm.users)
    answer = tenant.post("/api/users", json={**ANNA, "roleSets": ["factory-reader"]}, headers=HEADER)
    assert answer.status_code == 409
    assert answer.json()["error"] == {"kind": "conflict", "message": "The username is taken."}
    assert len(realm.users) == count and realm.mapping_requests() == []
    assert records(log)[-1]["outcome"] == "refused"


def test_roles_failing_after_the_user_was_made_delete_it_again(tenant, realm, log):
    realm.fail("POST", r"/users/.*/role-mappings/clients/uuid-fuseki", 403)
    answer = tenant.post("/api/users", json={**ANNA, "roleSets": ["factory-reader"]}, headers=HEADER)
    assert answer.status_code == 503
    message = answer.json()["error"]["message"]
    assert "Factory-Reader" in message and "deleted again" in message and NOT_ALLOWED in message
    assert "anna" not in {u["username"] for u in realm.users.values()}
    entry = records(log)[-1]
    assert (entry["outcome"], entry["targetUsername"]) == ("failed", "anna")
    nothing_secret(answer.text + log.text, realm)


def test_a_password_failing_after_the_user_was_made_deletes_it_again(tenant, realm):
    realm.fail("PUT", r"/users/.*/reset-password", 500)
    answer = tenant.post("/api/users", json=ANNA, headers=HEADER)
    assert answer.status_code == 503 and "temporary password" in answer.json()["error"]["message"]
    assert "anna" not in {u["username"] for u in realm.users.values()}


def test_a_half_made_user_that_cant_be_deleted_is_named(tenant, realm, log):
    realm.fail("PUT", r"/users/.*/reset-password", 500)
    realm.fail("DELETE", r"/users/[^/]+", 500)
    answer = tenant.post("/api/users", json=ANNA, headers=HEADER)
    assert "could not be deleted again" in answer.json()["error"]["message"]
    assert records(log)[-1]["outcome"] == "failed"


def test_a_missing_kms_role_deletes_the_new_user_again(log):
    realm = AdminRealm(realm_roles=("Tenant-Admin",))
    with TestClient(users_app(realm)) as client:
        sign_in(client, "tenant")
        users_before = set(realm.users)
        answer = client.post(
            "/api/users", json={**ANNA, "roleSets": ["factory-reader", "kms-deployer"]}, headers=HEADER
        )
    assert answer.status_code == 409
    assert answer.json()["error"] == {
        "kind": "conflict",
        "message": "The user was created, but it could not be given KMS deployer: "
        "The realm lacks the realm role kms-admin. It was deleted again.",
    }
    assert set(realm.users) == users_before
    entry = records(log)[-1]
    assert (entry["outcome"], entry["targetUsername"]) == ("failed", "anna")
    # What was granted before the missing role, to the user deleted again, is on record too.
    assert entry["rolesGranted"] == ["Factory-Reader on scorpio", "Factory-Reader on fuseki"]


# Change roles ----------------------------------------------------------------------------------------------------


def test_from_reader_to_admin_and_kms_deployer_keeping_other_roles(tenant, realm, log):
    anna = realm.add_user("anna", clients={**BOTH_READER, "scorpio": ("Factory-Reader", "Factory-Writer")})
    answer = tenant.put(
        f"/api/users/{anna}/roles", json={"roleSets": ["factory-admin", "kms-deployer"]}, headers=HEADER
    )
    assert answer.status_code == 200, answer.text
    assert realm.held(anna) == {
        ("scorpio", "Factory-Admin"),
        ("fuseki", "Factory-Admin"),
        (None, "kms-admin"),
        ("scorpio", "Factory-Writer"),
    }
    states = answer.json()["user"]["roleSets"]
    assert {k: v["state"] for k, v in states.items()} == {
        "factory-admin": "held",
        "factory-reader": "none",
        "kms-deployer": "held",
    }
    entry = records(log)[-1]
    assert (entry["action"], entry["targetUsername"], entry["outcome"]) == ("roles", "anna", "succeeded")
    assert (entry["setsBefore"], entry["setsAfter"]) == (["factory-reader"], ["factory-admin", "kms-deployer"])


def test_a_reader_with_factory_writer_given_reader_keeps_both(tenant, realm):
    anna = realm.add_user("anna", clients={"scorpio": ("Factory-Writer",)})
    assert tenant.put(f"/api/users/{anna}/roles", json={"roleSets": ["factory-reader"]}, headers=HEADER).is_success
    assert realm.held(anna) == {
        ("scorpio", "Factory-Writer"),
        ("scorpio", "Factory-Reader"),
        ("fuseki", "Factory-Reader"),
    }


def test_no_role_sets_leaves_none_and_the_user_enabled(tenant, realm):
    anna = realm.add_user("anna", clients={**BOTH_READER, "alerta": ("admin",)}, realm=("kms-admin",))
    answer = tenant.put(f"/api/users/{anna}/roles", json={"roleSets": []}, headers=HEADER)
    assert answer.status_code == 200
    assert realm.held(anna) == {("alerta", "admin")} and realm.users[anna]["enabled"] is True


def test_the_same_sets_again_change_nothing(tenant, realm):
    anna = realm.add_user("anna", clients=BOTH_READER)
    assert tenant.put(f"/api/users/{anna}/roles", json={"roleSets": ["factory-reader"]}, headers=HEADER).is_success
    assert realm.mapping_requests() == []


def test_a_missing_kms_role_refuses_the_change_and_nothing_changes(log):
    realm = AdminRealm(realm_roles=("Tenant-Admin",))
    anna = realm.add_user("anna", clients=BOTH_READER)
    with TestClient(users_app(realm)) as client:
        sign_in(client, "tenant")
        answer = client.put(f"/api/users/{anna}/roles", json={"roleSets": ["kms-deployer"]}, headers=HEADER)
    assert answer.json()["error"] == {"kind": "conflict", "message": "The realm lacks the realm role kms-admin."}
    assert realm.mapping_requests() == [] and realm.held(anna) == {
        ("scorpio", "Factory-Reader"),
        ("fuseki", "Factory-Reader"),
    }


def test_a_removal_refused_after_the_additions_says_so(tenant, realm, log):
    anna = realm.add_user("anna", clients=BOTH_READER)
    realm.fail("DELETE", r"/users/.*/role-mappings/clients/.*", 403)
    answer = tenant.put(f"/api/users/{anna}/roles", json={"roleSets": ["factory-admin"]}, headers=HEADER)
    assert answer.status_code == 503
    assert answer.json()["error"]["message"] == f"{NOT_ALLOWED} Some roles were changed before this."
    entry = records(log)[-1]
    assert entry["outcome"] == "failed" and entry["setsAfter"] == ["factory-admin", "factory-reader"]
    assert entry["rolesGranted"] == ["Factory-Admin on scorpio", "Factory-Admin on fuseki"]
    assert entry["rolesRemoved"] == []


def test_every_grant_and_removal_is_recorded(tenant, realm, log):
    anna = realm.add_user("anna", clients=BOTH_READER)
    answer = tenant.put(f"/api/users/{anna}/roles", json={"roleSets": ["kms-deployer"]}, headers=HEADER)
    assert answer.status_code == 200, answer.text
    entry = records(log)[-1]
    assert entry["rolesGranted"] == ["realm role kms-admin"]
    assert entry["rolesRemoved"] == ["Factory-Reader on scorpio", "Factory-Reader on fuseki"]
    listed = tenant.get("/api/users/actions").json()
    assert listed["actions"] == [] and listed["detail"]  # no memory database here: the log line is the record


def test_a_grant_that_fails_half_way_records_what_was_granted(tenant, realm, log):
    anna = realm.add_user("anna")
    realm.fail("POST", r"/users/.*/role-mappings/clients/uuid-fuseki", 403)
    answer = tenant.put(f"/api/users/{anna}/roles", json={"roleSets": ["factory-admin"]}, headers=HEADER)
    assert answer.status_code == 503
    entry = records(log)[-1]
    assert (entry["outcome"], entry["rolesGranted"]) == ("failed", ["Factory-Admin on scorpio"])
    assert realm.held(anna) == {("scorpio", "Factory-Admin")}


def test_a_role_held_already_is_not_mapped_again(tenant, realm, log):
    anna = realm.add_user("anna", clients={"scorpio": ("Factory-Admin",)})
    answer = tenant.put(f"/api/users/{anna}/roles", json={"roleSets": ["factory-admin"]}, headers=HEADER)
    assert answer.status_code == 200, answer.text
    assert [(p.rsplit("/", 1)[-1], [r["name"] for r in b]) for _, p, b in realm.mapping_requests()] == [
        ("uuid-fuseki", ["Factory-Admin"])
    ]
    assert records(log)[-1]["rolesGranted"] == ["Factory-Admin on fuseki"]


def test_a_refused_first_addition_is_failed_without_changes(tenant, realm, log):
    anna = realm.add_user("anna")
    realm.fail("POST", r"/users/.*/role-mappings/realm", 503)
    answer = tenant.put(f"/api/users/{anna}/roles", json={"roleSets": ["kms-deployer"]}, headers=HEADER)
    assert answer.json()["error"]["message"] == UNREACHABLE
    assert records(log)[-1]["outcome"] == "failed"


# Disable, enable, reset, delete ----------------------------------------------------------------------------------


def test_disable_keeps_the_roles_and_ends_the_sessions_and_enable_again(tenant, realm, log):
    anna = realm.add_user("anna", clients=BOTH_READER)
    disabled = tenant.post(f"/api/users/{anna}/disable", headers=HEADER)
    assert disabled.status_code == 200
    assert realm.users[anna]["enabled"] is False and realm.logged_out == [anna]
    assert realm.held(anna) == {("scorpio", "Factory-Reader"), ("fuseki", "Factory-Reader")}
    listed = {u["username"]: u for u in tenant.get("/api/users").json()["users"]}["anna"]
    assert listed["enabled"] is False and listed["roleSets"]["factory-reader"]["state"] == "held"
    enabled = tenant.post(f"/api/users/{anna}/enable", headers=HEADER)
    assert enabled.json()["user"]["enabled"] is True and realm.users[anna]["enabled"] is True
    assert realm.logged_out == [anna]
    assert [(e["action"], e["outcome"], e["setsBefore"], e["setsAfter"]) for e in records(log)] == [
        ("disable", "succeeded", ["factory-reader"], ["factory-reader"]),
        ("enable", "succeeded", ["factory-reader"], ["factory-reader"]),
    ]


def test_reset_gives_a_new_temporary_password_once_and_ends_the_sessions(tenant, realm, log):
    anna = realm.add_user("anna")
    realm.passwords[anna] = ("her-own-password", False)
    answer = tenant.post(f"/api/users/{anna}/reset-password", headers=HEADER)
    assert answer.status_code == 200
    password = answer.json()["temporaryPassword"]
    assert len(password) == 20 and realm.passwords[anna] == (password, True)
    assert "UPDATE_PASSWORD" in realm.users[anna]["requiredActions"] and realm.logged_out == [anna]
    assert answer.json()["user"]["passwordChangePending"] is True
    nothing_secret(tenant.get("/api/users").text + log.text, realm, password)
    assert records(log)[-1]["action"] == "reset_password"


# Access ends ------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [("POST", "/disable", None), ("POST", "/reset-password", None), ("DELETE", "", {"confirm": "admin"})],
)
def test_an_open_session_of_the_user_ends_at_once_with_its_stream(realm, method, path, body):
    """`admin` is signed in in another browser and watches the explorer's live updates."""
    admin = realm.add_user("admin", user_id="id-admin")
    with TestClient(users_app(realm)) as client:
        theirs = sign_in(client, "admin")
        superuser = sign_in(client, "tenant")

        def as_session(session_id):
            client.cookies.clear()
            client.cookies.set("xana_session", session_id)

        as_session(theirs)
        with client.websocket_connect("/api/ngsi/ws", headers={"origin": "http://testserver"}) as stream:
            as_session(superuser)
            assert client.request(method, f"/api/users/{admin}{path}", json=body, headers=HEADER).status_code < 300
            with pytest.raises(WebSocketDisconnect) as closed:
                while True:
                    stream.receive_json()
            assert closed.value.code == 4401
            assert client.get("/api/auth/status").json()["valid"] is True  # the superuser's own goes on
        as_session(theirs)
        assert client.get("/api/diagnostics").status_code == 401


def test_a_removed_role_is_gone_from_an_open_session_with_its_next_token(realm, monkeypatch):
    """The provider puts the roles of that moment into each token, and a token lives minutes only."""
    from tests import users_support
    from tests.session_support import Realm

    realm.add_user("admin", clients={"scorpio": ("Factory-Admin",)}, user_id="id-admin")
    operators = dict(users_support.OPERATORS)
    provider = Realm(**operators)
    monkeypatch.setattr("tests.session_support.Realm", lambda **_: provider)
    with TestClient(users_app(realm)) as client:
        theirs = sign_in(client, "admin")
        sign_in(client, "tenant")
        assert client.put("/api/users/id-admin/roles", json={"roleSets": []}, headers=HEADER).status_code == 200
        assert realm.held("id-admin") == set()
        provider.operators["admin"] = {"realm_access": {"roles": []}}
        session = client.app.state.session._sessions[theirs]
        client.portal.call(session._refresh)
        client.cookies.clear()
        client.cookies.set("xana_session", theirs)
        assert client.get("/api/diagnostics").status_code == 403


def test_enabling_or_changing_roles_ends_no_session(realm):
    admin = realm.add_user("admin", user_id="id-admin")
    with TestClient(users_app(realm)) as client:
        theirs = sign_in(client, "admin")
        sign_in(client, "tenant")
        client.post(f"/api/users/{admin}/enable", headers=HEADER)
        client.put(f"/api/users/{admin}/roles", json={"roleSets": ["factory-reader"]}, headers=HEADER)
        client.cookies.clear()
        client.cookies.set("xana_session", theirs)
        assert client.get("/api/auth/status").json()["valid"] is True
    assert realm.logged_out == []


@pytest.mark.parametrize("path", ["disable", "reset-password"])
def test_when_the_provider_does_not_end_the_sessions_the_change_stands_and_says_so(tenant, realm, log, path):
    anna = realm.add_user("anna")
    realm.fail("POST", r"/users/.*/logout", 500)
    answer = tenant.post(f"/api/users/{anna}/{path}", headers=HEADER)
    assert answer.status_code == 200
    assert "could not be ended at the identity provider" in answer.json()["notice"]
    assert realm.users[anna]["enabled"] is (path != "disable")
    if path == "reset-password":
        assert realm.passwords[anna] == (answer.json()["temporaryPassword"], True)
    entry = records(log)[-1]
    assert entry["outcome"] == "succeeded" and entry["message"] == answer.json()["notice"]


def test_an_answer_with_a_temporary_password_is_kept_nowhere(tenant, realm):
    created = tenant.post("/api/users", json={**ANNA, "roleSets": []}, headers=HEADER)
    reset = tenant.post(f"/api/users/{created.json()['user']['id']}/reset-password", headers=HEADER)
    for answer in (created, reset):
        assert answer.json()["temporaryPassword"] and answer.headers["cache-control"] == "no-store"


# Roles through a group ---------------------------------------------------------------------------------------------


def test_a_set_held_through_a_group_is_listed_as_such(tenant, realm):
    anna = realm.add_user("anna", clients={"scorpio": ("Factory-Reader",)})
    realm.group_roles[anna] = {("scorpio", "Factory-Admin"), ("fuseki", "Factory-Admin"), (None, "kms-admin")}
    sets = {u["username"]: u for u in tenant.get("/api/users").json()["users"]}["anna"]["roleSets"]
    assert sets["factory-admin"] == {
        "state": "none",
        "missing": ["Factory-Admin on scorpio", "Factory-Admin on fuseki"],
        "inherited": ["Factory-Admin on scorpio", "Factory-Admin on fuseki"],
    }
    assert sets["kms-deployer"]["inherited"] == ["realm role kms-admin"]
    assert sets["factory-reader"]["inherited"] == []


def test_no_roles_says_what_a_group_still_gives_also_what_was_held_both_ways(tenant, realm, log):
    anna = realm.add_user("anna", clients=BOTH_READER)
    realm.group_roles[anna] = {("scorpio", "Factory-Reader")}
    answer = tenant.put(f"/api/users/{anna}/roles", json={"roleSets": []}, headers=HEADER)
    assert answer.status_code == 200 and realm.held(anna) == set()
    body = answer.json()
    assert body["notice"] == (
        "A group or another role still gives this user Factory-Reader on scorpio: that is changed in Keycloak."
    )
    assert body["user"]["roleSets"]["factory-reader"]["inherited"] == ["Factory-Reader on scorpio"]
    entry = records(log)[-1]
    assert (entry["outcome"], entry["message"]) == ("succeeded", body["notice"])


def test_a_chosen_set_a_group_gives_too_needs_no_notice(tenant, realm):
    anna = realm.add_user("anna")
    realm.group_roles[anna] = {("scorpio", "Factory-Reader"), ("fuseki", "Factory-Reader")}
    answer = tenant.put(f"/api/users/{anna}/roles", json={"roleSets": ["factory-reader"]}, headers=HEADER)
    assert answer.status_code == 200 and answer.json()["notice"] is None
    assert realm.held(anna) == {("scorpio", "Factory-Reader"), ("fuseki", "Factory-Reader")}


def test_when_the_groups_cannot_be_read_again_the_change_stands_and_says_so(tenant, realm):
    anna = realm.add_user("anna", clients=BOTH_READER)
    realm.fail_after_change = r"/ui-ext/effective-roles/users/.*"
    answer = tenant.put(f"/api/users/{anna}/roles", json={"roleSets": []}, headers=HEADER)
    assert answer.status_code == 200 and "could not be checked" in answer.json()["notice"]


def test_reset_keeps_other_required_actions_once(tenant, realm):
    anna = realm.add_user("anna", required=("VERIFY_EMAIL", "UPDATE_PASSWORD"))
    tenant.post(f"/api/users/{anna}/reset-password", headers=HEADER)
    assert realm.users[anna]["requiredActions"] == ["VERIFY_EMAIL", "UPDATE_PASSWORD"]


def test_delete_with_the_username_confirmed(tenant, realm, log):
    anna = realm.add_user("anna")
    answer = tenant.request("DELETE", f"/api/users/{anna}", json={"confirm": "anna"}, headers=HEADER)
    assert answer.status_code == 204 and anna not in realm.users
    entry = records(log)[-1]
    assert (entry["action"], entry["targetUsername"], entry["outcome"]) == ("delete", "anna", "succeeded")


@pytest.mark.parametrize("body", [None, {}, {"confirm": "bob"}, {"confirm": "Anna"}, {"confirm": ["anna"]}])
def test_delete_without_the_confirmation_is_invalid(tenant, realm, body, log):
    anna = realm.add_user("anna")
    answer = tenant.request("DELETE", f"/api/users/{anna}", json=body, headers=HEADER)
    assert answer.status_code == 422 and answer.json()["error"]["kind"] == "invalid"
    assert anna in realm.users
    assert records(log)[-1]["outcome"] == "refused"


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("PUT", "/api/users/no-such-user/roles", {"roleSets": []}),
        ("POST", "/api/users/no-such-user/disable", None),
        ("POST", "/api/users/no-such-user/enable", None),
        ("POST", "/api/users/no-such-user/reset-password", None),
        ("DELETE", "/api/users/no-such-user", {"confirm": "x"}),
    ],
)
def test_an_unknown_user_is_not_found(tenant, method, path, body, log):
    answer = tenant.request(method, path, json=body, headers=HEADER)
    assert answer.status_code == 404
    assert answer.json()["error"] == {"kind": "not_found", "message": "There is no such user."}
    assert KEYCLOAK_BODY not in answer.text
    assert records(log)[-1]["outcome"] == "refused"


# Tenant superusers are read-only ---------------------------------------------------------------------------------


def test_disabling_oneself_is_a_recorded_conflict(tenant, realm, log):
    answer = tenant.post("/api/users/id-tenant/disable", headers=HEADER)
    assert answer.json()["error"] == {"kind": "conflict", "message": INSTALLER}
    assert realm.users["id-tenant"]["enabled"] is True
    entry = records(log)[-1]
    assert (entry["targetId"], entry["targetUsername"], entry["outcome"]) == ("id-tenant", "tenant", "refused")


def test_removing_another_superusers_roles_is_a_conflict(tenant, realm):
    realm.client_mappings["id-other-tenant"] = {"scorpio": {"Factory-Admin"}, "fuseki": {"Factory-Admin"}}
    answer = tenant.put("/api/users/id-other-tenant/roles", json={"roleSets": []}, headers=HEADER)
    assert answer.status_code == 409 and answer.json()["error"]["message"] == INSTALLER
    assert realm.held("id-other-tenant") >= {("scorpio", "Factory-Admin"), ("fuseki", "Factory-Admin")}


# The identity provider's answers ---------------------------------------------------------------------------------


def test_provider_down_is_unavailable_and_nothing_succeeded(tenant, realm, log):
    anna = realm.add_user("anna")
    realm.down = True
    listed = tenant.get("/api/users")
    created = tenant.post("/api/users", json={**ANNA, "roleSets": []}, headers=HEADER)
    disabled = tenant.post(f"/api/users/{anna}/disable", headers=HEADER)
    for answer in (listed, created, disabled):
        assert answer.status_code == 503
        assert answer.json()["error"] == {"kind": "unavailable", "message": UNREACHABLE}
    assert [e["outcome"] for e in records(log)] == ["failed", "failed"]


def test_a_client_without_manage_users_is_unavailable_and_failed(tenant, realm, log):
    realm.fail("POST", "/users", 403)
    answer = tenant.post("/api/users", json={**ANNA, "roleSets": ["factory-reader"]}, headers=HEADER)
    assert answer.status_code == 503
    assert answer.json()["error"] == {"kind": "unavailable", "message": NOT_ALLOWED}
    assert records(log)[-1]["outcome"] == "failed"
    nothing_secret(answer.text + log.text, realm)


def test_never_a_secret_token_or_keycloak_text_in_answers_or_logs(realm, log):
    """Listed, created and refused, at debug level."""
    realm.add_user("anna", email="taken@example.org")
    with TestClient(users_app(realm)) as client:
        sign_in(client, "tenant")
        texts = [client.get("/api/users").text]
        created = client.post("/api/users", json={**ANNA, "username": "bob", "email": "b@example.org"}, headers=HEADER)
        texts += [created.text, client.post("/api/users", json=ANNA, headers=HEADER).text]
        realm.fail("GET", "/users", 500)
        texts.append(client.get("/api/users").text)
        sign_in(client, "reader")
        texts.append(client.get("/api/users").text)
    password = created.json()["temporaryPassword"]
    assert realm.issued >= 1
    nothing_secret("\n".join(texts[:1] + texts[2:]) + log.text, realm, password)
    for token in realm.valid_tokens:
        assert token not in "\n".join(texts) + log.text


# The record ------------------------------------------------------------------------------------------------------


def test_the_record_cant_be_stored_and_the_change_still_succeeds(tenant, realm, log):
    """The memory database here can't be reached: the log line is the record."""
    answer = tenant.post("/api/users", json={**ANNA, "roleSets": ["kms-deployer"]}, headers=HEADER)
    assert answer.status_code == 201
    assert records(log)[-1]["outcome"] == "succeeded"
    assert "A user management action could not be stored" in log.text


def test_the_record_list_says_why_it_is_empty_when_it_cant_be_read(tenant):
    listed = tenant.get("/api/users/actions").json()
    assert listed == {"actions": [], "detail": "The record of user management can't be read right now."}


def test_an_unexpected_error_is_recorded_as_failed(realm, log, monkeypatch):
    anna = realm.add_user("anna")
    app = users_app(realm)

    async def broken(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(app.state.users, "set_enabled", broken)
    with TestClient(app, raise_server_exceptions=False) as client:
        sign_in(client, "tenant")
        assert client.post(f"/api/users/{anna}/disable", headers=HEADER).status_code == 500
    entry = records(log)[-1]
    assert (entry["action"], entry["outcome"], entry["message"]) == ("disable", "failed", "RuntimeError")


# The first password is set at the first sign-in, on the identity provider's page (tenant-user-management, design 10)


def test_creating_a_user_answers_the_user_and_the_temporary_password_only(tenant):
    answer = tenant.post("/api/users", json={**ANNA, "roleSets": ["factory-reader"]}, headers=HEADER)
    assert answer.status_code == 201
    assert set(answer.json()) == {"user", "temporaryPassword"}
    assert answer.json()["user"]["passwordChangePending"] is True


def test_resetting_a_password_answers_the_user_and_the_temporary_password_only(tenant, realm):
    anna = realm.add_user("anna")
    answer = tenant.post(f"/api/users/{anna}/reset-password", headers=HEADER)
    assert answer.status_code == 200
    assert set(answer.json()) == {"user", "temporaryPassword", "notice"} and answer.json()["notice"] is None
