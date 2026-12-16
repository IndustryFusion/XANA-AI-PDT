## First-party source

| Component | Path | License |
|---|---|---|
| ingestion-service | `rag-tool-microservice/ingestion-service/` | Apache-2.0 |
| retrieval-service | `rag-tool-microservice/retrieval-service/` | Apache-2.0 |
| mcp gateway | `rag-tool-microservice/mcp/` | Apache-2.0 |
| common_lib | `rag-tool-microservice/common_lib/` | Apache-2.0 |
| Helm chart | `helm/charts/rag-tool/` | Apache-2.0 |

Copyright (C) 2026 Intel Corporation. No third-party source code is vendored into
this repository. All third-party software is pulled in as packages at build time.

## Container image layers

All three images use multi-stage builds on `python:3.12-slim` (Debian). The
builder stage installs poetry 1.8.5 (and, for ingestion, `build-essential`) to
resolve the locked dependencies into `/opt/venv`. Only that venv is copied into
the runtime image, so the installer and the compiler toolchain are **not** shipped.
These OS-level components are in the runtime images, aggregated alongside this
project's code rather than linked into it:

| Component | Images | License | Notes |
|---|---|---|---|
| CPython 3.12 | all | PSF-2.0 | base image |
| Debian base system (bash, coreutils, glibc, apt, …) | all | mixed: GPL-2.0+/GPL-3.0+, LGPL-2.1+, others | base image |
| `curl` | ingestion-service, retrieval-service | curl (MIT-style) | health checks |
| `libgl1` (libglvnd) | ingestion-service | MIT-style | OpenCV/docling runtime |
| `libglib2.0-0` | ingestion-service | LGPL-2.1+ | OpenCV/docling runtime |

Anyone **redistributing the built container images** (e.g. pushing them to a public
registry) also redistributes these GPL/LGPL Debian packages and must meet their
source-availability terms. This is standard for any Debian-based image: pointing to
the matching Debian source packages satisfies it. It does not affect the Apache-2.0
licensing of this project's own code.

## Model weights downloaded at runtime

The ingestion service's structured (Docling) pipeline downloads these models from
Hugging Face on first use into `HF_HOME`. They are not stored in this repository
or baked into the images:

| Model | Used for | License |
|---|---|---|
| [`docling-project/docling-layout-heron`](https://huggingface.co/docling-project/docling-layout-heron) | page layout analysis | Apache-2.0 |
| [`docling-project/docling-models`](https://huggingface.co/docling-project/docling-models) | TableFormer table structure | CDLA-Permissive-2.0 / Apache-2.0 |
| RapidOCR models (via `rapidocr`) | OCR, only if `STRUCTURED_ENABLE_OCR=true` (default `false`) | Apache-2.0 |

Embedding, reranker and VLM models are **not** part of this project. They are
bring-your-own HTTP endpoints (e.g. OpenVINO Model Server or a cloud provider), and
their licenses are the operator's responsibility.

## Companion services (not distributed)

Referenced by `docker-compose.yaml` for local development and pulled from their
upstream registries. They are not part of this project's deliverables:

| Image | Role | License |
|---|---|---|
| `pgvector/pgvector:pg16` | PostgreSQL 16 + pgvector vector store | PostgreSQL License |
| `chrislusf/seaweedfs` | optional S3-compatible document storage | Apache-2.0 |

## Notes

- **MPL-2.0 components** (`certifi`, `tqdm`): MPL-2.0 is file-level copyleft.
  They are installed unmodified as separate packages (ASF category B), which is
  compatible with Apache-2.0. If any of their files are ever modified, those modified
  files must stay under MPL-2.0 and their source must be made available. Neither can
  be dropped: `certifi` (Mozilla's CA bundle) is a hard requirement of `requests`,
  `httpx` and `docling`; `tqdm` of `docling`, `transformers` and `huggingface_hub`.
- **LangChain removed.** `langchain-core` hard-requires `langsmith`, which pulls in
  `orjson` (MPL-2.0 AND (Apache-2.0 OR MIT)). The few pieces used (`Document`,
  the `Embeddings` base class, `TokenTextSplitter`) were replaced by
  `common_lib/documents.py` and `common_lib/text_splitter.py` (on `tiktoken`, MIT),
  which removed `orjson` and 15 other packages.
- **PyMuPDF removed.** The default (page-text) PDF pipeline used PyMuPDF, which is
  AGPL-3.0 and therefore incompatible. It was replaced by `pypdfium2`
  (Apache-2.0 / BSD-3-Clause) for rendering and image extraction, and by
  `pdfminer.six` (MIT) for text blocks.
- **PyTorch is the CPU-only build** (`download.pytorch.org/whl/cpu`), so no NVIDIA
  CUDA runtime libraries (`nvidia-*`, proprietary EULAs) are installed.
- **pgvector access uses `pg8000`** (BSD-3-Clause) instead of `psycopg` (LGPL-3.0).
- **Dev/test-only dependencies** (`pytest`, `reportlab`) are not installed into the
  images and are not listed below. Both are permissive (MIT, BSD-3-Clause).
