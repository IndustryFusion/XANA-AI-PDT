# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the retrieval-service FastAPI endpoints.

RetrievalPipeline / StructuredRetrievalPipeline are patched, so no real
pgvector, embedding server or VLM is needed.
"""

from __future__ import annotations

import sys
import types
from unittest.mock import MagicMock, patch

# ── stub heavy optional deps so src.api can be imported in a lean env ────────
def _pkg(name: str) -> types.ModuleType:
    """Create a stub module that Python accepts as a package (has __path__)."""
    m = types.ModuleType(name)
    m.__path__ = []  # type: ignore[attr-defined]
    m.__package__ = name
    return m


for _name in ("pg8000", "pg8000.dbapi"):
    if _name not in sys.modules:
        sys.modules[_name] = _pkg(_name)

from fastapi.testclient import TestClient  # noqa: E402

from src.api import app  # noqa: E402

client = TestClient(app)

# ── sample data ───────────────────────────────────────────────────────────────

_HIT = {
    "text": "Maximum allowable vibration on shaft bearings: 4.5 mm/s RMS.",
    "filename": "maintenance_manual.pdf",
    "page": 42,
    "breadcrumb": "Section 3.2 Bearings",
    "vector_score": 0.91,
    "rerank_score": 0.95,
}

_HIT_WITH_IMAGE = {
    **_HIT,
    "image_base64": "iVBORw0KGgo=",  # must be stripped from REST response
}

_STRUCTURED_HIT = {
    "text": "Cooling fan replacement interval: 2000 operating hours.",
    "filename": "service_guide.pdf",
    "page": 18,
    "section": "Section 2.1 Cooling",
    "breadcrumb": "Service Guide > Chapter 2 > Section 2.1 Cooling",
    "vector_score": 0.83,
    "rerank_score": 0.87,
}


# ── /health ───────────────────────────────────────────────────────────────────

def test_health_returns_ok():
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "healthy"
    # Health also reports embedding, VLM and reranker provider info
    assert "provider" in data["embedding"]
    assert "model" in data["embedding"]
    assert "provider" in data["vlm"]
    assert "enabled" in data["reranker"]


# ── POST /retrieve ────────────────────────────────────────────────────────────

def test_retrieve_returns_hits():
    mock_pipeline = MagicMock()
    mock_pipeline.retrieve.return_value = [_HIT]

    with patch("src.api.get_retrieval", return_value=mock_pipeline):
        resp = client.post("/retrieve", json={"query": "bearing vibration threshold"})

    assert resp.status_code == 200
    hits = resp.json()
    assert len(hits) == 1
    assert hits[0]["text"] == _HIT["text"]
    assert hits[0]["vector_score"] == pytest.approx(0.91)


def test_retrieve_strips_image_base64():
    mock_pipeline = MagicMock()
    mock_pipeline.retrieve.return_value = [_HIT_WITH_IMAGE]

    with patch("src.api.get_retrieval", return_value=mock_pipeline):
        resp = client.post("/retrieve", json={"query": "bearing"})

    hits = resp.json()
    assert "image_base64" not in hits[0]


def test_retrieve_returns_empty_when_no_hits():
    mock_pipeline = MagicMock()
    mock_pipeline.retrieve.return_value = []

    with patch("src.api.get_retrieval", return_value=mock_pipeline):
        resp = client.post("/retrieve", json={"query": "nonexistent topic"})

    assert resp.status_code == 200
    assert resp.json() == []


def test_retrieve_pipeline_error_returns_500():
    mock_pipeline = MagicMock()
    mock_pipeline.retrieve.side_effect = RuntimeError("pgvector unavailable")

    with patch("src.api.get_retrieval", return_value=mock_pipeline):
        resp = client.post("/retrieve", json={"query": "bearing"})

    assert resp.status_code == 500


def test_retrieve_passes_top_k_and_filename():
    mock_pipeline = MagicMock()
    mock_pipeline.retrieve.return_value = [_HIT]

    with patch("src.api.get_retrieval", return_value=mock_pipeline):
        client.post(
            "/retrieve",
            json={"query": "vibration", "top_k": 3, "filename": "maintenance_manual.pdf"},
        )

    call_kwargs = mock_pipeline.retrieve.call_args
    assert call_kwargs.kwargs.get("top_k") == 3
    # filename becomes a where-clause filter
    where = call_kwargs.kwargs.get("where")
    assert where == {"filename": {"$eq": "maintenance_manual.pdf"}}


# ── POST /structured/retrieve ─────────────────────────────────────────────────

import pytest

try:
    from src.structured_api import router as _structured_router
    _STRUCTURED_AVAILABLE = True
except Exception:
    _STRUCTURED_AVAILABLE = False


@pytest.mark.skipif(not _STRUCTURED_AVAILABLE, reason="structured pipeline not available")
def test_structured_retrieve_returns_hits_with_section():
    mock_pipeline = MagicMock()
    mock_pipeline.retrieve.return_value = [_STRUCTURED_HIT]

    with patch("src.structured_api.get_retrieval", return_value=mock_pipeline):
        resp = client.post(
            "/structured/retrieve",
            json={"query": "cooling fan replacement interval"},
        )

    assert resp.status_code == 200
    hits = resp.json()
    assert len(hits) == 1
    assert hits[0]["section"] == "Section 2.1 Cooling"
    assert "breadcrumb" in hits[0]


@pytest.mark.skipif(not _STRUCTURED_AVAILABLE, reason="structured pipeline not available")
def test_structured_retrieve_strips_image_base64():
    mock_pipeline = MagicMock()
    mock_pipeline.retrieve.return_value = [{**_STRUCTURED_HIT, "image_base64": "iVBO="}]

    with patch("src.structured_api.get_retrieval", return_value=mock_pipeline):
        resp = client.post("/structured/retrieve", json={"query": "cooling"})

    assert "image_base64" not in resp.json()[0]


@pytest.mark.skipif(not _STRUCTURED_AVAILABLE, reason="structured pipeline not available")
def test_structured_retrieve_passes_filename_filter():
    mock_pipeline = MagicMock()
    mock_pipeline.retrieve.return_value = [_STRUCTURED_HIT]

    with patch("src.structured_api.get_retrieval", return_value=mock_pipeline):
        client.post(
            "/structured/retrieve",
            json={"query": "cooling", "filename": "service_guide.pdf"},
        )

    where = mock_pipeline.retrieve.call_args.kwargs.get("where")
    assert where == {"filename": {"$eq": "service_guide.pdf"}}


@pytest.mark.skipif(not _STRUCTURED_AVAILABLE, reason="structured pipeline not available")
def test_structured_retrieve_pipeline_error_returns_500():
    mock_pipeline = MagicMock()
    mock_pipeline.retrieve.side_effect = RuntimeError("embedding service down")

    with patch("src.structured_api.get_retrieval", return_value=mock_pipeline):
        resp = client.post("/structured/retrieve", json={"query": "cooling"})

    assert resp.status_code == 500


# ── filenames list ($in) filter ────────────────────────────────────────────────

def test_retrieve_passes_filenames_list_as_in_filter():
    mock_pipeline = MagicMock()
    mock_pipeline.retrieve.return_value = [_HIT]

    with patch("src.api.get_retrieval", return_value=mock_pipeline):
        client.post(
            "/retrieve",
            json={
                "query": "vibration",
                "filenames": ["maintenance_manual.pdf", "service_guide.pdf"],
            },
        )

    where = mock_pipeline.retrieve.call_args.kwargs.get("where")
    assert where == {"filename": {"$in": ["maintenance_manual.pdf", "service_guide.pdf"]}}


def test_retrieve_filenames_takes_precedence_over_single_filename():
    """When both filename and filenames are supplied, filenames wins."""
    mock_pipeline = MagicMock()
    mock_pipeline.retrieve.return_value = []

    with patch("src.api.get_retrieval", return_value=mock_pipeline):
        client.post(
            "/retrieve",
            json={
                "query": "vibration",
                "filename": "maintenance_manual.pdf",
                "filenames": ["a.pdf", "b.pdf"],
            },
        )

    where = mock_pipeline.retrieve.call_args.kwargs.get("where")
    assert where == {"filename": {"$in": ["a.pdf", "b.pdf"]}}


@pytest.mark.skipif(not _STRUCTURED_AVAILABLE, reason="structured pipeline not available")
def test_structured_retrieve_passes_filenames_list_as_in_filter():
    mock_pipeline = MagicMock()
    mock_pipeline.retrieve.return_value = [_STRUCTURED_HIT]

    with patch("src.structured_api.get_retrieval", return_value=mock_pipeline):
        client.post(
            "/structured/retrieve",
            json={
                "query": "cooling",
                "filenames": ["service_guide.pdf", "laser_manual.pdf"],
            },
        )

    where = mock_pipeline.retrieve.call_args.kwargs.get("where")
    assert where == {"filename": {"$in": ["service_guide.pdf", "laser_manual.pdf"]}}


# ── security-review hardening ─────────────────────────────────────────────────

@pytest.mark.parametrize("route", ["/retrieve", "/answer", "/structured/retrieve", "/structured/answer"])
@pytest.mark.parametrize("field,value", [("top_k", 10**9), ("top_k", 0), ("top_n", 10**9), ("top_n", -1)])
def test_out_of_range_top_k_top_n_rejected(route, field, value):
    resp = client.post(route, json={"query": "q", field: value})
    assert resp.status_code == 422


def test_retrieval_requires_api_key_when_configured(monkeypatch):
    from common_lib.settings import settings

    monkeypatch.setattr(settings, "AUTH_DISABLED", False)
    monkeypatch.setattr(settings, "API_KEY", "k3y")
    assert client.post("/retrieve", json={"query": "q"}).status_code == 401
    assert client.post("/structured/retrieve", json={"query": "q"}).status_code == 401
    assert client.get("/health").status_code == 200
    with patch("src.api.get_retrieval") as get_retrieval:
        get_retrieval.return_value.retrieve.return_value = []
        resp = client.post("/retrieve", json={"query": "q"}, headers={"X-API-Key": "k3y"})
    assert resp.status_code == 200


def test_retrieve_500_does_not_leak_exception_text():
    mock_pipeline = MagicMock()
    mock_pipeline.retrieve.side_effect = RuntimeError("connection to 10.0.0.5 refused")

    with patch("src.api.get_retrieval", return_value=mock_pipeline):
        resp = client.post("/retrieve", json={"query": "bearing"})

    assert resp.status_code == 500
    assert "10.0.0.5" not in resp.text


def test_health_reports_degraded_reranker():
    import requests
    from common_lib.clients.reranker_client import RerankerClient

    reranker = RerankerClient(endpoint="http://reranker/rerank", model_name="m")
    with patch(
        "common_lib.clients.reranker_client.requests.post",
        side_effect=requests.ConnectionError("down"),
    ):
        assert reranker.rerank("q", ["a", "b"]) == [(0, 0.0), (1, 0.0)]

    data = client.get("/health").json()["reranker"]
    assert data["last_call_ok"] is False
    assert data["last_error"] == "ConnectionError"


def test_health_hides_backends_from_callers_without_a_key(monkeypatch):
    from common_lib.settings import settings

    monkeypatch.setattr(settings, "AUTH_DISABLED", False)
    monkeypatch.setattr(settings, "API_KEY", "k3y")
    assert client.get("/health").json() == {"status": "healthy"}
    assert "reranker" in client.get("/health", headers={"X-API-Key": "k3y"}).json()


def test_health_probe_calls_the_reranker(monkeypatch):
    from common_lib.settings import settings

    monkeypatch.setattr(settings, "ENABLE_RERANKER", True)
    with patch("src.api.RerankerClient") as reranker:
        client.get("/health?probe=true")
    reranker.return_value.rerank.assert_called_once()


def test_read_key_can_query(monkeypatch):
    from common_lib.settings import settings

    monkeypatch.setattr(settings, "AUTH_DISABLED", False)
    monkeypatch.setattr(settings, "API_KEY", "k3y")
    monkeypatch.setattr(settings, "API_READ_KEY", "r3ad")
    with patch("src.api.get_retrieval") as retrieval:
        retrieval.return_value.retrieve.return_value = []
        resp = client.post("/retrieve", json={"query": "q"}, headers={"X-API-Key": "r3ad"})
    assert resp.status_code == 200


def test_overlong_query_is_rejected():
    from common_lib.settings import settings

    query = "x" * (settings.RETRIEVAL_MAX_QUERY_CHARS + 1)
    assert client.post("/retrieve", json={"query": query}).status_code == 422
