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

"""A retry after a failed ingestion leaves the document in the index once.

Runs both pipelines against a real Postgres with pgvector, named by
TEST_PG_CONNECTION_STRING; skipped without it. Only the models are stubs.
"""

from __future__ import annotations

import base64
import os
import threading
import uuid
from unittest.mock import MagicMock

import pytest

from common_lib.settings import settings
from common_lib.store.pgvector_store import PgVectorStore
from src.ingestion.pdf_parser import ImageBlock, ParsedDocument, TextBlock
from src.ingestion.pipeline import IngestionPipeline
from src.ingestion.structured_pipeline import StructuredIngestionPipeline

DSN = os.environ.get("TEST_PG_CONNECTION_STRING")
pytestmark = pytest.mark.skipif(not DSN, reason="TEST_PG_CONNECTION_STRING is not set")

# Long enough for the structured pipeline, which drops very short paragraphs.
NOZZLE = "Turn off the power, wait for two minutes and then replace the nozzle."
FIRST = "The first edition of this manual describes the machine with one nozzle."
SECOND = "The second edition of this manual describes the machine with two nozzles."
IMAGE = base64.b64encode(b"image").decode()


def _embedding() -> MagicMock:
    embedding = MagicMock(supports_images=True)
    embedding.embed_documents.side_effect = lambda texts: [[0.1, 0.2]] * len(texts)
    embedding.embed_image_base64.return_value = [0.3, 0.4]
    return embedding


class _Case:
    """One pipeline on an index of its own, and how to send it a document."""

    def __init__(self, pipeline_class, via_path, tmp_path) -> None:
        self.embedding = _embedding()
        self.store = PgVectorStore(
            embedding_client=self.embedding,
            collection_name=f"test-{uuid.uuid4()}",
            connection_string=DSN,
        )
        vlm = MagicMock()
        vlm.caption_image.return_value = "A figure of the nozzle, long enough to be kept as it is."
        vlm.summarize_document.return_value = ""
        self.pipeline = pipeline_class(
            store=self.store, embedding_client=self.embedding, vlm_client=vlm
        )
        self.via_path = via_path
        self.tmp_path = tmp_path
        self.suffix = ".pdf" if pipeline_class is IngestionPipeline else ".md"

    def ingest(self, text: str, name: str = "manual") -> None:
        """One attempt; a failed one raises on the path route and is only
        recorded on the base64 route, which works in the background."""
        content = f"# Manual\n\n{text}\n\n![nozzle](data:image/png;base64,{IMAGE})\n".encode()
        if self.via_path:
            path = self.tmp_path / (name + self.suffix)
            path.write_bytes(content)
            ingest = getattr(self.pipeline, "ingest_pdf_path", None) or self.pipeline.ingest_path
            ingest(path)
            return
        begun = self.pipeline.begin_ingest_base64(
            name + self.suffix, base64.b64encode(content).decode()
        )
        assert begun["claimed"], begun
        self.pipeline.run_ingestion(begun["doc_path"], begun["job_id"])

    def ingest_with_failing_images(self, monkeypatch, text: str, name: str = "manual") -> None:
        def fail(*args):
            raise RuntimeError("image step failed")

        with monkeypatch.context() as m:
            m.setattr(self.store, "add_image_records", fail)
            if self.via_path:
                with pytest.raises(RuntimeError):
                    self.ingest(text, name)
            else:
                self.ingest(text, name)

    def sql(self, query: str) -> list:
        conn = self.store._connect()
        try:
            cur = conn.cursor()
            cur.execute(query, (self.store.collection_name,))
            rows = cur.fetchall() if cur.description else []
            conn.commit()
            return rows
        finally:
            conn.close()

    def texts(self) -> list[str]:
        """The text chunks in the index, without images and captions."""
        return sorted(
            row[0]
            for row in self.sql(
                "SELECT document FROM rag_embeddings WHERE collection_name = %s "
                "AND cmetadata ->> 'modality' = 'text'"
            )
        )

    def count(self) -> int:
        [[count]] = self.sql("SELECT count(*) FROM rag_embeddings WHERE collection_name = %s")
        return count


@pytest.fixture(
    params=[
        (IngestionPipeline, True),
        (IngestionPipeline, False),
        (StructuredIngestionPipeline, True),
        (StructuredIngestionPipeline, False),
    ],
    ids=["default-path", "default-base64", "structured-path", "structured-base64"],
)
def case(request, monkeypatch, tmp_path):
    def parsed_pdf(path):
        text = path.read_text().split("\n\n")[1]
        return ParsedDocument(
            filename=path.name,
            num_pages=1,
            text_blocks=[TextBlock(page=1, text=text)],
            image_blocks=[ImageBlock(page=1, image_base64=IMAGE, kind="figure")],
        )

    monkeypatch.setattr("src.ingestion.pipeline.parse_pdf", parsed_pdf)
    monkeypatch.setattr(settings, "ENABLE_VLM_CAPTIONING", True)
    monkeypatch.setattr(settings, "STRUCTURED_ENABLE_IMAGES", True)
    case = _Case(*request.param, tmp_path)
    yield case
    case.sql("DELETE FROM rag_embeddings WHERE collection_name = %s")
    case.sql("DELETE FROM document_ingestions WHERE collection_name = %s")


def test_a_retry_stores_the_document_once(case, monkeypatch):
    case.ingest_with_failing_images(monkeypatch, NOZZLE)
    assert case.count() > 0, "the failed attempt leaves its first chunks behind"

    case.ingest(NOZZLE)

    assert len(case.texts()) == 1
    assert case.count() == 3  # text, image and the image's caption


def test_a_retry_keeps_another_document_with_the_same_name(case, monkeypatch):
    case.ingest(FIRST)
    case.ingest_with_failing_images(monkeypatch, SECOND)
    case.ingest(SECOND)

    first, second = case.texts()
    assert "first" in first and "second" in second
    assert case.count() == 6


def test_a_retry_under_another_name_leaves_nothing_of_the_first(case, monkeypatch):
    case.ingest_with_failing_images(monkeypatch, NOZZLE, name="old")
    case.ingest(NOZZLE, name="new")

    assert case.count() == 3
    assert [d["filename"] for d in case.store.list_documents()] == ["new" + case.suffix]


def test_a_document_taken_over_after_a_crash_is_stored_once(case, monkeypatch):
    """The process died: the job still says 'processing', for over 10 minutes."""
    case.ingest_with_failing_images(monkeypatch, NOZZLE)
    case.sql(
        "UPDATE document_ingestions SET status = 'processing', "
        "updated_at = now() - INTERVAL '11 minutes' WHERE collection_name = %s"
    )

    case.ingest(NOZZLE)

    assert case.count() == 3


def test_only_one_of_several_retries_gets_the_document(case, monkeypatch):
    """Two attempts at once would each store the text."""
    case.store.begin_ingestion("manual", "hash")
    for _ in range(20):
        case.store.fail_ingestion("hash", "failed")
        together = threading.Barrier(4)
        claims = []

        def claim():
            together.wait()
            claims.append(case.store.begin_ingestion("manual", "hash")["claimed"])

        threads = [threading.Thread(target=claim) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert claims.count(True) == 1, claims
