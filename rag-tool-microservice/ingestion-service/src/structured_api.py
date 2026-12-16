# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0

"""Structured ingestion REST router (RECOMMENDED DEFAULT for image/table-heavy documents).

Mounted under ``/structured/*`` alongside the default ingestion endpoints.
Targets its own pgvector collection (``settings.STRUCTURED_INDEX_NAME``) and
accepts PDF, DOCX and Markdown.

Self-contained: deleting this module, the ``ingestion/structured_*`` modules
and the single ``include_router`` line in :mod:`src.api` fully removes the
feature without affecting the default pipeline.
"""

from __future__ import annotations

from typing import Any, Dict, List

from fastapi import APIRouter, BackgroundTasks, HTTPException
from pydantic import BaseModel, Field

from common_lib.api_utils import internal_error
from common_lib.clients.seaweedfs_client import SeaweedFSClient
from common_lib.logger import get_logger
from common_lib.settings import settings
from common_lib.store.pgvector_store import PgVectorStore

from .api_helpers import client_error, delete_with_blobs
from .ingestion.structured_pipeline import StructuredIngestionPipeline, _duplicate_response
from .ingestion.uploads import resolve_ingest_path

logger = get_logger("ingestion.structured-api")

router = APIRouter(prefix="/structured", tags=["Structured (experimental)"])

_ingestion: StructuredIngestionPipeline | None = None
_store: PgVectorStore | None = None
_storage: SeaweedFSClient | None = None


def get_ingestion() -> StructuredIngestionPipeline:
    global _ingestion
    if _ingestion is None:
        _ingestion = StructuredIngestionPipeline()
    return _ingestion


def get_store() -> PgVectorStore:
    global _store
    if _store is None:
        _store = PgVectorStore(collection_name=settings.STRUCTURED_INDEX_NAME)
    return _store


def get_storage() -> SeaweedFSClient:
    global _storage
    if _storage is None:
        _storage = SeaweedFSClient()
    return _storage


# --------------------------------------------------------------------------- #
# Schemas
# --------------------------------------------------------------------------- #
class StructuredIngestPathRequest(BaseModel):
    file_path: str = Field(
        ..., description="Server-visible path to a PDF, DOCX or Markdown file."
    )


class StructuredIngestBase64Request(BaseModel):
    filename: str = Field(
        ..., max_length=255, description="Original file name (extension selects the parser)."
    )
    file_base64: str = Field(..., description="Base64-encoded file bytes.")


# --------------------------------------------------------------------------- #
# Ingestion
# --------------------------------------------------------------------------- #
def _respond(summary: Dict[str, Any]) -> Dict[str, Any]:
    """Turn an ``in_progress`` duplicate result into a 409 Conflict; pass
    through everything else (``ingested`` / ``already_ingested``) as-is."""
    if summary.get("status") == "in_progress":
        raise HTTPException(status_code=409, detail=summary)
    return summary


@router.post("/ingest/path", summary="Ingest a PDF/DOCX/MD by path (structured)")
def ingest_path(req: StructuredIngestPathRequest) -> Dict[str, Any]:
    try:
        return _respond(get_ingestion().ingest_path(resolve_ingest_path(req.file_path)))
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise client_error(exc) or internal_error(logger, "Structured ingestion (path) failed", exc)


@router.post("/ingest/base64", summary="Ingest a base64 PDF/DOCX/MD (structured)", status_code=202)
def ingest_base64(req: StructuredIngestBase64Request, background_tasks: BackgroundTasks) -> Dict[str, Any]:
    try:
        result = get_ingestion().begin_ingest_base64(req.filename, req.file_base64)
    except Exception as exc:  # noqa: BLE001
        raise client_error(exc) or internal_error(
            logger, "Structured ingestion (base64) setup failed", exc
        )

    if not result["claimed"]:
        return _respond({"job_id": result["job_id"], **_duplicate_response(result, req.filename)})

    background_tasks.add_task(
        get_ingestion().run_ingestion, result["doc_path"], result["job_id"]
    )
    return {"job_id": result["job_id"], "filename": req.filename, "status": "queued"}


# --------------------------------------------------------------------------- #
# Job status
# --------------------------------------------------------------------------- #
@router.get("/jobs/{job_id}", summary="Poll ingestion job status")
def get_job(job_id: str) -> Dict[str, Any]:
    job = get_store().get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found")
    return job


# --------------------------------------------------------------------------- #
# Management
# --------------------------------------------------------------------------- #
@router.get("/documents", summary="List structured-ingested documents")
def list_documents() -> List[Dict[str, Any]]:
    try:
        return get_store().list_documents()
    except Exception as exc:  # noqa: BLE001
        raise internal_error(logger, "Listing structured documents failed", exc)


class UpdateDocumentRequest(BaseModel):
    description: str = Field(..., max_length=4000)


@router.patch("/documents/{filename}", summary="Update description for a structured document")
def update_document(filename: str, body: UpdateDocumentRequest) -> Dict[str, Any]:
    try:
        updated = get_store().update_document_description(filename, body.description)
    except Exception as exc:  # noqa: BLE001
        raise internal_error(logger, "Updating document description failed", exc)
    if not updated:
        raise HTTPException(status_code=404, detail=f"Document '{filename}' not found")
    return {"filename": filename, "description": body.description}


@router.delete("/documents/{filename}", summary="Delete a structured document")
def delete_document(filename: str) -> Dict[str, Any]:
    try:
        deleted = delete_with_blobs(get_store(), get_storage, filename)
    except Exception as exc:  # noqa: BLE001
        raise internal_error(logger, "Deleting structured document failed", exc)
    return {"filename": filename, "deleted_records": deleted}
