# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0

"""Contract tests for the local (Ollama-compatible) embedding provider.

The local provider uses a different request shape than the cloud provider:
  text:   {model, input: {type, text}, encoding_format}
  image:  {model, input: {type, image_base64}, encoding_format}

These tests verify that the correct payload is sent and results are parsed
correctly, without calling a real embedding server.
"""

from unittest.mock import MagicMock, patch

from common_lib.clients.embedding_client import EmbeddingClient


def _local_client() -> EmbeddingClient:
    return EmbeddingClient(
        endpoint="http://localhost:11434/embeddings",
        model_name="bge-m3",
        provider="local",
    )


def _fake_resp(vectors: list[list[float]]) -> MagicMock:
    """Return a mock response in the LOCAL provider shape: {embedding: [[...], ...]}."""
    resp = MagicMock()
    resp.raise_for_status.return_value = None
    # Local provider returns a single vector or list-of-vectors under "embedding"
    resp.json.return_value = {"embedding": vectors}
    resp.status_code = 200
    resp.text = ""
    return resp


# ── embed_documents ───────────────────────────────────────────────────────────

def test_local_embed_documents_uses_correct_payload_shape():
    client = _local_client()
    with patch("requests.post", return_value=_fake_resp([[0.1, 0.2], [0.3, 0.4]])) as mock_post:
        out = client.embed_documents(["bearing vibration", "cooling fan interval"])

    assert out == [[0.1, 0.2], [0.3, 0.4]]
    payload = mock_post.call_args.kwargs["json"]
    assert payload["model"] == "bge-m3"
    assert payload["input"] == {"type": "text", "text": ["bearing vibration", "cooling fan interval"]}
    assert payload["encoding_format"] == "float"


def test_local_embed_documents_empty_input_returns_empty():
    client = _local_client()
    with patch("requests.post") as mock_post:
        out = client.embed_documents([])
    assert out == []
    mock_post.assert_not_called()


def test_local_embed_documents_filters_whitespace_only_texts():
    """Whitespace-only chunks cause NaN embeddings in Ollama — must be skipped."""
    client = _local_client()
    with patch("requests.post", return_value=_fake_resp([[0.5, 0.6]])) as mock_post:
        out = client.embed_documents(["  ", "real content"])

    # The whitespace chunk gets a [] sentinel; real content gets its vector.
    assert out[0] == []
    assert out[1] == [0.5, 0.6]
    # Only one text was actually sent to the embedding server.
    sent = mock_post.call_args.kwargs["json"]["input"]["text"]
    assert sent == ["real content"]


def test_local_embed_documents_500_fallback_embeds_one_by_one():
    """A batch 500 triggers per-chunk fallback (Ollama NaN guard)."""
    import requests as req_lib

    client = _local_client()
    batch_resp = MagicMock()
    batch_resp.raise_for_status.side_effect = req_lib.HTTPError(response=MagicMock(status_code=500, text="NaN"))
    ok_resp = _fake_resp([[0.7, 0.8]])

    with patch("requests.post", side_effect=[batch_resp, ok_resp]):
        out = client.embed_documents(["bearing vibration"])

    assert out == [[0.7, 0.8]]


# ── embed_query ───────────────────────────────────────────────────────────────

def test_local_embed_query_uses_correct_payload_shape():
    client = _local_client()
    with patch("requests.post", return_value=_fake_resp([[1.0, 2.0]])) as mock_post:
        vec = client.embed_query("vibration threshold")

    assert vec == [1.0, 2.0]
    payload = mock_post.call_args.kwargs["json"]
    assert payload["input"] == {"type": "text", "text": "vibration threshold"}
    assert payload["encoding_format"] == "float"


# ── embed_image_base64 ────────────────────────────────────────────────────────

def test_local_embed_image_base64_uses_correct_payload_shape():
    client = _local_client()
    with patch("requests.post", return_value=_fake_resp([[0.3, 0.4]])) as mock_post:
        vec = client.embed_image_base64("deadbeef", mime="image/jpeg")

    assert vec == [0.3, 0.4]
    payload = mock_post.call_args.kwargs["json"]
    assert payload["input"] == {"type": "image_base64", "image_base64": "deadbeef"}
    # Local provider must NOT use the cloud messages[] shape
    assert "messages" not in payload


def test_local_embed_image_url_uses_correct_payload_shape():
    client = _local_client()
    with patch("requests.post", return_value=_fake_resp([[0.5, 0.6]])) as mock_post:
        vec = client.embed_image_url("https://example.com/diagram.png")

    assert vec == [0.5, 0.6]
    payload = mock_post.call_args.kwargs["json"]
    assert payload["input"]["type"] == "image_url"
    assert payload["input"]["image_url"] == "https://example.com/diagram.png"
    assert "messages" not in payload


# ── supports_images flag ──────────────────────────────────────────────────────

def test_local_provider_supports_images():
    client = _local_client()
    assert client.supports_images is True
