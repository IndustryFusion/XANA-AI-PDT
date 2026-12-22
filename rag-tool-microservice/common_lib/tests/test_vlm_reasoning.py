#
# Copyright (c) 2026 IndustryFusion Foundation
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#   http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#

"""A reasoning model answers in text: the reasoning effort is sent when set, and an empty answer is logged."""

from __future__ import annotations

import logging
from unittest.mock import MagicMock, patch

from common_lib.clients.vlm_client import VLMClient


def _settings(effort: str) -> MagicMock:
    s = MagicMock()
    s.resolve_vlm.return_value = MagicMock(provider="cloud", endpoint="http://ollama:11434/v1/chat/completions", model_name="gemma4", api_key=None)
    s.VLM_TEMPERATURE = 0.1
    s.REQUEST_TIMEOUT_SECONDS = 30
    s.VLM_REASONING_EFFORT = effort
    return s


def _answer(content: str, finish: str = "stop") -> MagicMock:
    resp = MagicMock()
    resp.json.return_value = {"choices": [{"message": {"content": content}, "finish_reason": finish}]}
    return resp


def test_the_reasoning_effort_is_sent_when_set():
    with patch("common_lib.clients.vlm_client.settings", _settings("none")), patch("requests.post", return_value=_answer("A Quooker CUBE.")) as post:
        assert VLMClient().summarize_document("Quooker CUBE") == "A Quooker CUBE."
    assert post.call_args.kwargs["json"]["reasoning_effort"] == "none"


def test_nothing_is_sent_without_it():
    with patch("common_lib.clients.vlm_client.settings", _settings("")), patch("requests.post", return_value=_answer("x")) as post:
        VLMClient().summarize_document("x")
    assert "reasoning_effort" not in post.call_args.kwargs["json"]


def test_an_empty_answer_cut_by_the_token_limit_is_logged_with_the_way_out(caplog):
    with patch("common_lib.clients.vlm_client.settings", _settings("")), patch("requests.post", return_value=_answer("", "length")):
        with caplog.at_level(logging.WARNING):
            assert VLMClient().summarize_document("x") == ""
    assert "empty text (finish_reason=length)" in caplog.text and "VLM_REASONING_EFFORT" in caplog.text


def test_a_null_content_is_an_empty_answer():
    with patch("common_lib.clients.vlm_client.settings", _settings("none")), patch("requests.post", return_value=_answer(None)):
        assert VLMClient().summarize_document("x") == ""
