# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0

"""Gateway auth, tool scopes, error masking and the request size limit."""

from __future__ import annotations

import asyncio
from unittest.mock import MagicMock

import httpx
import pytest
from fastmcp.exceptions import ToolError
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from src import server
from src.main import BodySizeLimitMiddleware
from src.settings import settings

READ_TOOLS = {
    "answer_from_manuals",
    "search_doc",
    "list_manuals",
    "list_docs_structured",
    "get_ingestion_job",
    "answer_from_doc_structured",
    "search_doc_structured",
    "describe_models",
}


def _verify(token: str):
    verifier = server.ApiKeyVerifier("full", "read")
    return asyncio.run(verifier.verify_token(token))


def test_keys_map_to_scopes():
    assert set(_verify("full").scopes) == {"read", "write"}
    assert _verify("read").scopes == ["read"]
    assert _verify("wrong") is None


def test_refuses_to_start_without_a_key(monkeypatch):
    monkeypatch.setattr(settings, "MCP_API_KEY", None)
    monkeypatch.setattr(settings, "MCP_READ_API_KEY", None)
    monkeypatch.setattr(settings, "MCP_AUTH_DISABLED", False)
    with pytest.raises(RuntimeError):
        server._auth_provider()


def test_open_only_when_explicitly_disabled(monkeypatch):
    monkeypatch.setattr(settings, "MCP_API_KEY", None)
    monkeypatch.setattr(settings, "MCP_READ_API_KEY", None)
    monkeypatch.setattr(settings, "MCP_AUTH_DISABLED", True)
    assert server._auth_provider() is None


def test_only_query_and_list_tools_work_without_the_write_scope(monkeypatch):
    monkeypatch.setattr(settings, "MCP_API_KEY", "full")
    tools = asyncio.run(server.create_mcp().list_tools())
    assert {tool.name for tool in tools} == READ_TOOLS


def test_upstream_errors_do_not_expose_internal_urls():
    request = httpx.Request("GET", "http://rag-internal-host:8000/documents")
    response = httpx.Response(403, json={"detail": "This API key is read-only"}, request=request)
    with pytest.raises(ToolError) as excinfo:
        server._checked_json(response)
    assert "rag-internal-host" not in str(excinfo.value)
    assert "read-only" in str(excinfo.value)


def test_non_json_upstream_error_is_handled():
    response = httpx.Response(502, text="<html>bad gateway</html>", request=MagicMock())
    with pytest.raises(ToolError) as excinfo:
        server._checked_json(response)
    assert "bad gateway" not in str(excinfo.value)


async def _echo(request: Request) -> PlainTextResponse:
    return PlainTextResponse(str(len(await request.body())))


def _limited_client() -> TestClient:
    app = Starlette(routes=[Route("/", _echo, methods=["POST"])])
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=4)
    return TestClient(app)


def test_body_limit_allows_small_requests():
    assert _limited_client().post("/", content=b"1234").text == "4"


def test_body_limit_applies_with_and_without_content_length():
    def chunks():
        yield b"12345"

    client = _limited_client()
    assert client.post("/", content=b"12345").status_code == 413
    assert client.post("/", content=chunks()).status_code == 413
