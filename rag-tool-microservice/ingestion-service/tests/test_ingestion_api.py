# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the ingestion-service FastAPI endpoints.

All external dependencies (IngestionPipeline, PgVectorStore, SeaweedFSClient)
are patched so no real DB, filesystem or model server is required.

Heavy optional dependencies (pypdfium2, pdfminer.six, pdfplumber, docling) are stubbed out
at import time so these tests run without installing the full Docker image
dependency stack.
"""

from __future__ import annotations

import base64
import importlib.util
import sys
import types
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient


def _installed(name: str) -> bool:
    try:
        return importlib.util.find_spec(name.split(".")[0]) is not None
    except (ImportError, ValueError):
        return False


# ── stub heavy optional deps so src.api can be imported in a lean env ────────
for _mod in ("pypdfium2", "pypdfium2.raw", "pdfminer", "pdfminer.high_level",
             "pdfminer.layout", "pdfplumber", "docling", "torch", "transformers"):
    if _mod not in sys.modules and not _installed(_mod):
        sys.modules[_mod] = types.ModuleType(_mod)

# pypdfium2 / pdfminer.six (pdf_parser imports these at module load)
if not _installed("pypdfium2"):
    sys.modules["pypdfium2"].PdfDocument = MagicMock()  # type: ignore[attr-defined]
    sys.modules["pypdfium2"].raw = sys.modules["pypdfium2.raw"]  # type: ignore[attr-defined]
if not _installed("pdfminer"):
    sys.modules["pdfminer.high_level"].extract_pages = MagicMock()  # type: ignore[attr-defined]
    sys.modules["pdfminer.layout"].LAParams = MagicMock()  # type: ignore[attr-defined]
    sys.modules["pdfminer.layout"].LTTextContainer = type("LTTextContainer", (), {})  # type: ignore[attr-defined]

# PIL / Pillow
if not _installed("PIL"):
    _pil = types.ModuleType("PIL")
    _pil_image = types.ModuleType("PIL.Image")
    _pil_image.open = MagicMock()  # type: ignore[attr-defined]
    _pil_image.Image = MagicMock()
    sys.modules["PIL"] = _pil
    sys.modules["PIL.Image"] = _pil_image
    _pil.Image = _pil_image  # type: ignore[attr-defined]

from src.api import app  # noqa: E402

client = TestClient(app)

# ── helpers ───────────────────────────────────────────────────────────────────

TINY_PDF_B64 = base64.b64encode(b"%PDF-1.4 tiny-fixture").decode()

_SAMPLE_JOB = {
    "job_id": "job-abc",
    "filename": "manual.pdf",
    "status": "completed",
    "chunks": 12,
    "created_at": "2026-09-17T10:00:00Z",
}

_SAMPLE_DOCS = [
    {"filename": "manual.pdf", "chunks": 12, "status": "completed", "created_at": "2026-09-17T10:00:00Z"},
    {"filename": "guide.pdf",  "chunks": 8,  "status": "completed", "created_at": "2026-09-15T08:00:00Z"},
]


# ── /health ───────────────────────────────────────────────────────────────────

def test_health_returns_ok():
    with patch("src.api.PgVectorStore") as mock_store_cls:
        mock_conn = MagicMock()
        mock_store_cls.return_value._connect.return_value = mock_conn
        resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "healthy"
    assert data["pgvector"]["ok"] is True


# ── POST /ingest/base64 ───────────────────────────────────────────────────────

def test_ingest_base64_returns_queued():
    mock_pipeline = MagicMock()
    mock_pipeline.begin_ingest_base64.return_value = {
        "claimed": True,
        "job_id": "job-abc",
        "doc_path": "/tmp/manual.pdf",
    }
    mock_pipeline.run_ingestion = MagicMock()

    with patch("src.api.get_ingestion", return_value=mock_pipeline):
        resp = client.post(
            "/ingest/base64",
            json={"filename": "manual.pdf", "pdf_base64": TINY_PDF_B64},
        )

    assert resp.status_code == 202
    body = resp.json()
    assert body["job_id"] == "job-abc"
    assert body["status"] == "queued"
    assert body["filename"] == "manual.pdf"


def test_ingest_base64_already_ingested_returns_summary():
    mock_pipeline = MagicMock()
    mock_pipeline.begin_ingest_base64.return_value = {
        "claimed": False,
        "job_id": "abc123",
        "status": "completed",
        "filename": "manual.pdf",
        "summary": {"text_chunks_ingested": 3},
    }

    with patch("src.api.get_ingestion", return_value=mock_pipeline):
        resp = client.post(
            "/ingest/base64",
            json={"filename": "manual.pdf", "pdf_base64": TINY_PDF_B64},
        )

    assert resp.status_code == 202
    assert resp.json()["status"] == "already_ingested"
    assert resp.json()["job_id"] == "abc123"
    assert resp.json()["summary"] == {"text_chunks_ingested": 3}


def test_ingest_base64_in_progress_returns_already_queued():
    mock_pipeline = MagicMock()
    mock_pipeline.begin_ingest_base64.return_value = {
        "claimed": False,
        "job_id": "abc123",
        "status": "processing",
        "filename": "manual.pdf",
    }

    with patch("src.api.get_ingestion", return_value=mock_pipeline):
        resp = client.post(
            "/ingest/base64",
            json={"filename": "manual.pdf", "pdf_base64": TINY_PDF_B64},
        )

    assert resp.status_code == 409


def test_ingest_base64_pipeline_error_returns_500():
    mock_pipeline = MagicMock()
    mock_pipeline.begin_ingest_base64.side_effect = RuntimeError("DB unavailable")

    with patch("src.api.get_ingestion", return_value=mock_pipeline):
        resp = client.post(
            "/ingest/base64",
            json={"filename": "bad.pdf", "pdf_base64": TINY_PDF_B64},
        )

    assert resp.status_code == 500


# ── GET /jobs/{job_id} ────────────────────────────────────────────────────────

def test_get_job_returns_job_status():
    mock_store = MagicMock()
    mock_store.get_job.return_value = _SAMPLE_JOB

    with patch("src.api.get_store", return_value=mock_store):
        resp = client.get("/jobs/job-abc")

    assert resp.status_code == 200
    body = resp.json()
    assert body["job_id"] == "job-abc"
    assert body["status"] == "completed"
    assert body["chunks"] == 12


def test_get_job_not_found_returns_404():
    mock_store = MagicMock()
    mock_store.get_job.return_value = None

    with patch("src.api.get_store", return_value=mock_store):
        resp = client.get("/jobs/nonexistent")

    assert resp.status_code == 404


# ── GET /documents ────────────────────────────────────────────────────────────

def test_list_documents_returns_all_docs():
    mock_store = MagicMock()
    mock_store.list_documents.return_value = _SAMPLE_DOCS

    with patch("src.api.get_store", return_value=mock_store):
        resp = client.get("/documents")

    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 2
    assert body[0]["filename"] == "manual.pdf"
    assert body[1]["chunks"] == 8


def test_list_documents_empty_returns_empty_list():
    mock_store = MagicMock()
    mock_store.list_documents.return_value = []

    with patch("src.api.get_store", return_value=mock_store):
        resp = client.get("/documents")

    assert resp.status_code == 200
    assert resp.json() == []


# ── DELETE /documents/{filename} ──────────────────────────────────────────────

def test_delete_document_returns_deleted_count():
    mock_store = MagicMock()
    mock_store.delete_document.return_value = 45
    mock_store.get_storage_refs.return_value = []

    with (
        patch("src.api.get_store", return_value=mock_store),
        patch("src.api.settings") as mock_settings,
    ):
        mock_settings.ENABLE_SEAWEEDFS = False
        resp = client.delete("/documents/manual.pdf")

    assert resp.status_code == 200
    body = resp.json()
    assert body["filename"] == "manual.pdf"
    assert body["deleted_records"] == 45


def test_delete_document_store_error_returns_500():
    mock_store = MagicMock()
    mock_store.delete_document.side_effect = RuntimeError("DB error")
    mock_store.get_storage_refs.return_value = []

    with (
        patch("src.api.get_store", return_value=mock_store),
        patch("src.api.settings") as mock_settings,
    ):
        mock_settings.ENABLE_SEAWEEDFS = False
        resp = client.delete("/documents/missing.pdf")

    assert resp.status_code == 500
