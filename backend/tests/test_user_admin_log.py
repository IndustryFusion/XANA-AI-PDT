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
"""The record of user management: its log line, its rows in a real memory database (`db`), and the list."""

from __future__ import annotations

import json
import logging

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.memory.migrate import Migrator
from app.memory.store import Database
from app.users.record import NO_DATABASE, UNREADABLE, UserAdminLog
from tests.conftest import CLOSED_PG
from tests.users_support import HEADER, AdminRealm, sign_in, users_app

ENTRY = {
    "operator_id": "id-tenant",
    "operator_username": "tenant",
    "action": "roles",
    "target_id": "id-anna",
    "target_username": "anna",
    "sets_before": ["factory-reader"],
    "sets_after": ["factory-reader", "kms-deployer"],
    "roles_granted": ["realm role kms-admin"],
    "outcome": "succeeded",
}


def test_the_log_line_is_written_whatever_the_level(caplog, monkeypatch):
    root = logging.getLogger()
    monkeypatch.setattr(root, "level", logging.WARNING)  # the backend logs warnings only
    entry = UserAdminLog(None).note(**ENTRY)
    (line,) = [r.getMessage() for r in caplog.records if r.getMessage().startswith("user_admin ")]
    assert json.loads(line.removeprefix("user_admin ")) == entry
    assert entry["setsAfter"] == ["factory-reader", "kms-deployer"] and entry["message"] is None
    assert (entry["rolesGranted"], entry["rolesRemoved"]) == (["realm role kms-admin"], [])


def test_note_takes_no_password():
    with pytest.raises(TypeError):
        UserAdminLog(None).note(**ENTRY, password="x")  # type: ignore[call-arg]


async def test_without_a_memory_database_the_list_says_so():
    record = UserAdminLog(None)
    await record.store(record.note(**ENTRY))
    assert await record.recent() == {"actions": [], "detail": NO_DATABASE}


async def test_a_database_that_cant_be_reached_neither_stores_nor_lists(caplog):
    db = Database(CLOSED_PG, 1)
    record = UserAdminLog(db)
    await record.store(record.note(**ENTRY))
    assert "A user management action could not be stored: " in caplog.text
    assert await record.recent() == {"actions": [], "detail": UNREADABLE}


async def test_store_later_is_settled():
    record = UserAdminLog(None)
    record.store_later(record.note(**ENTRY))
    await record.settled()


@pytest.mark.db
async def test_rows_are_stored_and_listed_newest_first(fresh_database):
    url = fresh_database()
    await Migrator(url).apply()
    db = Database(url, 5)
    await db.open()
    try:
        record = UserAdminLog(db)
        for n, action in enumerate(["create", "roles", "disable"]):
            await record.store(record.note(**{**ENTRY, "action": action, "target_username": f"user-{n}"}))
        await record.store(
            record.note(
                **{**ENTRY, "sets_before": None, "sets_after": None, "outcome": "refused", "action": "delete"},
                message="Type the user's username to confirm the deletion.",
            )
        )
        listed = await record.recent()
        assert listed["detail"] is None
        assert [a["action"] for a in listed["actions"]] == ["delete", "disable", "roles", "create"]
        newest, *_, oldest = listed["actions"]
        assert (newest["setsBefore"], newest["setsAfter"], newest["outcome"]) == (None, None, "refused")
        assert newest["message"] == "Type the user's username to confirm the deletion."
        assert oldest == {
            "at": oldest["at"],
            "operatorId": "id-tenant",
            "operatorUsername": "tenant",
            "action": "create",
            "targetId": "id-anna",
            "targetUsername": "user-0",
            "setsBefore": ["factory-reader"],
            "setsAfter": ["factory-reader", "kms-deployer"],
            "rolesGranted": ["realm role kms-admin"],
            "rolesRemoved": [],
            "outcome": "succeeded",
            "message": None,
        }
        for n in range(60):
            await record.store(record.note(**{**ENTRY, "target_username": f"bulk-{n}"}))
        latest = (await record.recent())["actions"]
        assert len(latest) == 50 and latest[0]["targetUsername"] == "bulk-59"
    finally:
        await db.close()


@pytest.mark.db
async def test_the_migration_completes_a_table_from_before_it_recorded_each_role(fresh_database):
    url = fresh_database()
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute("CREATE TABLE schema_migrations (name TEXT PRIMARY KEY, applied_at TIMESTAMPTZ DEFAULT now())")
        conn.execute("INSERT INTO schema_migrations (name) VALUES ('012_user_admin_actions.sql')")
        conn.execute(
            "CREATE TABLE user_admin_actions (id BIGSERIAL PRIMARY KEY, at TIMESTAMPTZ NOT NULL DEFAULT now(),"
            " operator_id TEXT, operator_username TEXT, target_id TEXT, target_username TEXT, action TEXT NOT NULL,"
            " sets_before JSONB, sets_after JSONB, outcome TEXT NOT NULL, message TEXT)"
        )
        conn.execute("INSERT INTO user_admin_actions (action, outcome) VALUES ('create', 'succeeded')")
    await Migrator(url).apply()
    with psycopg.connect(url) as conn:
        assert conn.execute("SELECT roles_granted, roles_removed FROM user_admin_actions").fetchall() == [([], [])]


@pytest.mark.db
async def test_the_migration_makes_the_table(fresh_database):
    url = fresh_database()
    await Migrator(url).apply()
    with psycopg.connect(url) as conn:
        columns = [
            r[0]
            for r in conn.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = 'user_admin_actions'"
                " ORDER BY ordinal_position"
            )
        ]
        applied = [r[0] for r in conn.execute("SELECT name FROM schema_migrations ORDER BY name")]
    assert columns == [
        "id",
        "at",
        "operator_id",
        "operator_username",
        "target_id",
        "target_username",
        "action",
        "sets_before",
        "sets_after",
        "roles_granted",
        "roles_removed",
        "outcome",
        "message",
    ]
    assert applied[-1] == "012_user_management_record.sql"
    assert not any("password" in c or "token" in c for c in columns)


@pytest.mark.db
def test_a_superusers_changes_are_listed_newest_first_through_the_api(fresh_database):
    url = fresh_database()
    realm = AdminRealm()
    anna = realm.add_user("anna", clients={"scorpio": ("Factory-Reader",), "fuseki": ("Factory-Reader",)})
    with TestClient(users_app(realm, postgres_memory_url=url)) as client:
        sign_in(client, "tenant")
        assert client.put(
            f"/api/users/{anna}/roles", json={"roleSets": ["factory-reader", "kms-deployer"]}, headers=HEADER
        ).is_success
        assert client.post(f"/api/users/{anna}/disable", headers=HEADER).is_success
        assert client.post("/api/users/id-tenant/disable", headers=HEADER).status_code == 409
        listed = client.get("/api/users/actions").json()
        sign_in(client, "admin")
        refused = client.get("/api/users/actions")
    assert listed["detail"] is None
    assert [(a["action"], a["outcome"], a["targetUsername"]) for a in listed["actions"]] == [
        ("disable", "refused", "tenant"),
        ("disable", "succeeded", "anna"),
        ("roles", "succeeded", "anna"),
    ]
    roles = listed["actions"][-1]
    assert (roles["operatorUsername"], roles["setsBefore"], roles["setsAfter"]) == (
        "tenant",
        ["factory-reader"],
        ["factory-reader", "kms-deployer"],
    )
    assert (roles["rolesGranted"], roles["rolesRemoved"]) == (["realm role kms-admin"], [])
    assert refused.status_code == 403  # signed in, but without the role
