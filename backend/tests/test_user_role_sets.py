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
"""The three role sets XANA assigns: what each consists of, which a user holds, and what a change adds and removes."""

from __future__ import annotations

import httpx
import pytest

from app.errors import Refused
from app.users.keycloak_admin import KeycloakAdmin
from app.users.roles import RoleRef, held_roles, parse_role_sets, plan, resolve, role_sets, set_states
from tests.conftest import make_settings
from tests.users_support import ADMIN, ADMIN_CLIENT, ADMIN_SECRET, URL, AdminRealm

SETS = role_sets(make_settings())


def roles(*pairs):
    return {RoleRef(name, client) for client, name in pairs}


def test_exactly_three_role_sets_with_their_roles():
    assert [s.as_dict() for s in SETS] == [
        {
            "id": "factory-admin",
            "name": "Factory-Admin",
            "roles": [
                {"client": "scorpio", "role": "Factory-Admin", "label": "Factory-Admin on scorpio"},
                {"client": "fuseki", "role": "Factory-Admin", "label": "Factory-Admin on fuseki"},
            ],
        },
        {
            "id": "factory-reader",
            "name": "Factory-Reader",
            "roles": [
                {"client": "scorpio", "role": "Factory-Reader", "label": "Factory-Reader on scorpio"},
                {"client": "fuseki", "role": "Factory-Reader", "label": "Factory-Reader on fuseki"},
            ],
        },
        {
            "id": "kms-deployer",
            "name": "KMS deployer",
            "roles": [{"client": None, "role": "kms-admin", "label": "realm role kms-admin"}],
        },
    ]


def test_the_client_ids_and_the_kms_role_come_from_settings():
    configured = role_sets(
        make_settings(keycloak_client_id="broker", keycloak_fuseki_client_id="kb", kms_admin_role="kms")
    )
    assert [r.label for s in configured for r in s.roles] == [
        "Factory-Admin on broker",
        "Factory-Admin on kb",
        "Factory-Reader on broker",
        "Factory-Reader on kb",
        "realm role kms",
    ]


def test_known_role_sets_are_parsed_once_each_in_their_order():
    assert [s.id for s in parse_role_sets(["kms-deployer", "factory-admin", "kms-deployer"], SETS)] == [
        "factory-admin",
        "kms-deployer",
    ]
    assert parse_role_sets([], SETS) == []


@pytest.mark.parametrize(
    "asked",
    [
        ["Factory-Writer"],
        ["Tenant-Admin"],
        ["realm-admin"],
        ["manage-users"],
        ["factory-reader", "no-such-set"],
        ["Factory-Admin"],  # the name, not the id
        [{"client": "alerta", "role": "admin"}],
        [None],
        "factory-reader",
        None,
        {"factory-reader": True},
    ],
)
def test_anything_else_is_invalid_naming_it(asked):
    with pytest.raises(Refused) as refused:
        parse_role_sets(asked, SETS)
    assert refused.value.kind == "invalid"
    if isinstance(asked, list) and isinstance(asked[-1], str):
        assert f"There is no role set {asked[-1]}." in refused.value.message
    assert "factory-admin, factory-reader and kms-deployer" in refused.value.message


def test_a_very_long_unknown_name_is_cut_short():
    with pytest.raises(Refused) as refused:
        parse_role_sets(["x" * 500], SETS)
    assert len(refused.value.message) < 200


def test_held_partial_and_none():
    held = roles(("scorpio", "Factory-Admin"), ("scorpio", "Factory-Reader"), ("fuseki", "Factory-Reader"))
    assert set_states(SETS, held) == {
        "factory-admin": {"state": "partial", "missing": ["Factory-Admin on fuseki"], "inherited": []},
        "factory-reader": {"state": "held", "missing": [], "inherited": []},
        "kms-deployer": {"state": "none", "missing": ["realm role kms-admin"], "inherited": []},
    }


def test_held_roles_from_mappings_ignore_others_and_realm_client_confusion():
    mappings = {
        "realm": [{"id": "1", "name": "kms-admin"}, {"id": "2", "name": "Factory-Admin"}],
        "clients": {
            "scorpio": {"id": "uuid-scorpio", "roles": [{"id": "3", "name": "Factory-Writer"}]},
            "alerta": {"id": "uuid-alerta", "roles": [{"id": "4", "name": "Factory-Admin"}]},
        },
    }
    held = held_roles(mappings)
    assert RoleRef("kms-admin") in held and RoleRef("Factory-Writer", "scorpio") in held
    states = set_states(SETS, held)
    # A realm role Factory-Admin, or Factory-Admin on another client, is not the set's role.
    assert states["factory-admin"]["state"] == "none"
    assert states["kms-deployer"]["state"] == "held"


def test_a_change_adds_what_is_missing_and_removes_unchosen_sets_only():
    held = roles(("scorpio", "Factory-Reader"), ("fuseki", "Factory-Reader"), ("scorpio", "Factory-Writer"))
    add, remove = plan(SETS, [SETS[0], SETS[2]], held)
    assert [r.label for r in add] == ["Factory-Admin on scorpio", "Factory-Admin on fuseki", "realm role kms-admin"]
    assert [r.label for r in remove] == ["Factory-Reader on scorpio", "Factory-Reader on fuseki"]


def test_a_reader_with_factory_writer_keeps_it():
    held = roles(("scorpio", "Factory-Writer"))
    add, remove = plan(SETS, [SETS[1]], held)
    assert [r.label for r in add] == ["Factory-Reader on scorpio", "Factory-Reader on fuseki"]
    assert remove == []


def test_no_sets_removes_every_sets_role_and_nothing_else():
    held = roles(("scorpio", "Factory-Admin"), (None, "kms-admin"), (None, "Tenant-Admin"), ("alerta", "admin"))
    add, remove = plan(SETS, [], held)
    assert add == [] and {r.label for r in remove} == {"Factory-Admin on scorpio", "realm role kms-admin"}


def test_a_partial_set_chosen_gets_its_missing_role_only():
    held = roles(("scorpio", "Factory-Admin"))
    add, remove = plan(SETS, [SETS[0]], held)
    assert [r.label for r in add] == ["Factory-Admin on fuseki"] and remove == []


def admin(realm):
    settings = make_settings(
        keycloak_url=URL, keycloak_user_admin_client_id=ADMIN_CLIENT, keycloak_user_admin_client_secret=ADMIN_SECRET
    )
    return KeycloakAdmin(settings, transport=httpx.MockTransport(realm))


async def test_roles_are_resolved_among_those_the_user_may_be_given():
    realm = AdminRealm()
    uid = realm.add_user("anna")
    async with admin(realm).connect() as kc:
        resolved = await resolve(kc, uid, [r for s in SETS for r in s.roles], set())
    assert [(client_uuid, rep) for _, client_uuid, rep in resolved] == [
        ("uuid-scorpio", {"id": "scorpio-Factory-Admin", "name": "Factory-Admin"}),
        ("uuid-fuseki", {"id": "fuseki-Factory-Admin", "name": "Factory-Admin"}),
        ("uuid-scorpio", {"id": "scorpio-Factory-Reader", "name": "Factory-Reader"}),
        ("uuid-fuseki", {"id": "fuseki-Factory-Reader", "name": "Factory-Reader"}),
        (None, {"id": "realm-kms-admin", "name": "kms-admin"}),
    ]
    # The realm's roles once, each client role by the admin console's search; never the realm's roles or clients.
    paths = [p.removeprefix(ADMIN) for _, p, _ in realm.admin_requests()]
    assert paths.count(f"/users/{uid}/role-mappings/realm/available") == 1
    assert paths.count(f"/ui-ext/available-roles/users/{uid}") == 4
    assert not [p for p in paths if p.startswith(("/roles", "/clients"))]


async def test_a_role_held_directly_is_not_listed_and_is_skipped():
    realm = AdminRealm()
    uid = realm.add_user("anna", realm=("kms-admin",), clients={"scorpio": ("Factory-Admin",)})
    held = {RoleRef("kms-admin"), RoleRef("Factory-Admin", "scorpio")}
    async with admin(realm).connect() as kc:
        resolved = await resolve(kc, uid, [*SETS[0].roles, *SETS[2].roles], held)
    assert [role.label for role, _, _ in resolved] == ["Factory-Admin on fuseki"]


async def test_a_missing_kms_role_is_a_conflict_naming_it():
    realm = AdminRealm(realm_roles=("Tenant-Admin",))
    uid = realm.add_user("anna")
    async with admin(realm).connect() as kc:
        with pytest.raises(Refused) as refused:
            await resolve(kc, uid, list(SETS[2].roles), set())
    assert (refused.value.kind, refused.value.message) == ("conflict", "The realm lacks the realm role kms-admin.")


async def test_a_missing_knowledge_base_client_is_a_conflict_naming_the_role():
    realm = AdminRealm()
    del realm.clients["fuseki"], realm.client_roles["fuseki"]
    uid = realm.add_user("anna")
    async with admin(realm).connect() as kc:
        with pytest.raises(Refused) as refused:
            await resolve(kc, uid, list(SETS[1].roles), set())
    assert (refused.value.kind, refused.value.message) == (
        "conflict",
        "The realm lacks the role Factory-Reader on client fuseki.",
    )


async def test_a_role_of_another_client_with_the_same_name_is_not_taken():
    realm = AdminRealm()
    realm.add_client("fuseki-copy", "Factory-Reader")
    del realm.client_roles["fuseki"]["Factory-Reader"]
    uid = realm.add_user("anna")
    async with admin(realm).connect() as kc:
        with pytest.raises(Refused) as refused:
            await resolve(kc, uid, [RoleRef("Factory-Reader", "fuseki")], set())
    assert refused.value.message == "The realm lacks the role Factory-Reader on client fuseki."
