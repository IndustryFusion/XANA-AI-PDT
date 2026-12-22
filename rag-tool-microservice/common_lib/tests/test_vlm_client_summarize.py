# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for VLMClient.summarize_document — ingestion-time doc summary."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

# Import at top level so 'common_lib.clients.vlm_client' is in sys.modules
# before any patch() call tries to resolve it.
import common_lib.clients.vlm_client as _vlm_mod  # noqa: F401
from common_lib.clients.vlm_client import VLMClient


def _mock_settings():
    s = MagicMock()
    s.resolve_vlm.return_value = MagicMock(
        provider="local",
        endpoint="http://vlm:8080/v1/chat/completions",
        model_name="test-model",
        api_key=None,
    )
    s.VLM_TEMPERATURE = 0.0
    s.VLM_REASONING_EFFORT = ""
    s.REQUEST_TIMEOUT_SECONDS = 30
    return s


def _vlm_response(text: str) -> MagicMock:
    resp = MagicMock()
    resp.raise_for_status = MagicMock()
    resp.json.return_value = {"choices": [{"message": {"content": text}}]}
    return resp


class TestSummarizeDocument:
    def test_returns_llm_content(self):
        s = _mock_settings()
        expected = "Laser cutter operating manual covering safety and maintenance procedures."
        with (
            patch("common_lib.clients.vlm_client.settings", s),
            patch("requests.post", return_value=_vlm_response(expected)) as mock_post,
        ):
            client = VLMClient()
            result = client.summarize_document("Operating instructions for laser cutter XYZ.")

        assert result == expected
        mock_post.assert_called_once()

    def test_sends_text_only_message(self):
        s = _mock_settings()
        captured = []
        with (
            patch("common_lib.clients.vlm_client.settings", s),
            patch("requests.post", side_effect=lambda url, **kwargs: (
                captured.append(kwargs.get("json", {})),
                _vlm_response("summary")
            )[1]),
        ):
            VLMClient().summarize_document("Some text")

        payload = captured[0]
        msg = payload["messages"][0]
        assert msg["role"] == "user"
        # content must be a plain string, not a list (no image_url)
        assert isinstance(msg["content"], str)
        assert "summarizing" in msg["content"].lower()

    def test_uses_max_tokens_128(self):
        s = _mock_settings()
        captured = []
        with (
            patch("common_lib.clients.vlm_client.settings", s),
            patch("requests.post", side_effect=lambda url, **kwargs: (
                captured.append(kwargs.get("json", {})),
                _vlm_response("summary")
            )[1]),
        ):
            VLMClient().summarize_document("text")

        assert captured[0]["max_tokens"] == 128

    def test_truncates_input_to_3000_chars(self):
        s = _mock_settings()
        long_text = "x" * 5000
        captured = []
        with (
            patch("common_lib.clients.vlm_client.settings", s),
            patch("requests.post", side_effect=lambda url, **kwargs: (
                captured.append(kwargs.get("json", {})),
                _vlm_response("ok")
            )[1]),
        ):
            VLMClient().summarize_document(long_text)

        content = captured[0]["messages"][0]["content"]
        # The full 5000-char text must not appear verbatim; only first 3000 embedded
        assert "x" * 5000 not in content
        assert "x" * 3000 in content

    def test_propagates_request_exception(self):
        import requests as _req
        s = _mock_settings()
        with (
            patch("common_lib.clients.vlm_client.settings", s),
            patch("requests.post", side_effect=_req.ConnectionError("refused")),
        ):
            with pytest.raises(_req.ConnectionError):
                VLMClient().summarize_document("text")
