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

"""An ingestion reports each stage with when it began, so a client can show what is going on."""

from __future__ import annotations

import base64
from datetime import datetime
from unittest.mock import MagicMock

from src.ingestion.structured_pipeline import StructuredIngestionPipeline

TEXT = "Turn off the power, wait for two minutes and then replace the nozzle of the cutter."


def test_every_stage_is_recorded_in_order_with_its_start():
    store = MagicMock()
    store.begin_ingestion.return_value = {"claimed": True}
    store.add_text_documents.side_effect = lambda docs, on_progress=None: [f"id{n}" for n, _ in enumerate(docs)]
    store.add_image_records.return_value = []
    embedding = MagicMock(supports_images=False)
    embedding.embed_documents.side_effect = lambda texts: [[0.1, 0.2]] * len(texts)
    vlm = MagicMock()
    vlm.summarize_document.return_value = "Manual of the cutter C-10."
    pipeline = StructuredIngestionPipeline(store=store, embedding_client=embedding, vlm_client=vlm, storage_client=None)
    pipeline._docling_models_cached = lambda: True
    begun = pipeline.begin_ingest_base64("Anleitung C-10.md", base64.b64encode(f"# Manual\n\n{TEXT}\n".encode()).decode())
    pipeline.run_ingestion(begun["doc_path"], begun["job_id"])

    stages = [c.args[1] for c in store.update_progress.call_args_list]
    assert [s["stage"] for s in stages if s["stage"] != "embedding" or "done" in s][:3] == ["parsing", "chunking", "embedding"]
    assert stages[-1]["stage"] == "describing"
    for stage in stages:
        assert datetime.fromisoformat(stage["since"]).tzinfo is not None
    embedding_updates = [s for s in stages if s["stage"] == "embedding"]
    assert len({s["since"] for s in embedding_updates}) == 1  # counting goes on within one stage
    assert store.complete_ingestion.call_args.args[1]["description"] == "Manual of the cutter C-10."
    assert pipeline._since == {}
