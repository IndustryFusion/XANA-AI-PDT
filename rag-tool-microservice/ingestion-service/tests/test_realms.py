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

"""Documents of one realm stay in that realm.

The route tests check that every structured route hands the realm to the
collection's store. The store tests run against a real Postgres with
pgvector, named by TEST_PG_CONNECTION_STRING, and are skipped without it.
"""

from __future__ import annotations

import base64
import os
import uuid
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from common_lib.realms import realm_collection
from common_lib.settings import settings
from common_lib.store.pgvector_store import PgVectorStore
from src import structured_api
from src.api import app
from src.ingestion.structured_pipeline import StructuredIngestionPipeline

client = TestClient(app)
DSN = os.environ.get("TEST_PG_CONNECTION_STRING")
needs_db = pytest.mark.skipif(not DSN, reason="TEST_PG_CONNECTION_STRING is not set")
TEXT = "Turn off the power, wait for two minutes and then replace the nozzle of the cutter."


# ── realm names ──────────────────────────────────────────────────────────────


def test_a_realm_has_its_own_collection():
    assert realm_collection("idx", None) == "idx"
    assert realm_collection("idx", "plant-a") == "idx@plant-a"


@pytest.mark.parametrize("realm", ["", "a@b", "a%", "a_%", "../x", "a b", "-a", "x" * 65])
def test_a_realm_name_cannot_reach_another_collection(realm):
    with pytest.raises(ValueError):
        realm_collection("idx", realm)


# ── routes ───────────────────────────────────────────────────────────────────


@pytest.fixture
def store():
    store = MagicMock()
    store.list_documents.return_value = []
    store.get_job.return_value = {"job_id": "j1", "status": "completed"}
    store.delete_document.return_value = 0
    store.update_document_description.return_value = True
    with patch.object(structured_api, "get_store", return_value=store) as get_store:
        yield store, get_store


@pytest.mark.parametrize(
    "method,path,body",
    [
        ("get", "/structured/documents", None),
        ("get", "/structured/jobs/j1", None),
        ("delete", "/structured/documents/m.pdf", None),
        ("patch", "/structured/documents/m.pdf", {"description": "Mixer"}),
    ],
)
def test_every_route_uses_the_store_of_the_realm(store, method, path, body):
    _, get_store = store
    kwargs = {"json": body} if body else {}
    with patch.object(settings, "ENABLE_SEAWEEDFS", False):
        assert client.request(method, f"{path}?realm=plant-a", **kwargs).status_code == 200
        assert client.request(method, path, **kwargs).status_code == 200
    assert [c.args for c in get_store.call_args_list] == [("plant-a",), (None,)]


def test_an_upload_goes_into_the_realm():
    pipeline = MagicMock()
    pipeline.begin_ingest_base64.return_value = {"claimed": True, "job_id": "j", "doc_path": "/tmp/x"}
    with patch.object(structured_api, "get_ingestion", return_value=pipeline) as get_ingestion:
        body = {"filename": "m.md", "file_base64": "eA==", "realm": "plant-a"}
        assert client.post("/structured/ingest/base64", json=body).status_code == 202
    assert {c.args for c in get_ingestion.call_args_list} == {("plant-a",)}


@pytest.mark.parametrize("realm", ["a%25", "a@b", "a%20b"])
def test_an_invalid_realm_is_refused(store, realm):
    _, get_store = store
    assert client.get(f"/structured/documents?realm={realm}").status_code == 422
    body = {"filename": "m.md", "file_base64": "eA==", "realm": realm.replace("%25", "%")}
    assert client.post("/structured/ingest/base64", json=body).status_code == 422
    get_store.assert_not_called()


def test_realm_pipelines_share_the_model_clients(monkeypatch):
    monkeypatch.setattr(structured_api, "_ingestions", {})
    with patch.object(
        structured_api, "StructuredIngestionPipeline", side_effect=lambda **kwargs: MagicMock()
    ) as pipeline_class, patch.object(
        structured_api, "PgVectorStore"
    ) as store_class:
        first = structured_api.get_ingestion(None)
        assert structured_api.get_ingestion("plant-a") is not first
        assert structured_api.get_ingestion("plant-a") is structured_api.get_ingestion("plant-a")
    realm_call = pipeline_class.call_args_list[1].kwargs
    assert realm_call["embedding_client"] is first.embedding
    assert realm_call["vlm_client"] is first.vlm
    assert store_class.call_args.kwargs["collection_name"] == f"{settings.STRUCTURED_INDEX_NAME}@plant-a"


# ── the store, on a real database ────────────────────────────────────────────


def _pipeline(collection: str) -> StructuredIngestionPipeline:
    embedding = MagicMock(supports_images=True)
    embedding.embed_documents.side_effect = lambda texts: [[0.1, 0.2]] * len(texts)
    vlm = MagicMock()
    vlm.summarize_document.return_value = ""
    store = PgVectorStore(embedding_client=embedding, collection_name=collection, connection_string=DSN)
    return StructuredIngestionPipeline(store=store, embedding_client=embedding, vlm_client=vlm)


def _ingest(pipeline: StructuredIngestionPipeline, name: str, text: str = TEXT) -> str:
    content = base64.b64encode(f"# Manual\n\n{text}\n".encode()).decode()
    begun = pipeline.begin_ingest_base64(name, content)
    assert begun["claimed"], begun
    pipeline.run_ingestion(begun["doc_path"], begun["job_id"])
    return begun["job_id"]


@needs_db
def test_a_document_is_listed_found_and_deleted_only_in_its_realm():
    base = f"test-{uuid.uuid4()}"
    a = _pipeline(realm_collection(base, "a"))
    b = _pipeline(realm_collection(base, "b"))
    job = _ingest(a, "manual.md")

    assert [d["filename"] for d in a.store.list_documents()] == ["manual.md"]
    assert b.store.list_documents() == []
    assert a.store.get_job(job)["status"] == "completed"
    assert b.store.get_job(job) is None
    assert a.store.search_by_vector([0.1, 0.2], k=5)
    assert b.store.search_by_vector([0.1, 0.2], k=5) == []
    assert not b.store.update_document_description("manual.md", "Mixer")
    assert b.store.delete_document("manual.md") == 0
    assert [d["filename"] for d in a.store.list_documents()] == ["manual.md"]


@needs_db
def test_the_same_file_in_two_realms_is_two_documents():
    base = f"test-{uuid.uuid4()}"
    a = _pipeline(realm_collection(base, "a"))
    b = _pipeline(realm_collection(base, "b"))
    _ingest(a, "manual.md")
    _ingest(b, "manual.md")  # the same bytes: claimed again, in the other collection

    assert a.store.delete_document("manual.md") > 0
    assert [d["filename"] for d in b.store.list_documents()] == ["manual.md"]


@needs_db
def test_a_blob_is_in_use_while_any_collection_records_it():
    base = f"test-{uuid.uuid4()}"
    a = PgVectorStore(collection_name=realm_collection(base, "a"), connection_string=DSN)
    b = PgVectorStore(collection_name=realm_collection(base, "b"), connection_string=DSN)
    ref = f"/rag/{uuid.uuid4()}.pdf"
    a.begin_ingestion("m.pdf", f"hash-{uuid.uuid4()}", ref)
    b.begin_ingestion("m.pdf", f"hash-{uuid.uuid4()}", ref)

    a.delete_document("m.pdf")
    assert a.storage_ref_in_use(ref)
    b.delete_document("m.pdf")
    assert not a.storage_ref_in_use(ref)


@needs_db
def test_startup_recovery_covers_the_realm_collections():
    base = f"test-{uuid.uuid4()}"
    shared = PgVectorStore(collection_name=base, connection_string=DSN)
    realm = PgVectorStore(collection_name=realm_collection(base, "a"), connection_string=DSN)
    other = PgVectorStore(collection_name=f"{base}x", connection_string=DSN)
    jobs = {}
    for store in (shared, realm, other):
        jobs[store] = f"hash-{uuid.uuid4()}"
        store.begin_ingestion("m.pdf", jobs[store], None)
    conn = shared._connect()
    try:
        conn.cursor().execute(
            "UPDATE document_ingestions SET updated_at = now() - interval '1 day' WHERE left(collection_name, %s) = %s",
            (len(base), base),
        )
        conn.commit()
    finally:
        conn.close()

    assert shared.fail_orphaned_jobs() == 1
    assert shared.fail_orphaned_jobs(include_realms=True) == 1
    assert realm.get_job(jobs[realm])["status"] == "failed"
    assert other.get_job(jobs[other])["status"] == "processing"
