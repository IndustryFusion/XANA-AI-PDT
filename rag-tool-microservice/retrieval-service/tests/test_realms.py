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

"""A search with a realm searches only that realm's collection."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from common_lib.settings import settings
from src import structured_api
from src.api import app

client = TestClient(app)


@pytest.mark.parametrize("path", ["/structured/retrieve", "/structured/answer"])
def test_the_realm_selects_the_pipeline(path):
    pipeline = MagicMock()
    pipeline.retrieve.return_value = []
    pipeline.answer.return_value = {"answer": "none", "sources": []}
    with patch.object(structured_api, "get_retrieval", return_value=pipeline) as get_retrieval:
        assert client.post(path, json={"query": "q", "realm": "plant-a"}).status_code == 200
        assert client.post(path, json={"query": "q"}).status_code == 200
    assert [c.args for c in get_retrieval.call_args_list] == [("plant-a",), (None,)]


@pytest.mark.parametrize("realm", ["a@b", "a%", "", "../b"])
def test_an_invalid_realm_is_refused(realm):
    with patch.object(structured_api, "get_retrieval") as get_retrieval:
        assert client.post("/structured/retrieve", json={"query": "q", "realm": realm}).status_code == 422
    get_retrieval.assert_not_called()


def test_realm_pipelines_share_the_model_clients(monkeypatch):
    monkeypatch.setattr(structured_api, "_retrievals", {})
    with patch.object(
        structured_api, "StructuredRetrievalPipeline", side_effect=lambda **kwargs: MagicMock()
    ) as pipeline_class, patch.object(structured_api, "PgVectorStore") as store_class:
        first = structured_api.get_retrieval(None)
        realm = structured_api.get_retrieval("plant-a")
        assert realm is not first and structured_api.get_retrieval("plant-a") is realm
    kwargs = pipeline_class.call_args_list[1].kwargs
    assert kwargs["embedding_client"] is first.embedding
    assert kwargs["reranker_client"] is first.reranker
    assert kwargs["vlm_client"] is first.vlm
    assert store_class.call_args.kwargs["collection_name"] == f"{settings.STRUCTURED_INDEX_NAME}@plant-a"


def test_the_first_pipeline_of_a_realm_uses_the_realm_collection(monkeypatch):
    monkeypatch.setattr(structured_api, "_retrievals", {})
    with patch.object(
        structured_api, "StructuredRetrievalPipeline", side_effect=lambda **kwargs: MagicMock()
    ), patch.object(structured_api, "PgVectorStore") as store_class:
        pipeline = structured_api.get_retrieval("plant-b")
    assert pipeline.store is store_class.return_value
    assert store_class.call_args.kwargs["collection_name"] == f"{settings.STRUCTURED_INDEX_NAME}@plant-b"


def test_health_with_models_says_whether_each_models_endpoint_lists_it(monkeypatch):
    from src import api

    monkeypatch.setattr(settings, "ENABLE_RERANKER", False)
    answers = {"bge-m3": True, "gemma4": False}
    with patch.object(api, "model_listed", side_effect=lambda endpoint, model, key: answers.get(model)) as listed:
        body = client.get("/health?models=true").json()
        plain = client.get("/health").json()
    assert "available" in body["embedding"] and "available" in body["vlm"]
    assert "available" not in body["reranker"]  # off: nothing to check
    assert "available" not in plain["embedding"]
    assert listed.call_count == 2
