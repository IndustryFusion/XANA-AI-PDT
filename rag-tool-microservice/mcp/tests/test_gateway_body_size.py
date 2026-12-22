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

"""Documents above the MCP SDK's own 4 MiB request limit reach the ingestion service; the gateway's
MCP_MAX_REQUEST_BYTES is the limit that counts."""

from __future__ import annotations

import base64
import json

import httpx
import pytest
from fastmcp.server import http as fastmcp_http
from starlette.testclient import TestClient

from src import server
from src.main import allow_requests_up_to
from src.settings import settings

NAME = "Installationsanleitung CUBE.pdf"


@pytest.fixture
def gateway(monkeypatch):
    """The gateway's HTTP app with a fake ingestion service; answers the HTTP status of one upload of `size` bytes."""
    received = []

    def ingestion(request: httpx.Request) -> httpx.Response:
        received.append(json.loads(request.content))
        return httpx.Response(202, json={"job_id": "j", "filename": NAME, "status": "queued"})

    monkeypatch.setattr(settings, "MCP_API_KEY", None)
    monkeypatch.setattr(settings, "MCP_READ_API_KEY", None)
    monkeypatch.setattr(settings, "MCP_AUTH_DISABLED", True)
    monkeypatch.setattr(server, "require_scopes", lambda *scopes: None)
    monkeypatch.setattr(server, "_ingestion_client", httpx.Client(base_url="http://i", transport=httpx.MockTransport(ingestion)))
    manager = fastmcp_http.FastMCPStreamableHTTPSessionManager
    for attribute in ("__init__", "_rag_original_init", "_rag_max_bytes"):
        if attribute in vars(manager):
            monkeypatch.setattr(manager, attribute, vars(manager)[attribute])

    def upload(size: int) -> int:
        app = server.create_mcp().http_app(path="/mcp", stateless_http=True)
        body = {
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "ingest_doc_structured_base64", "arguments": {
                "filename": NAME, "file_base64": base64.b64encode(b"%PDF" + b"x" * (size - 4)).decode(), "realm": "iff",
            }},
        }
        headers = {"Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-06-18"}
        with TestClient(app) as client:
            return client.post("/mcp", json=body, headers=headers).status_code

    upload.received = received
    return upload


def test_without_the_fix_the_sdk_refuses_a_5_mb_document(gateway):
    assert gateway(5 * 1024 * 1024) == 413
    assert gateway.received == []


def test_a_document_above_4_mib_reaches_the_ingestion_service(gateway):
    allow_requests_up_to(settings.MCP_MAX_REQUEST_BYTES)
    assert gateway(5 * 1024 * 1024 + 455_519) == 200  # the size of the manual that failed
    assert gateway.received[0]["filename"] == NAME
    assert gateway.received[0]["realm"] == "iff"


def test_applying_the_limit_twice_keeps_one_wrapper():
    allow_requests_up_to(settings.MCP_MAX_REQUEST_BYTES)
    init = fastmcp_http.FastMCPStreamableHTTPSessionManager.__init__
    allow_requests_up_to(settings.MCP_MAX_REQUEST_BYTES)
    assert fastmcp_http.FastMCPStreamableHTTPSessionManager.__init__ is init
