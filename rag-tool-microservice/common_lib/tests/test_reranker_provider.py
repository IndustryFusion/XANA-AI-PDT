# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0

"""Tests for reranker provider resolution (local vs. cloud)."""

from common_lib.clients.reranker_client import RerankerClient
from common_lib.settings import Settings


def test_resolve_reranker_defaults_to_local():
    s = Settings(
        RERANKER_ENDPOINT="http://local-reranker/rerank",
        RERANKER_MODEL_NAME="local-model",
        RERANKER_API_KEY="local-key",
    )
    resolved = s.resolve_reranker()
    assert resolved.provider == "local"
    assert resolved.endpoint == "http://local-reranker/rerank"
    assert resolved.model_name == "local-model"
    assert resolved.api_key == "local-key"


def test_resolve_reranker_cloud_uses_cloud_block():
    s = Settings(
        RERANKER_PROVIDER="cloud",
        RERANKER_ENDPOINT="http://local-reranker/rerank",
        CLOUD_RERANKER_ENDPOINT="https://cloud-host/rerank",
        CLOUD_RERANKER_MODEL_NAME="cloud-model",
        CLOUD_RERANKER_API_KEY="cloud-key",
    )
    resolved = s.resolve_reranker()
    assert resolved.provider == "cloud"
    assert resolved.endpoint == "https://cloud-host/rerank"
    assert resolved.model_name == "cloud-model"
    assert resolved.api_key == "cloud-key"


def test_reranker_client_uses_resolved_provider_by_default():
    client = RerankerClient()
    assert client.provider == "local"


def test_reranker_client_explicit_provider_override():
    client = RerankerClient(
        endpoint="https://cloud-host/rerank",
        model_name="cloud-model",
        api_key="cloud-key",
        provider="cloud",
    )
    assert client.provider == "cloud"
    assert client.endpoint == "https://cloud-host/rerank"
