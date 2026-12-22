# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0

"""Regression tests for the security-review fixes in the ingestion-service:
default-pipeline image ingestion, API-key auth, path allow-list, base64 /
filename validation, private temp uploads, delete ordering and error hygiene.

All external dependencies (pgvector, embedding/VLM servers, SeaweedFS) are
mocked.
"""

from __future__ import annotations

import base64
import zipfile
from unittest.mock import MagicMock, call, patch

import pytest
from fastapi.testclient import TestClient

from common_lib.settings import settings
from src.api import app
from src.ingestion.pdf_parser import ImageBlock, ParsedDocument, TextBlock
from src.ingestion.pipeline import IngestionPipeline
from src.ingestion.uploads import (
    IngestInputError,
    PathNotAllowedError,
    check_zip_contents,
    decode_base64,
    public_error,
    remove_temp_upload,
    resolve_ingest_path,
    sanitize_filename,
    write_temp_upload,
)

client = TestClient(app)

PDF_B64 = base64.b64encode(b"%PDF-1.4 fixture").decode()


def _pipeline(store: MagicMock | None = None) -> IngestionPipeline:
    embedding = MagicMock()
    embedding.supports_images = True
    embedding.embed_image_base64.return_value = [0.1, 0.2]
    return IngestionPipeline(
        store=store or MagicMock(),
        embedding_client=embedding,
        vlm_client=MagicMock(),
        storage_client=None,
    )


# ── P0: default pipeline image ingestion ─────────────────────────────────────


def test_ingest_parsed_with_images_does_not_crash_and_reports_progress():
    store = MagicMock()
    store.add_text_documents.return_value = ["t1"]
    store.add_image_records.return_value = ["i1", "i2"]
    pipeline = _pipeline(store)
    parsed = ParsedDocument(
        filename="manual.pdf",
        num_pages=1,
        text_blocks=[TextBlock(page=1, text="Nozzle replacement procedure.")],
        image_blocks=[
            ImageBlock(page=1, image_base64="aW1n", kind="figure"),
            ImageBlock(page=1, image_base64="aW1nMg==", kind="figure"),
        ],
    )

    with patch("src.ingestion.pipeline.settings") as s:
        s.ENABLE_VLM_CAPTIONING = False
        summary = pipeline._ingest_parsed(parsed, content_hash="h", progress_total=3)

    assert summary["text_chunks_ingested"] == 1
    assert summary["image_records_ingested"] == 2
    image_progress = [
        c.args[1]["done"] for c in store.update_progress.call_args_list
    ]
    assert image_progress[-2:] == [2, 3]


# ── auth ──────────────────────────────────────────────────────────────────────


@pytest.fixture
def api_key(monkeypatch):
    monkeypatch.setattr(settings, "AUTH_DISABLED", False)
    monkeypatch.setattr(settings, "API_KEY", "k3y")
    monkeypatch.setattr(settings, "API_READ_KEY", "r3ad")
    return "k3y"


def test_requests_without_api_key_are_rejected(api_key):
    assert client.get("/documents").status_code == 401
    assert client.get("/documents", headers={"X-API-Key": "wrong"}).status_code == 401


def test_requests_with_api_key_are_accepted(api_key):
    with patch("src.api.get_store") as get_store:
        get_store.return_value.list_documents.return_value = []
        assert client.get("/documents", headers={"X-API-Key": api_key}).status_code == 200
        assert (
            client.get("/documents", headers={"Authorization": f"Bearer {api_key}"}).status_code
            == 200
        )


def test_structured_routes_require_api_key(api_key):
    assert client.get("/structured/documents").status_code == 401


def test_health_is_public(api_key):
    with patch("src.api.PgVectorStore"):
        assert client.get("/health").status_code == 200


def test_read_key_can_read_but_not_change_data(api_key):
    read = {"X-API-Key": "r3ad"}
    with patch("src.api.get_store") as get_store:
        get_store.return_value.list_documents.return_value = []
        assert client.get("/documents", headers=read).status_code == 200
    assert client.delete("/documents/m.pdf", headers=read).status_code == 403
    assert client.post("/ingest/path", json={"pdf_path": "a.pdf"}, headers=read).status_code == 403


def test_fails_closed_without_configured_key(monkeypatch):
    monkeypatch.setattr(settings, "AUTH_DISABLED", False)
    monkeypatch.setattr(settings, "API_KEY", None)
    monkeypatch.setattr(settings, "API_READ_KEY", None)
    assert client.get("/documents").status_code == 401
    assert client.get("/documents", headers={"X-API-Key": ""}).status_code == 401


def test_api_docs_are_off_by_default():
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 404


def test_open_only_when_auth_explicitly_disabled(monkeypatch):
    monkeypatch.setattr(settings, "AUTH_DISABLED", True)
    monkeypatch.setattr(settings, "API_KEY", None)
    with patch("src.api.get_store") as get_store:
        get_store.return_value.list_documents.return_value = []
        assert client.get("/documents").status_code == 200


# ── path allow-list ───────────────────────────────────────────────────────────


@pytest.fixture
def allowed_dir(tmp_path, monkeypatch):
    base = tmp_path / "ingest"
    base.mkdir()
    monkeypatch.setattr(settings, "INGEST_ALLOWED_DIR", str(base))
    return base


def test_path_ingestion_disabled_by_default(monkeypatch):
    monkeypatch.setattr(settings, "INGEST_ALLOWED_DIR", "")
    with pytest.raises(PathNotAllowedError):
        resolve_ingest_path("/etc/passwd")
    resp = client.post("/ingest/path", json={"pdf_path": "/etc/passwd"})
    assert resp.status_code == 403
    resp = client.post("/structured/ingest/path", json={"file_path": "/etc/passwd"})
    assert resp.status_code == 403


def test_resolve_ingest_path_rejects_escapes(allowed_dir, tmp_path):
    (allowed_dir / "ok.pdf").write_bytes(b"x")
    secret = tmp_path / "secret.pdf"
    secret.write_bytes(b"x")
    (allowed_dir / "link.pdf").symlink_to(secret)

    assert resolve_ingest_path("ok.pdf") == (allowed_dir / "ok.pdf").resolve()
    assert resolve_ingest_path(allowed_dir / "ok.pdf") == (allowed_dir / "ok.pdf").resolve()
    for bad in ("/etc/passwd", "../secret.pdf", str(allowed_dir / ".." / "secret.pdf"), "link.pdf"):
        with pytest.raises(PathNotAllowedError):
            resolve_ingest_path(bad)


def test_path_endpoint_outside_allowed_dir_is_403(allowed_dir):
    with patch("src.api.get_ingestion") as get_ingestion:
        resp = client.post("/ingest/path", json={"pdf_path": "/etc/passwd"})
    assert resp.status_code == 403
    get_ingestion.return_value.ingest_pdf_path.assert_not_called()


def test_paths_endpoint_reports_disallowed_paths_per_file(allowed_dir):
    pipeline = _pipeline()
    with patch.object(pipeline, "ingest_pdf_path") as ingest_one:
        result = pipeline.ingest_pdf_paths(["/etc/passwd"])
    ingest_one.assert_not_called()
    assert result["failed"] == 1
    assert "outside the allowed" in result["results"][0]["error"]


def test_folder_ingestion_skips_symlinks_escaping_allowed_dir(allowed_dir, tmp_path):
    (allowed_dir / "a.pdf").write_bytes(b"x")
    outside = tmp_path / "outside.pdf"
    outside.write_bytes(b"x")
    (allowed_dir / "evil.pdf").symlink_to(outside)

    pipeline = _pipeline()
    with patch.object(pipeline, "ingest_pdf_path", return_value={"status": "ingested"}) as ingest_one:
        result = pipeline.ingest_pdf_folder(str(allowed_dir))
    ingest_one.assert_called_once_with((allowed_dir / "a.pdf").resolve())
    assert result["total"] == 1


# ── input validation ──────────────────────────────────────────────────────────


@pytest.mark.parametrize("bad", ["not-base64!!!", "abc"])
def test_decode_base64_rejects_malformed_input(bad):
    with pytest.raises(IngestInputError):
        decode_base64(bad)


def test_decode_base64_tolerates_line_wrapping():
    assert decode_base64("aGVs\nbG8=") == b"hello"


@pytest.mark.parametrize("route,field", [
    ("/ingest/base64", "pdf_base64"),
    ("/structured/ingest/base64", "file_base64"),
])
def test_malformed_base64_returns_422(route, field):
    resp = client.post(route, json={"filename": "m.pdf", field: "not-base64!!!"})
    assert resp.status_code == 422
    assert resp.json()["detail"] == "Invalid base64 payload"


def test_sanitize_filename_strips_control_chars_and_dirs():
    assert sanitize_filename("../../x/evil\nINFO forged.pdf") == "evilINFO forged.pdf"
    with pytest.raises(IngestInputError):
        sanitize_filename("\n")


def test_temp_uploads_with_same_name_do_not_collide(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "LOCAL_STORE_PREFIX", str(tmp_path / "store"))
    a = write_temp_upload("same.pdf", b"A")
    b = write_temp_upload("same.pdf", b"B")
    assert a != b and a.name == b.name == "same.pdf"
    assert a.read_bytes() == b"A" and b.read_bytes() == b"B"
    assert (a.parent.stat().st_mode & 0o777) == 0o700
    remove_temp_upload(a)
    assert not a.parent.exists() and b.exists()


# ── duplicates / delete / errors ──────────────────────────────────────────────


def test_structured_duplicate_uses_duplicate_response():
    with patch("src.structured_api.get_ingestion") as get_ingestion:
        get_ingestion.return_value.begin_ingest_base64.return_value = {
            "claimed": False, "job_id": "h", "status": "processing", "filename": "m.pdf",
        }
        resp = client.post(
            "/structured/ingest/base64", json={"filename": "m.pdf", "file_base64": PDF_B64}
        )
    assert resp.status_code == 409
    assert resp.json()["detail"]["status"] == "in_progress"


def test_delete_removes_db_rows_before_blobs_and_tolerates_blob_failure():
    order = MagicMock()
    store = order.store
    store.get_storage_refs.return_value = ["/rag/abc.pdf"]
    store.delete_document.return_value = 4
    store.storage_ref_in_use.return_value = False
    storage = order.storage
    storage.delete.side_effect = RuntimeError("filer down")

    with (
        patch("src.api.get_store", return_value=store),
        patch("src.api.get_storage", return_value=storage),
        patch.object(settings, "ENABLE_SEAWEEDFS", True),
    ):
        resp = client.delete("/documents/m.pdf")

    assert resp.status_code == 200
    assert resp.json()["deleted_records"] == 4
    assert order.mock_calls.index(call.store.delete_document("m.pdf")) < order.mock_calls.index(
        call.storage.delete("/rag/abc.pdf")
    )


def test_delete_keeps_a_blob_that_another_collection_still_records():
    store = MagicMock()
    store.get_storage_refs.return_value = ["/rag/shared.pdf", "/rag/own.pdf"]
    store.delete_document.return_value = 2
    store.storage_ref_in_use.side_effect = lambda ref: ref == "/rag/shared.pdf"
    storage = MagicMock()

    with (
        patch("src.structured_api.get_store", return_value=store),
        patch("src.structured_api.get_storage", return_value=storage),
        patch.object(settings, "ENABLE_SEAWEEDFS", True),
    ):
        resp = client.delete("/structured/documents/m.pdf?realm=plant-a")

    assert resp.status_code == 200
    storage.delete.assert_called_once_with("/rag/own.pdf")


def test_500_does_not_leak_exception_text():
    with patch("src.api.get_store") as get_store:
        get_store.return_value.list_documents.side_effect = RuntimeError(
            "password authentication failed for user rag at /secret/path"
        )
        resp = client.get("/documents")
    assert resp.status_code == 500
    body = resp.text
    assert "password" not in body and "/secret/path" not in body
    assert resp.json()["detail"]["error_id"]



def test_paths_endpoint_does_not_leak_exception_text(allowed_dir):
    (allowed_dir / "a.pdf").write_bytes(b"x")
    pipeline = _pipeline()
    with patch.object(
        pipeline, "ingest_pdf_path", side_effect=RuntimeError("password=hunter2 at /secret/path")
    ):
        result = pipeline.ingest_pdf_paths(["a.pdf"])
    assert result["failed"] == 1
    assert result["results"][0]["error"] == "Ingestion failed (see service log)"


def test_failed_job_stores_only_a_client_safe_error(tmp_path):
    store = MagicMock()
    pipeline = _pipeline(store)
    doc = tmp_path / "upload" / "m.pdf"
    doc.parent.mkdir()
    doc.write_bytes(b"x")
    with patch("src.ingestion.pipeline.parse_pdf", side_effect=RuntimeError("/secret/path password=x")):
        pipeline.run_ingestion(doc, "hash")
    store.fail_ingestion.assert_called_once_with("hash", "Ingestion failed (see service log)")


def test_public_error_only_passes_through_our_own_messages():
    assert public_error(IngestInputError("Invalid base64 payload")) == "Invalid base64 payload"
    assert "/secret" not in public_error(FileNotFoundError("/secret/a.pdf"))
    assert "/secret" not in public_error(ValueError("/secret/a.pdf"))


def test_folder_endpoint_rejects_bad_pattern_without_detail(allowed_dir):
    resp = client.post(
        "/ingest/folder", json={"folder_path": str(allowed_dir), "pattern": "/etc/*"}
    )
    assert resp.status_code == 422
    assert resp.json()["detail"] == "Invalid glob pattern"


# ── resource limits ───────────────────────────────────────────────────────────


def test_oversized_decoded_upload_is_rejected(monkeypatch):
    monkeypatch.setattr(settings, "MAX_UPLOAD_BYTES", 4)
    with pytest.raises(IngestInputError):
        decode_base64(base64.b64encode(b"12345").decode())


def test_oversized_path_ingest_is_rejected_before_reading(allowed_dir, monkeypatch):
    (allowed_dir / "big.pdf").write_bytes(b"12345")
    monkeypatch.setattr(settings, "MAX_UPLOAD_BYTES", 4)
    resp = client.post("/ingest/path", json={"pdf_path": "big.pdf"})
    assert resp.status_code == 422


def test_request_body_limit_applies_with_and_without_content_length():
    from src.api import BodySizeLimitMiddleware

    limited = next(m for m in app.user_middleware if m.cls is BodySizeLimitMiddleware)
    too_big = limited.kwargs["max_bytes"] + 1

    def chunks():
        yield b"x" * too_big

    assert client.post("/ingest/base64", content=b"x" * too_big).status_code == 413
    assert client.post("/ingest/base64", content=chunks()).status_code == 413


def test_zip_bomb_is_rejected(tmp_path, monkeypatch):
    doc = tmp_path / "bomb.docx"
    with zipfile.ZipFile(doc, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", b"0" * 4096)
    monkeypatch.setattr(settings, "MAX_UNPACKED_BYTES", 1024)
    with pytest.raises(IngestInputError):
        check_zip_contents(doc)


def test_page_limit_is_enforced(monkeypatch):
    from src.ingestion import pdf_parser

    monkeypatch.setattr(settings, "MAX_DOCUMENT_PAGES", 1)
    fake_doc = MagicMock()
    fake_doc.__len__.return_value = 2
    with patch.object(pdf_parser.pdfium, "PdfDocument", return_value=fake_doc):
        with pytest.raises(IngestInputError):
            pdf_parser.parse_pdf("m.pdf")


def test_rate_limit_returns_429(monkeypatch):
    from common_lib import api_utils

    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 1)
    monkeypatch.setattr(api_utils, "_rate_limit_window", api_utils._RateLimitWindow())
    request = MagicMock(method="POST")
    api_utils.rate_limit(request)
    with pytest.raises(Exception) as excinfo:
        api_utils.rate_limit(request)
    assert excinfo.value.status_code == 429
    api_utils.rate_limit(MagicMock(method="GET"))  # reads are not limited
