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
"""The manuals through the gateway: one JSON-RPC call per read, always with the source's realm."""

import json

import httpx
import pytest

from xana_agent.sources.base import ManualDocument, ManualPassage, ManualSource, SourceUnavailable
from xana_agent.sources.manuals import GatewayError, GatewayManualSource, McpGateway

URL = "http://gateway/mcp"


def gateway(answer, calls=None, key="read-key"):
    """A gateway whose server answers every call with `answer(request)`; records (headers, JSON-RPC body)."""

    def handler(request: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append((request.headers, json.loads(request.content)))
        return answer(request)

    return McpGateway(URL, key, http=httpx.AsyncClient(transport=httpx.MockTransport(handler)))


def rpc(result, sse=False, request_id=1):
    message = {"jsonrpc": "2.0", "id": request_id, "result": result}
    if sse:
        body = f"event: message\ndata: {json.dumps(message)}\n\n"
        return lambda r: httpx.Response(200, text=body, headers={"content-type": "text/event-stream"})
    return lambda r: httpx.Response(200, json=message)


def listed(value):
    """What the gateway sends for a tool that returns a list (wrapped structured content and the JSON text)."""
    return {"content": [{"type": "text", "text": json.dumps(value)}], "structuredContent": {"result": value}}


async def test_a_call_is_one_tools_call_with_the_key_and_without_empty_arguments():
    calls = []
    await gateway(rpc(listed([])), calls).call("list_docs_structured", {"realm": "r", "unused": None})
    [(headers, body)] = calls
    assert headers["authorization"] == "Bearer read-key"
    assert "text/event-stream" in headers["accept"]
    assert body["method"] == "tools/call"
    assert body["params"] == {"name": "list_docs_structured", "arguments": {"realm": "r"}}


@pytest.mark.parametrize("sse", [False, True])
async def test_json_and_event_stream_answers_are_read(sse):
    assert await gateway(rpc(listed([{"filename": "a"}]), sse=sse)).call("t", {}) == [{"filename": "a"}]


async def test_an_object_result_and_a_text_only_result():
    obj = {"content": [{"type": "text", "text": "{}"}], "structuredContent": {"job_id": "j", "status": "queued"}}
    assert await gateway(rpc(obj)).call("t", {}) == {"job_id": "j", "status": "queued"}
    text_only = {"content": [{"type": "text", "text": '{"a": 1}'}]}
    assert await gateway(rpc(text_only)).call("t", {}) == {"a": 1}
    assert await gateway(rpc({"content": []})).call("t", {}) is None


async def test_a_failed_tool_is_an_error_with_the_services_status():
    failed = {
        "isError": True,
        "content": [{"type": "text", "text": "Upstream service returned 404: Job 'x' not found"}],
    }
    with pytest.raises(GatewayError) as excinfo:
        await gateway(rpc(failed)).call("get_ingestion_job", {"job_id": "x"})
    assert excinfo.value.status == 404 and "not found" in str(excinfo.value)


async def test_a_protocol_error_is_an_error_without_a_status():
    def answer(r):
        return httpx.Response(
            200, json={"jsonrpc": "2.0", "id": 1, "error": {"code": -32602, "message": "Unknown tool"}}
        )

    with pytest.raises(GatewayError) as excinfo:
        await gateway(answer).call("nope", {})
    assert excinfo.value.status is None and str(excinfo.value) == "Unknown tool"


async def test_a_413_of_the_gateway_is_a_refusal_of_the_request_with_its_status():
    with pytest.raises(GatewayError) as excinfo:
        await gateway(lambda r: httpx.Response(413, json={"detail": "Request body too large"})).call("t", {})
    assert excinfo.value.status == 413


@pytest.mark.parametrize(
    "answer,reason",
    [
        (lambda r: httpx.Response(401, json={"error": "invalid_token"}), "refused XANA's key"),
        (lambda r: httpx.Response(502, text="bad gateway"), "HTTP 502"),
        (lambda r: httpx.Response(200, text="<html>"), "cannot read"),
        (
            lambda r: httpx.Response(200, text="event: x\n\n", headers={"content-type": "text/event-stream"}),
            "cannot read",
        ),
    ],
)
async def test_an_unusable_gateway_is_unavailable_with_a_safe_reason(answer, reason):
    with pytest.raises(SourceUnavailable, match=reason):
        await gateway(answer).call("t", {})


async def test_an_unreachable_gateway_is_unavailable_without_its_address():
    def answer(r):
        raise httpx.ConnectError("connection refused to http://rag-internal:8000")

    with pytest.raises(SourceUnavailable) as excinfo:
        await gateway(answer).call("t", {})
    assert "rag-internal" not in str(excinfo.value)


# ── The manual source ────────────────────────────────────────────────────────


async def test_the_source_lists_only_completed_documents_of_its_realm():
    calls = []
    docs = [
        {"filename": "a.pdf", "status": "completed", "description": "Press P-200"},
        {"filename": "b.pdf", "status": "processing"},
        {"filename": "c.pdf", "status": "failed"},
    ]
    source = GatewayManualSource(gateway(rpc(listed(docs)), calls), "plant-a")
    assert isinstance(source, ManualSource)
    assert await source.documents() == [ManualDocument(name="a.pdf", description="Press P-200")]
    assert calls[0][1]["params"]["arguments"] == {"realm": "plant-a"}


async def test_the_source_searches_in_its_realm_and_reads_the_hits():
    calls = []
    hits = [
        {
            "text": "Oil max 60 °C",
            "filename": "a.pdf",
            "page": 4,
            "breadcrumb": "3.2 Oil",
            "vector_score": 0.7,
            "rerank_score": 0.9,
        },
        {"text": "", "caption": "Figure of the cooler", "filename": "a.pdf", "page": 5, "vector_score": 0.6},
        {"text": "", "filename": "a.pdf"},  # nothing to show
        {"text": "x", "filename": None},  # no document
    ]
    source = GatewayManualSource(gateway(rpc(listed(hits)), calls), "plant-a")
    found = await source.search("oil limit", 4, ["a.pdf"])
    assert found == [
        ManualPassage(document="a.pdf", location="p. 4, 3.2 Oil", text="Oil max 60 °C", score=0.9),
        ManualPassage(document="a.pdf", location="p. 5", text="Figure of the cooler", score=0.6),
    ]
    assert calls[0][1]["params"]["arguments"] == {
        "query": "oil limit",
        "top_k": 4,
        "top_n": 4,
        "filenames": ["a.pdf"],
        "realm": "plant-a",
    }
