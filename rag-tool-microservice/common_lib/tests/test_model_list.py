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

"""A model counts as available when its endpoint's OpenAI-compatible model list names it."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
import requests

from common_lib.clients.model_list import model_listed, models_url

OLLAMA = "http://ollama:11434/v1/embeddings"


def _listing(status=200, ids=()):
    resp = MagicMock(status_code=status, ok=200 <= status < 300)
    resp.json.return_value = {"object": "list", "data": [{"id": i} for i in ids]}
    return resp


def test_the_list_is_next_to_the_endpoint():
    assert models_url(OLLAMA) == "http://ollama:11434/v1/models"
    assert models_url("https://api.example/v1/chat/completions/") == "https://api.example/v1/models"
    assert models_url("http://ovms:8000/v3/chat/completions") == "http://ovms:8000/v3/models"
    assert models_url("http://tei:8080/rerank") == "http://tei:8080/models"


@pytest.mark.parametrize(
    "ids,model,expected",
    [(["bge-m3:latest", "gemma4:latest"], "bge-m3", True), (["gemma4:latest"], "bge-m3", False),
     (["Qwen/Qwen3-VL"], "Qwen/Qwen3-VL", True), (["gemma4:e4b"], "gemma4", False)],
)
def test_a_listed_model_is_available(ids, model, expected):
    with patch("requests.get", return_value=_listing(ids=ids)) as get:
        assert model_listed(OLLAMA, model, api_key="k") is expected
    assert get.call_args.args[0] == "http://ollama:11434/v1/models"
    assert get.call_args.kwargs["headers"] == {"Authorization": "Bearer k"}


def test_no_list_is_unknown_and_a_failure_is_unavailable():
    with patch("requests.get", return_value=_listing(status=404)):
        assert model_listed(OLLAMA, "bge-m3") is None
    with patch("requests.get", return_value=_listing(status=401)):
        assert model_listed(OLLAMA, "bge-m3") is False
    with patch("requests.get", side_effect=requests.ConnectionError("down")):
        assert model_listed(OLLAMA, "bge-m3") is False
    assert model_listed("", "bge-m3") is None
