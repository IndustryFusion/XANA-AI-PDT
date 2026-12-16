# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0

"""Entrypoint for the MCP proxy container."""

from __future__ import annotations

import logging
from typing import Any, Dict

from starlette.middleware import Middleware
from starlette.responses import JSONResponse

from .server import get_mcp
from .settings import settings

logger = logging.getLogger("rag-mcp")


class _BodyTooLarge(Exception):
    pass


class BodySizeLimitMiddleware:
    """Reject requests above ``max_bytes`` with 413 before they are buffered,
    whether or not Content-Length is honest."""

    def __init__(self, app: Any, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        too_large = JSONResponse({"detail": "Request body too large"}, status_code=413)
        length = dict(scope["headers"]).get(b"content-length", b"")
        if length.isdigit() and int(length) > self.max_bytes:
            await too_large(scope, receive, send)
            return

        received = 0

        async def limited_receive() -> Dict[str, Any]:
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > self.max_bytes:
                raise _BodyTooLarge
            return message

        try:
            await self.app(scope, limited_receive, send)
        except _BodyTooLarge:
            await too_large(scope, receive, send)


def main() -> None:
    server = get_mcp()
    logger.info(
        "Starting RAG MCP proxy on http://%s:%d%s -> ingestion=%s retrieval=%s",
        settings.MCP_HOST,
        settings.MCP_PORT,
        settings.MCP_PATH,
        settings.INGESTION_SERVICE_URL,
        settings.RETRIEVAL_SERVICE_URL,
    )
    server.run(
        transport="streamable-http",
        host=settings.MCP_HOST,
        port=settings.MCP_PORT,
        path=settings.MCP_PATH,
        stateless_http=settings.STATELESS_HTTP,
        log_level=settings.LOG_LEVEL.lower(),
        middleware=[
            Middleware(BodySizeLimitMiddleware, max_bytes=settings.MCP_MAX_REQUEST_BYTES)
        ],
    )


if __name__ == "__main__":
    main()
