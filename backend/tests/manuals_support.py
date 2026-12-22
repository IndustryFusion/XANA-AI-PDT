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
"""A RAG tool gateway in memory: its structured tools over JSON-RPC, one collection per realm, and its two keys."""

from __future__ import annotations

import base64
import hashlib
import json
import re
from typing import Any

import httpx

URL = "http://rag-tool-mcp:8000/mcp"
FULL_KEY = "rag-full-key"
READ_KEY = "rag-read-key"
WRITE_TOOLS = {"ingest_doc_structured_base64", "describe_doc_structured", "delete_doc_structured"}
SETTINGS = {"rag_gateway_url": URL, "rag_gateway_api_key": FULL_KEY, "rag_gateway_read_key": READ_KEY}


def words(text: str) -> set[str]:
    return set(re.findall(r"[a-z]{4,}", text.casefold()))


class FakeGateway:
    """Documents are ingested at once (`ingest_now`) or stay queued until `finish`. Records each call as
    (tool, arguments, key)."""

    def __init__(self, ingest_now: bool = True) -> None:
        self.realms: dict[str | None, dict[str, dict[str, Any]]] = {}
        self.calls: list[tuple[str, dict[str, Any], str | None]] = []
        self.ingest_now = ingest_now
        self.down = False

    def add(self, realm: str | None, name: str, text: str, description: str = "") -> None:
        job = hashlib.sha256(text.encode()).hexdigest()
        self.realms.setdefault(realm, {})[name] = {
            "filename": name, "status": "completed", "text": text, "job_id": job, "description": description,
            "created_at": "2026-12-19T10:00:00+00:00",
        }  # fmt: skip

    def finish(self, realm: str | None, name: str) -> None:
        self.realms[realm][name]["status"] = "completed"

    max_body: int | None = None  # a body above this is refused with 413, as by the gateway's transport

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("connection refused")
        if self.max_body is not None and len(request.content) > self.max_body:
            return httpx.Response(413, json={"detail": "Request body too large"})
        key = request.headers.get("authorization", "").removeprefix("Bearer ") or None
        if key not in (FULL_KEY, READ_KEY):
            return httpx.Response(401, json={"error": "invalid_token"})
        message = json.loads(request.content)
        tool, arguments = message["params"]["name"], message["params"]["arguments"]
        self.calls.append((tool, arguments, key))
        if tool in WRITE_TOOLS and key != FULL_KEY:
            return self._answer(message, error=f"Unknown tool: {tool}")
        try:
            result = getattr(self, tool)(**arguments)
        except LookupError as exc:
            return self._answer(message, failed=f"Upstream service returned 404: {exc}")
        return self._answer(message, result=result)

    @staticmethod
    def _answer(message, result: Any = None, error: str | None = None, failed: str | None = None) -> httpx.Response:
        body: dict[str, Any] = {"jsonrpc": "2.0", "id": message["id"]}
        if error:
            body["error"] = {"code": -32602, "message": error}
        elif failed:
            body["result"] = {"isError": True, "content": [{"type": "text", "text": failed}]}
        else:
            body["result"] = {
                "content": [{"type": "text", "text": json.dumps(result)}],
                "structuredContent": result if isinstance(result, dict) else {"result": result},
            }
        return httpx.Response(200, json=body)

    def _docs(self, realm: str | None) -> dict[str, dict[str, Any]]:
        return self.realms.setdefault(realm, {})

    # The tools --------------------------------------------------------------------------------------------------

    # What describe_models answers: per stage provider, model, whether the endpoint lists it.
    models: dict[str, dict[str, Any]] = {
        "embedding": {"provider": "ollama", "model": "bge-m3", "available": True},
        "vlm": {"provider": "ollama", "model": "gemma4", "available": True},
        "reranker": {"enabled": False, "provider": "ollama", "model": "bge-m3"},
    }

    def describe_models(self) -> dict[str, Any]:
        return self.models

    def list_docs_structured(self, realm: str | None = None) -> list[dict[str, Any]]:
        return [
            {k: v for k, v in d.items() if k != "text"} | ({"chunks": 1} if d["status"] == "completed" else {})
            for d in self._docs(realm).values()
        ]

    def ingest_doc_structured_base64(self, filename: str, file_base64: str, realm: str | None = None) -> dict:
        text = base64.b64decode(file_base64).decode(errors="replace")
        for doc in self._docs(realm).values():
            if doc["text"] == text:
                state = "in_progress" if doc["status"] == "processing" else "already_ingested"
                return {"job_id": doc["job_id"], "filename": doc["filename"], "status": state}
        self.add(realm, filename, text)
        doc = self._docs(realm)[filename]
        if not self.ingest_now:
            doc["status"] = "processing"
            doc["progress"] = {"stage": "embedding", "done": 1, "total": 4, "since": "2026-12-19T10:01:00+00:00"}
        return {"job_id": doc["job_id"], "filename": filename, "status": "queued"}

    def get_ingestion_job(self, job_id: str, structured: bool = False, realm: str | None = None) -> dict:
        for doc in self._docs(realm).values():
            if doc["job_id"] == job_id:
                summary = (
                    {"text_chunks_ingested": 3, "image_records_ingested": 1} if doc["status"] == "completed" else None
                )
                return {"job_id": job_id, "filename": doc["filename"], "status": doc["status"], "summary": summary,
                        "error": None, "progress": doc.get("progress")}  # fmt: skip
        raise LookupError(f"Job '{job_id}' not found")

    def describe_doc_structured(self, filename: str, description: str, realm: str | None = None) -> dict:
        if filename not in self._docs(realm):
            raise LookupError(f"Document '{filename}' not found")
        self._docs(realm)[filename]["description"] = description
        return {"filename": filename, "description": description}

    def delete_doc_structured(self, filename: str, realm: str | None = None) -> dict:
        removed = self._docs(realm).pop(filename, None)
        return {"filename": filename, "deleted_records": 1 if removed else 0}

    def search_doc_structured(
        self, query: str, top_k: int = 5, top_n: int | None = None, filenames=None, realm: str | None = None, **_: Any
    ) -> list[dict[str, Any]]:
        hits = []
        for doc in self._docs(realm).values():
            if doc["status"] != "completed" or (filenames and doc["filename"] not in filenames):
                continue
            overlap = len(words(query) & words(doc["text"]))
            if overlap:
                hits.append({"text": doc["text"], "filename": doc["filename"], "page": 1, "breadcrumb": "1 Intro",
                             "vector_score": overlap / 10})  # fmt: skip
        return sorted(hits, key=lambda h: h["vector_score"], reverse=True)[:top_k]


def data_url(text: str, kind: str = "application/pdf") -> str:
    return f"data:{kind};base64,{base64.b64encode(text.encode()).decode()}"
