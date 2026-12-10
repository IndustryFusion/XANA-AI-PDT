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

"""The record of bulk deletions in a real memory database (the `services` suite)."""

from __future__ import annotations

import asyncio
import os
import uuid

import pytest

from app.memory.migrate import Migrator
from app.memory.store import Database
from app.ngsi.deletions import DeletionLog

pytestmark = pytest.mark.services
MEMORY = os.environ.get("TEST_MEMORY_URL")


@pytest.mark.skipif(not MEMORY, reason="TEST_MEMORY_URL not set")
def test_a_bulk_deletion_is_stored_and_read_back():
    async def run():
        await Migrator(MEMORY).apply()
        db = Database(MEMORY)
        await db.open()
        try:
            record = DeletionLog(db)
            who = f"operator-{uuid.uuid4().hex[:8]}"
            types = [
                {"type": "urn:t:Bulk", "expected": 3, "count": 4},
                {"type": "urn:t:Z", "expected": 1, "count": None},
            ]
            await record.record(who, types, "failed", "The broker failed. 4 entities were deleted before this.")
            latest = (await record.recent())["deletions"][0]
            assert latest["requestedBy"] == who
            assert latest["types"] == types
            assert (latest["total"], latest["outcome"]) == (4, "failed")
            assert latest["message"].endswith("deleted before this.")
        finally:
            await db.close()

    asyncio.run(run())
