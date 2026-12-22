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

"""The structured tools pass the caller's realm to the services, and only when one is given."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest
from fastmcp import Client

from src import server
from src.settings import settings


@pytest.fixture
def call(monkeypatch):
    """Calls a tool through the MCP protocol; returns the requests the services
    get, as (method, raw path with query, JSON body or None)."""

    def run(tool: str, arguments: dict):
        requests = []
        # The list and search tools answer with a list, the others with an object.
        answer = [] if tool.startswith(("list_", "search_")) else {}

        def service(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content) if request.content else None
            requests.append((request.method, request.url.raw_path.decode(), body))
            return httpx.Response(200, json=answer)

        for name in ("_ingestion_client", "_retrieval_client"):
            client = httpx.Client(base_url="http://service", transport=httpx.MockTransport(service))
            monkeypatch.setattr(server, name, client)

        async def through_mcp():
            async with Client(server.create_mcp()) as client:
                await client.call_tool(tool, arguments)

        asyncio.run(through_mcp())
        return requests

    monkeypatch.setattr(settings, "MCP_API_KEY", None)
    monkeypatch.setattr(settings, "MCP_READ_API_KEY", None)
    monkeypatch.setattr(settings, "MCP_AUTH_DISABLED", True)
    monkeypatch.setattr(server, "require_scopes", lambda *scopes: None)
    return run


@pytest.mark.parametrize(
    "tool,arguments,method,path",
    [
        ("list_docs_structured", {}, "GET", "/structured/documents"),
        ("delete_doc_structured", {"filename": "m.pdf"}, "DELETE", "/structured/documents/m.pdf"),
        ("get_ingestion_job", {"job_id": "j", "structured": True}, "GET", "/structured/jobs/j"),
    ],
)
def test_realm_goes_into_the_query(call, tool, arguments, method, path):
    assert call(tool, {**arguments, "realm": "plant-a"}) == [(method, f"{path}?realm=plant-a", None)]
    assert call(tool, arguments) == [(method, path, None)]


def test_the_realm_is_url_encoded(call):
    assert call("list_docs_structured", {"realm": "a&b=c"}) == [
        ("GET", "/structured/documents?realm=a%26b%3Dc", None)
    ]


@pytest.mark.parametrize(
    "tool,arguments,path",
    [
        ("search_doc_structured", {"query": "q"}, "/structured/retrieve"),
        ("answer_from_doc_structured", {"query": "q"}, "/structured/answer"),
        ("ingest_doc_structured_base64", {"filename": "m.pdf", "file_base64": "eA=="}, "/structured/ingest/base64"),
        ("ingest_doc_structured_path", {"file_path": "/docs/m.pdf"}, "/structured/ingest/path"),
    ],
)
def test_realm_goes_into_the_body(call, tool, arguments, path):
    [(method, sent_path, body)] = call(tool, {**arguments, "realm": "plant-a"})
    assert (method, sent_path, body["realm"]) == ("POST", path, "plant-a")
    [(_, _, body)] = call(tool, arguments)
    assert body["realm"] is None


def test_search_restricts_to_several_documents(call):
    [(_, _, body)] = call("search_doc_structured", {"query": "q", "filenames": ["a.pdf", "b.pdf"]})
    assert body["filenames"] == ["a.pdf", "b.pdf"]


def test_describe_sets_the_description_in_the_realm(call):
    requests = call("describe_doc_structured", {"filename": "a b.pdf", "description": "Mixer X", "realm": "r"})
    assert requests == [("PATCH", "/structured/documents/a%20b.pdf?realm=r", {"description": "Mixer X"})]


def test_describe_needs_the_write_scope(monkeypatch):
    monkeypatch.setattr(settings, "MCP_API_KEY", "full")
    tools = {tool.name for tool in asyncio.run(server.create_mcp().list_tools())}
    assert "describe_doc_structured" not in tools  # listed without a token: read tools only


def test_describe_models_asks_the_retrieval_service_with_its_model_check(call, monkeypatch):
    requests = call("describe_models", {})
    assert requests == [("GET", "/health?models=true", None)]
