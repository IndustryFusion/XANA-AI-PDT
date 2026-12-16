# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0

"""Structured retrieval REST router (RECOMMENDED DEFAULT for image/table-heavy documents).

Mounted under ``/structured/*`` alongside the default retrieval endpoints.
Reads from the structured pgvector collection
(``settings.STRUCTURED_INDEX_NAME``) written by the ingestion-service's
structured pipeline.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter
from pydantic import BaseModel, Field

from common_lib.api_utils import internal_error
from common_lib.logger import get_logger
from common_lib.settings import settings

from .retrieval.structured_pipeline import StructuredRetrievalPipeline

logger = get_logger("retrieval.structured-api")

router = APIRouter(prefix="/structured", tags=["Structured (experimental)"])

_retrieval: StructuredRetrievalPipeline | None = None


def get_retrieval() -> StructuredRetrievalPipeline:
    global _retrieval
    if _retrieval is None:
        _retrieval = StructuredRetrievalPipeline()
    return _retrieval


# --------------------------------------------------------------------------- #
# Schemas
# --------------------------------------------------------------------------- #
class StructuredRetrieveRequest(BaseModel):
    query: str = Field(..., max_length=settings.RETRIEVAL_MAX_QUERY_CHARS)
    top_k: Optional[int] = Field(None, ge=1, le=settings.RETRIEVAL_MAX_TOP_K)
    top_n: Optional[int] = Field(None, ge=1, le=settings.RETRIEVAL_MAX_TOP_K)
    filename: Optional[str] = Field(
        None, max_length=255, description="Restrict search to a single ingested document."
    )
    filenames: Optional[List[str]] = Field(
        None,
        max_length=1000,
        description="Restrict search to these documents (OR). Overrides filename.",
    )
    include_images: bool = Field(
        False, description="Include image_base64 in results (diagnostic/UI use only)."
    )


class StructuredAnswerResponse(BaseModel):
    answer: str
    sources: List[Dict[str, Any]]


def _build_where(req: StructuredRetrieveRequest) -> Optional[Dict]:
    if req.filenames:
        return {"filename": {"$in": req.filenames}}
    if req.filename:
        return {"filename": {"$eq": req.filename}}
    return None


# --------------------------------------------------------------------------- #
# Retrieval
# --------------------------------------------------------------------------- #
@router.post("/retrieve", summary="Retrieve reranked hits (structured)")
def retrieve(req: StructuredRetrieveRequest) -> List[Dict[str, Any]]:
    where = _build_where(req)
    try:
        results = get_retrieval().retrieve(
            req.query, top_k=req.top_k, top_n=req.top_n, where=where
        )
    except Exception as exc:  # noqa: BLE001
        raise internal_error(logger, "Structured retrieval failed", exc)
    if req.include_images:
        return results
    return [{k: v for k, v in r.items() if k != "image_base64"} for r in results]


@router.post(
    "/answer",
    summary="Full RAG answer (structured)",
    response_model=StructuredAnswerResponse,
)
def answer(req: StructuredRetrieveRequest) -> Dict[str, Any]:
    where = _build_where(req)
    try:
        return get_retrieval().answer(
            req.query, top_k=req.top_k, top_n=req.top_n, where=where
        )
    except Exception as exc:  # noqa: BLE001
        raise internal_error(logger, "Structured answer failed", exc)
