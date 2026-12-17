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

"""The gateway reaches the documents and the ingestion jobs of both indexes."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

from src import server
from src.settings import settings


@pytest.fixture
def call(monkeypatch):
    """Calls a tool through the MCP protocol; returns the requests that the
    ingestion service gets, as "<method> <raw path>", and the tool's answer."""

    def run(tool: str, arguments: dict, status: int = 200, answer=None):
        requests = []

        def service(request: httpx.Request) -> httpx.Response:
            requests.append(f"{request.method} {request.url.raw_path.decode()}")
            return httpx.Response(status, json=answer)

        monkeypatch.setattr(
            server,
            "_ingestion_client",
            httpx.Client(base_url="http://ingestion", transport=httpx.MockTransport(service)),
        )

        async def through_mcp():
            async with Client(server.create_mcp()) as client:
                return await client.call_tool(tool, arguments)

        return requests, json.loads(asyncio.run(through_mcp()).content[0].text)

    monkeypatch.setattr(settings, "MCP_API_KEY", None)
    monkeypatch.setattr(settings, "MCP_READ_API_KEY", None)
    monkeypatch.setattr(settings, "MCP_AUTH_DISABLED", True)
    # Without a key no scope is granted; the scopes have their own tests.
    monkeypatch.setattr(server, "require_scopes", lambda *scopes: None)
    return run


@pytest.mark.parametrize(
    "tool,path",
    [("list_manuals", "/documents"), ("list_docs_structured", "/structured/documents")],
)
def test_list(call, tool, path):
    documents = [{"filename": "manual.pdf", "chunks": 3}]
    assert call(tool, {}, answer=documents) == ([f"GET {path}"], documents)


@pytest.mark.parametrize(
    "tool,path",
    [("delete_manual", "/documents"), ("delete_doc_structured", "/structured/documents")],
)
def test_delete_stays_one_path_segment(call, tool, path):
    answer = {"filename": "../a b.pdf", "deleted_records": 3}
    requests, result = call(tool, {"filename": "../a b.pdf"}, answer=answer)
    assert requests == [f"DELETE {path}/..%2Fa%20b.pdf"]
    assert result == answer


@pytest.mark.parametrize(
    "arguments,path",
    [
        ({"job_id": "abc"}, "/jobs/abc"),
        ({"job_id": "abc", "structured": True}, "/structured/jobs/abc"),
        ({"job_id": "../documents"}, "/jobs/..%2Fdocuments"),
    ],
)
def test_get_ingestion_job(call, arguments, path):
    job = {"job_id": "abc", "status": "failed", "error": "Ingestion failed"}
    assert call("get_ingestion_job", arguments, answer=job) == ([f"GET {path}"], job)


def test_an_unknown_job_is_an_error_with_its_reason(call):
    with pytest.raises(ToolError, match="404.*not found"):
        call("get_ingestion_job", {"job_id": "x"}, 404, {"detail": "Job 'x' not found"})


def test_the_upload_tools_say_how_to_follow_the_job(monkeypatch):
    monkeypatch.setattr(settings, "MCP_AUTH_DISABLED", True)
    monkeypatch.setattr(settings, "MCP_API_KEY", None)
    monkeypatch.setattr(server, "require_scopes", lambda *scopes: None)
    tools = {t.name: t.description for t in asyncio.run(server.create_mcp().list_tools())}
    for name in ("ingest_manual_base64", "ingest_doc_structured_base64"):
        assert "job_id" in tools[name] and "get_ingestion_job" in tools[name]
        assert "summary" not in tools[name]
