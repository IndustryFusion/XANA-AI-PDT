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

"""/ready answers whether the service can work, /health only that it runs."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from common_lib.settings import settings
from src.api import app

client = TestClient(app)


@pytest.fixture
def connect():
    with patch("src.api.PgVectorStore") as store_class:
        yield store_class.return_value._connect


def test_ready_with_a_database(connect):
    resp = client.get("/ready")
    assert resp.status_code == 200
    assert resp.json()["pgvector"] == {"ok": True}


def test_not_ready_without_a_database(connect):
    connect.side_effect = OSError("connection to db-internal-host refused")
    resp = client.get("/ready")
    assert resp.status_code == 503
    assert resp.json()["pgvector"]["ok"] is False
    assert "db-internal-host" not in resp.text


def test_health_stays_200_without_a_database(connect):
    """Liveness: a restart of the pod doesn't bring the database back."""
    connect.side_effect = OSError("refused")
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["pgvector"]["ok"] is False


@pytest.mark.parametrize("path", ["/health", "/ready"])
def test_the_connection_goes_back_to_the_pool_after_a_failed_query(connect, path):
    conn = MagicMock()
    conn.cursor.return_value.execute.side_effect = OSError("connection lost")
    connect.return_value = conn
    assert client.get(path).json()["pgvector"]["ok"] is False
    conn.close.assert_called_once_with()


def test_ready_needs_no_key(connect, monkeypatch):
    """The kubelet has none."""
    monkeypatch.setattr(settings, "AUTH_DISABLED", False)
    monkeypatch.setattr(settings, "API_KEY", "k3y")
    assert client.get("/ready").status_code == 200
