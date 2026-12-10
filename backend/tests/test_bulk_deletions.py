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

"""Delete by type: the count read before deleting, and the record of every bulk deletion."""

from __future__ import annotations

import asyncio
import json
import logging
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from types import SimpleNamespace

import httpx
import pytest
from fastapi import BackgroundTasks
from fastapi.testclient import TestClient

from app.api.ngsi import TypeDeletion, delete_by_types
from app.ngsi.deletions import DeletionLog
from tests.explorer_support import MACHINE, AdminSession, Broker, app_with


class Rows:
    """A fake memory database holding the `bulk_deletions` table."""

    def __init__(self, fail: bool = False) -> None:
        self.rows: list[dict] = []
        self.fail = fail

    @asynccontextmanager
    async def transaction(self):
        if self.fail:
            raise ConnectionError("no database")
        yield self

    async def execute(self, sql, params=()):
        rows = self

        class Cursor:
            async def fetchall(self):
                newest = sorted(rows.rows, key=lambda r: r["id"], reverse=True)
                return newest[: params[0]]

        if sql.lstrip().startswith("INSERT"):
            requested_by, types, total, outcome, message = params
            self.rows.append(
                {
                    "id": len(self.rows) + 1,
                    "at": datetime(2026, 12, 7, 23, len(self.rows), tzinfo=UTC),
                    "requested_by": requested_by,
                    "types": types.obj if hasattr(types, "obj") else types,
                    "total": total,
                    "outcome": outcome,
                    "message": message,
                }
            )
        return Cursor()


class Session(AdminSession):
    """A signed-in Factory-Admin, by name."""

    def __init__(self, username: str | None = "operator-1") -> None:
        self.username = username

    def status(self) -> dict:
        return {"user": {"username": self.username} if self.username else None}


def make_client(broker=None, db=None, user: str | None = "operator-1") -> TestClient:
    app = app_with(broker or Broker())
    app.state.session = Session(user)
    app.state.deletions = DeletionLog(db)
    return TestClient(app)


def with_bulk(broker: Broker, kind: str, count: int) -> Broker:
    for i in range(count):
        broker.entities[f"urn:{kind}:{i}"] = {"id": f"urn:{kind}:{i}", "type": kind}
    return broker


# The count before deleting ------------------------------------------------------------------------


def test_the_count_names_each_type_and_the_total():
    broker = with_bulk(with_bulk(Broker(), "Bulk", 1500), "Small", 3)
    answer = make_client(broker).post("/api/ngsi/count-by-types", json={"types": ["Bulk", "Small", "Unknown"]})
    assert answer.status_code == 200
    assert answer.json() == {
        "types": [{"type": "Bulk", "count": 1500}, {"type": "Small", "count": 3}, {"type": "Unknown", "count": 0}],
        "total": 1503,
    }
    assert len(broker.entities) > 1503  # counting deletes nothing
    asked = [r.url.params.get("type") for r in broker.requests if r.url.path.endswith("/entities")]
    assert "Unknown" not in asked and {"Bulk", "Small"} <= set(asked)


@pytest.mark.parametrize("wildcard", ["*", "Bulk|Small", "Bulk,Small"])
def test_the_count_never_asks_the_broker_with_a_type_query(wildcard):
    broker = with_bulk(Broker(), "Bulk", 2)
    answer = make_client(broker).post("/api/ngsi/count-by-types", json={"types": [wildcard]})
    assert answer.json() == {"types": [{"type": wildcard, "count": 0}], "total": 0}
    assert not [r for r in broker.requests if r.url.params.get("type") == wildcard]


def test_the_count_names_a_type_once():
    broker = with_bulk(Broker(), "Bulk", 2)
    answer = make_client(broker).post("/api/ngsi/count-by-types", json={"types": ["Bulk", "Bulk"]})
    assert answer.json() == {"types": [{"type": "Bulk", "count": 2}], "total": 2}


# The delete against the count -----------------------------------------------------------------------


def test_the_result_names_the_count_the_operator_confirmed():
    broker = with_bulk(Broker(), "Bulk", 4)
    answer = make_client(broker).post("/api/ngsi/delete-by-types", json={"types": ["Bulk"], "expected": {"Bulk": 4}})
    assert answer.json() == [{"type": "Bulk", "count": 4, "expected": 4}]


def test_the_result_shows_a_count_that_changed_before_the_delete():
    broker = with_bulk(Broker(), "Bulk", 6)
    answer = make_client(broker).post("/api/ngsi/delete-by-types", json={"types": ["Bulk"], "expected": {"Bulk": 4}})
    assert answer.json() == [{"type": "Bulk", "count": 6, "expected": 4}]


def test_without_a_count_the_result_stays_as_it_was():
    broker = with_bulk(Broker(), "Bulk", 2)
    answer = make_client(broker).post("/api/ngsi/delete-by-types", json={"types": ["Bulk", "Unknown"]})
    assert answer.json() == [{"type": "Bulk", "count": 2}, {"type": "Unknown", "count": 0}]
    assert MACHINE in broker.entities


# The record --------------------------------------------------------------------------------------


def test_a_bulk_deletion_is_recorded_with_who_what_and_how_many():
    db = Rows()
    broker = with_bulk(with_bulk(Broker(), "Bulk", 5), "Small", 2)
    client = make_client(broker, db)
    client.post(
        "/api/ngsi/delete-by-types",
        json={"types": ["Bulk", "Small", "Unknown"], "expected": {"Bulk": 5, "Small": 1, "Unknown": 0}},
    )
    [row] = db.rows
    assert row["requested_by"] == "operator-1"
    assert row["types"] == [
        {"type": "Bulk", "expected": 5, "count": 5},
        {"type": "Small", "expected": 1, "count": 2},
        {"type": "Unknown", "expected": 0, "count": 0},
    ]
    assert (row["total"], row["outcome"], row["message"]) == (7, "succeeded", None)


def test_the_record_lists_the_deletions_newest_first():
    db = Rows()
    broker = with_bulk(with_bulk(Broker(), "Bulk", 3), "Small", 1)
    client = make_client(broker, db)
    client.post("/api/ngsi/delete-by-types", json={"types": ["Small"], "expected": {"Small": 1}})
    client.post("/api/ngsi/delete-by-types", json={"types": ["Bulk"]})
    answer = client.get("/api/ngsi/deletions")
    assert answer.status_code == 200
    body = answer.json()
    assert body["detail"] is None
    assert [d["total"] for d in body["deletions"]] == [3, 1]
    first = body["deletions"][0]
    assert first["requestedBy"] == "operator-1" and first["outcome"] == "succeeded"
    assert first["types"] == [{"type": "Bulk", "expected": None, "count": 3}]
    assert first["at"].startswith("2026-12-07T23:01")


def test_a_failed_deletion_is_recorded_with_what_went_first(caplog):
    db = Rows()
    broker = with_bulk(with_bulk(Broker(), "A", 1), "Z", 1)
    real = broker.__call__

    def failing(request):
        if request.url.path.endswith("entityOperations/delete") and b"urn:Z:0" in request.content:
            return httpx.Response(500)
        return real(request)

    client = make_client(failing, db)
    answer = client.post("/api/ngsi/delete-by-types", json={"types": ["A", "Z"], "expected": {"A": 1, "Z": 1}})
    assert answer.status_code == 502
    [row] = db.rows
    assert row["outcome"] == "failed"
    assert row["total"] == 1
    assert row["types"] == [{"type": "A", "expected": 1, "count": 1}, {"type": "Z", "expected": 1, "count": 0}]
    assert "1 entity was deleted before this" in row["message"]


def test_every_bulk_deletion_writes_one_structured_log_line(caplog):
    caplog.set_level(logging.INFO, logger="app.ngsi.deletions")
    broker = with_bulk(Broker(), "Bulk", 2)
    make_client(broker, None, user="operator-2").post(
        "/api/ngsi/delete-by-types", json={"types": ["Bulk"], "expected": {"Bulk": 2}}
    )
    [line] = [r.getMessage() for r in caplog.records if r.getMessage().startswith("bulk_deletion ")]
    entry = json.loads(line.removeprefix("bulk_deletion "))
    assert entry == {
        "requestedBy": "operator-2",
        "types": [{"type": "Bulk", "expected": 2, "count": 2}],
        "total": 2,
        "outcome": "succeeded",
        "message": None,
    }


def test_a_deletion_still_happens_when_it_cant_be_stored(caplog):
    caplog.set_level(logging.INFO, logger="app.ngsi.deletions")
    broker = with_bulk(Broker(), "Bulk", 2)
    answer = make_client(broker, Rows(fail=True)).post("/api/ngsi/delete-by-types", json={"types": ["Bulk"]})
    assert answer.json() == [{"type": "Bulk", "count": 2}]
    assert any("could not be stored" in r.getMessage() for r in caplog.records)
    assert any(r.getMessage().startswith("bulk_deletion ") for r in caplog.records)


def test_the_record_says_when_it_cant_be_read():
    answer = make_client(db=Rows(fail=True)).get("/api/ngsi/deletions")
    assert answer.json() == {"deletions": [], "detail": "The record of bulk deletions can't be read right now."}


def test_without_a_memory_database_deletions_are_only_logged():
    answer = make_client(db=None).get("/api/ngsi/deletions")
    assert answer.json() == {
        "deletions": [],
        "detail": "There is no memory database: bulk deletions are only written to the backend's log.",
    }


def test_a_deletion_without_sign_in_is_recorded_without_a_name():
    db = Rows()
    make_client(with_bulk(Broker(), "Bulk", 1), db, user=None).post(
        "/api/ngsi/delete-by-types", json={"types": ["Bulk"]}
    )
    assert db.rows[0]["requested_by"] is None


def test_a_request_that_deletes_nothing_is_still_recorded():
    db = Rows()
    make_client(Broker(), db).post("/api/ngsi/delete-by-types", json={"types": ["*"]})
    assert db.rows[0]["total"] == 0 and db.rows[0]["types"] == [{"type": "*", "expected": None, "count": 0}]


def test_a_type_that_fails_part_way_is_recorded_with_what_of_it_went():
    db = Rows()
    broker = with_bulk(Broker(), "Bulk", 1500)
    real, deletes = broker.__call__, []

    def second_page_fails(request):
        if request.url.path.endswith("entityOperations/delete"):
            deletes.append(1)
            if len(deletes) == 2:
                return httpx.Response(500)
        return real(request)

    answer = make_client(second_page_fails, db).post(
        "/api/ngsi/delete-by-types", json={"types": ["Bulk", "Later"], "expected": {"Bulk": 1500}}
    )
    assert answer.status_code == 502
    assert "1000 entities were deleted before this" in answer.json()["error"]["message"]
    [row] = db.rows
    assert row["total"] == 1000
    assert row["types"] == [
        {"type": "Bulk", "expected": 1500, "count": 1000},
        {"type": "Later", "expected": None, "count": None},
    ]


def _request(broker, log):
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(broker=broker, deletions=log, session=Session())))


async def test_the_answer_does_not_wait_for_the_record():
    stored = asyncio.Event()
    db = Rows()
    log = DeletionLog(db, ready=stored.wait)  # the database is not ready until the test says so
    later = BackgroundTasks()
    broker = app_with(with_bulk(Broker(), "Bulk", 2)).state.broker
    answer = await delete_by_types(TypeDeletion(types=["Bulk"]), _request(broker, log), later)
    assert answer == [{"type": "Bulk", "count": 2}]
    assert db.rows == []
    stored.set()
    await later()
    assert db.rows[0]["total"] == 2


async def test_a_cancelled_deletion_is_recorded_and_stays_cancelled():
    class Cancelled:
        async def delete_by_types(self, types, done):
            done.append({"type": "Bulk", "count": 1000})
            raise asyncio.CancelledError

    db = Rows()
    log = DeletionLog(db)
    with pytest.raises(asyncio.CancelledError):
        await delete_by_types(TypeDeletion(types=["Bulk"]), _request(Cancelled(), log), BackgroundTasks())
    await log.settled()
    [row] = db.rows
    assert (row["outcome"], row["total"]) == ("failed", 1000)
    assert "cancelled" in row["message"]


def test_the_log_line_is_written_whatever_the_log_level(caplog):
    root = logging.getLogger()
    level = root.level
    root.setLevel(logging.WARNING)
    try:
        make_client(with_bulk(Broker(), "Bulk", 1), None).post("/api/ngsi/delete-by-types", json={"types": ["Bulk"]})
    finally:
        root.setLevel(level)
    assert any(r.getMessage().startswith("bulk_deletion ") for r in caplog.records)
