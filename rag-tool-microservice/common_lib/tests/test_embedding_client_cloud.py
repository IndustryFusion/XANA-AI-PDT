# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0

"""Contract tests for the cloud (Qwen3-VL-Embedding-8B) provider."""

from unittest.mock import MagicMock, patch

from common_lib.clients.embedding_client import EmbeddingClient


def _client() -> EmbeddingClient:
    return EmbeddingClient(
        endpoint="https://openai.inference.de-txl.ionos.com/v1/embeddings",
        model_name="Qwen/Qwen3-VL-Embedding-8B",
        api_key="test-key",
        provider="cloud",
    )


def test_cloud_provider_supports_images():
    client = _client()
    assert client.supports_images is True


def test_cloud_embed_documents_uses_openai_shape():
    client = _client()
    fake_resp = MagicMock()
    fake_resp.raise_for_status.return_value = None
    fake_resp.json.return_value = {
        "data": [
            {"embedding": [0.1, 0.2], "index": 0},
            {"embedding": [0.3, 0.4], "index": 1},
        ],
        "usage": {"prompt_tokens": 2, "total_tokens": 2},
    }
    with patch("requests.post", return_value=fake_resp) as mock_post:
        out = client.embed_documents(["a", "b"])
        sent_payload = mock_post.call_args.kwargs["json"]

    assert out == [[0.1, 0.2], [0.3, 0.4]]
    assert sent_payload == {"model": "Qwen/Qwen3-VL-Embedding-8B", "input": ["a", "b"]}


def test_cloud_embed_query_returns_single_vector():
    client = _client()
    fake_resp = MagicMock()
    fake_resp.raise_for_status.return_value = None
    fake_resp.json.return_value = {"data": [{"embedding": [1.0, 2.0], "index": 0}]}
    with patch("requests.post", return_value=fake_resp):
        vec = client.embed_query("hello")
    assert vec == [1.0, 2.0]


def test_cloud_embed_image_base64_uses_messages_shape():
    client = _client()
    fake_resp = MagicMock()
    fake_resp.raise_for_status.return_value = None
    fake_resp.json.return_value = {"data": [{"embedding": [0.5, 0.6], "index": 0}]}
    with patch("requests.post", return_value=fake_resp) as mock_post:
        vec = client.embed_image_base64("deadbeef", mime="image/jpeg")
        sent_payload = mock_post.call_args.kwargs["json"]

    assert vec == [0.5, 0.6]
    assert sent_payload == {
        "model": "Qwen/Qwen3-VL-Embedding-8B",
        "messages": [
            {
                "role": "user",
                "content": [
                    {
                        "type": "image_url",
                        "image_url": {"url": "data:image/jpeg;base64,deadbeef"},
                    }
                ],
            }
        ],
        "encoding_format": "float",
    }


def test_cloud_embed_image_url_uses_messages_shape():
    client = _client()
    fake_resp = MagicMock()
    fake_resp.raise_for_status.return_value = None
    fake_resp.json.return_value = {"data": [{"embedding": [0.7, 0.8], "index": 0}]}
    with patch("requests.post", return_value=fake_resp) as mock_post:
        vec = client.embed_image_url("https://example.com/x.png")
        sent_payload = mock_post.call_args.kwargs["json"]

    assert vec == [0.7, 0.8]
    assert sent_payload["messages"][0]["content"][0]["image_url"]["url"] == (
        "https://example.com/x.png"
    )


def test_local_provider_still_supports_images():
    client = EmbeddingClient(
        endpoint="https://self-hosted/embeddings",
        model_name="qwen3-vl-embedding",
        provider="local",
    )
    assert client.supports_images is True
