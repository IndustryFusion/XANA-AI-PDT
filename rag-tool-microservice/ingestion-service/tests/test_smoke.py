# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0

"""Import / wiring smoke tests for the ingestion-service (no external
services required)."""

from src.api import app


def test_app_has_expected_routes():
    paths = {getattr(r, "path", None) for r in app.routes}
    for expected in ("/health", "/ingest/path", "/documents"):
        assert expected in paths


def test_app_has_no_retrieval_routes():
    paths = {getattr(r, "path", None) for r in app.routes}
    assert "/retrieve" not in paths
    assert "/answer" not in paths
