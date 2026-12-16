# Software Bill of Materials

_Generated 2026-10-13 by [`sbom/generate.sh`](sbom/generate.sh) from the services' `poetry.lock` files. Do not edit by hand. Edit `sbom/static.md` for the hand-maintained sections, then re-run the script._

This project is licensed under **Apache-2.0**. The tables below cover the Python packages installed into each service's container image (`poetry install --only main`) and classify every license for Apache-2.0 compatibility, following the [ASF third-party license policy](https://www.apache.org/legal/resolved.html) categories:

| Category | Meaning | Compatible |
|---|---|---|
| A | Permissive (Apache-2.0, MIT, BSD, ISC, PSF, …) | yes |
| B | Weak copyleft (MPL-2.0, LGPL), used unmodified as a separate component | yes, see notes |
| X | Strong copyleft (GPL, AGPL, …) | **no** |
| ? | Unknown / unrecognised license metadata | needs review |

Machine-readable CycloneDX 1.6 SBOMs: [`sbom/ingestion-service.cdx.json`](sbom/ingestion-service.cdx.json), [`sbom/retrieval-service.cdx.json`](sbom/retrieval-service.cdx.json), [`sbom/mcp.cdx.json`](sbom/mcp.cdx.json).

## Summary

| Image | Packages | A | B | X | ? |
|---|---|---|---|---|---|
| `ingestion-service` | 118 | 116 | 2 | 0 | 0 |
| `retrieval-service` | 30 | 29 | 1 | 0 | 0 |
| `mcp` | 68 | 67 | 1 | 0 | 0 |
| **unique, all images** | 156 | 154 | 2 | 0 | 0 |

**Result: no strong-copyleft or unknown licenses.** All Python dependencies are compatible with distribution under Apache-2.0.

Category B components (used unmodified, not bundled into this project's source):

- `certifi` 2026.7.22: MPL-2.0
- `tqdm` 4.70.1: MPL-2.0 AND MIT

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

## Python packages: `ingestion-service`

| Package | Version | License | Cat. |
|---|---|---|---|
| [accelerate](https://github.com/huggingface/accelerate) | 1.15.0 | Apache-2.0 | A |
| [annotated-doc](https://github.com/fastapi/annotated-doc) | 0.0.5 | MIT | A |
| [annotated-types](https://github.com/annotated-types/annotated-types) | 0.8.0 | MIT | A |
| [anyio](https://anyio.readthedocs.io/en/stable/versionhistory.html) | 4.15.1 | MIT | A |
| [asn1crypto](https://github.com/wbond/asn1crypto) | 1.5.1 | MIT | A |
| [attrs](https://www.attrs.org/en/stable/changelog.html) | 26.1.0 | MIT | A |
| [beautifulsoup4](https://www.crummy.com/software/BeautifulSoup/bs4/) | 4.15.0 | MIT | A |
| [certifi](https://github.com/certifi/python-certifi) | 2026.7.22 | MPL-2.0 | B |
| [cffi](https://cffi.readthedocs.io/en/latest/whatsnew.html) | 2.1.1 | MIT-0 | A |
| [charset-normalizer](https://github.com/jawah/charset_normalizer/blob/master/CHANGELOG.md) | 3.5.2 | MIT | A |
| [click](https://github.com/pallets/click/) | 8.5.0 | BSD-3-Clause | A |
| [colorlog](https://github.com/borntyping/python-colorlog) | 6.12.0 | MIT | A |
| [cryptography](https://github.com/pyca/cryptography) | 50.0.2 | Apache-2.0 OR BSD-3-Clause | A |
| [defusedxml](https://github.com/tiran/defusedxml) | 0.7.1 | PSF-2.0 | A |
| [dill](https://github.com/uqfoundation/dill) | 0.4.1 | BSD-3-Clause | A |
| [doclang](https://www.doclang.ai/) | 0.7.3 | Apache-2.0 | A |
| [docling](https://github.com/docling-project/docling) | 2.138.0 | MIT | A |
| [docling-core](https://github.com/docling-project) | 2.101.1 | MIT | A |
| [docling-ibm-models](https://github.com/docling-project/docling-ibm-models) | 4.0.3 | MIT | A |
| [docling-parse](https://github.com/docling-project/docling-parse) | 7.22.2 | MIT | A |
| [docling-slim](https://github.com/docling-project/docling) | 2.138.0 | MIT | A |
| [et_xmlfile](https://foss.heptapod.net/openpyxl/et_xmlfile) | 2.0.0 | MIT | A |
| [Faker](https://github.com/joke2k/faker) | 40.43.0 | MIT | A |
| [fastapi](https://github.com/fastapi/fastapi) | 0.115.14 | MIT | A |
| [filelock](https://github.com/tox-dev/py-filelock) | 4.1.0 | MIT | A |
| [filetype](https://github.com/h2non/filetype.py) | 1.2.0 | MIT | A |
| [fsspec](https://github.com/fsspec/filesystem_spec) | 2026.9.0 | BSD-3-Clause | A |
| [h11](https://github.com/python-hyper/h11) | 0.16.0 | MIT | A |
| [hf-xet](https://github.com/huggingface/xet-core) | 1.7.0 | Apache-2.0 | A |
| [httpcore](https://www.encode.io/httpcore/) | 1.0.9 | BSD-3-Clause | A |
| [httptools](https://github.com/MagicStack/httptools) | 0.9.0 | MIT | A |
| [httpx](https://github.com/encode/httpx) | 0.28.1 | BSD-3-Clause | A |
| [huggingface_hub](https://github.com/huggingface/huggingface_hub) | 1.33.0 | Apache-2.0 | A |
| [idna](https://github.com/kjd/idna) | 3.20 | BSD-3-Clause | A |
| [Jinja2](https://github.com/pallets/jinja/) | 3.1.6 | BSD-3-Clause | A |
| [jsonref](https://github.com/gazpachoking/jsonref) | 1.1.0 | MIT | A |
| [jsonschema](https://github.com/python-jsonschema/jsonschema) | 4.26.0 | MIT | A |
| [jsonschema-specifications](https://github.com/python-jsonschema/jsonschema-specifications) | 2025.9.1 | MIT | A |
| [langcodes](https://github.com/georgkrause/langcodes) | 3.5.1 | MIT | A |
| [latex2mathml](https://github.com/roniemartinez/latex2mathml) | 3.81.1 | MIT | A |
| [lxml](https://lxml.de/) | 6.1.3 | BSD-3-Clause | A |
| [mail-parser](https://github.com/SpamScope/mail-parser) | 4.8.0 | Apache-2.0 | A |
| [markdown-it-py](https://github.com/executablebooks/markdown-it-py) | 4.2.0 | MIT | A |
| [marko](https://github.com/frostming/marko) | 2.2.4 | MIT | A |
| [MarkupSafe](https://github.com/pallets/markupsafe/) | 3.0.4 | BSD-3-Clause | A |
| [mdurl](https://github.com/executablebooks/mdurl) | 0.1.2 | MIT | A |
| [mpire](https://github.com/sybrenjansen/mpire) | 2.10.2 | MIT | A |
| [mpmath](http://mpmath.org/) | 1.3.0 | BSD-3-Clause | A |
| [multiprocess](https://github.com/uqfoundation/multiprocess) | 0.70.19 | BSD-3-Clause | A |
| [networkx](https://networkx.org/) | 3.4.2 | BSD-3-Clause | A |
| [numpy](https://numpy.org) | 2.2.6 | BSD-3-Clause | A |
| [olefile](https://www.decalage.info/python/olefileio) | 0.47 | BSD-3-Clause | A |
| [omegaconf](https://github.com/hydra-ecosystem/omegaconf) | 2.4.0 | BSD-3-Clause | A |
| [opencv-python-headless](https://github.com/opencv/opencv-python) | 5.0.0.93 | Apache-2.0 | A |
| [openpyxl](https://openpyxl.readthedocs.io) | 3.1.5 | MIT | A |
| [packaging](https://github.com/pypa/packaging) | 25.0 | Apache-2.0 OR BSD-3-Clause | A |
| [pandas](https://pandas.pydata.org) | 2.3.3 | BSD-3-Clause | A |
| [pdfminer.six](https://github.com/pdfminer/pdfminer.six) | 20251230 | MIT | A |
| [pdfplumber](https://github.com/jsvine/pdfplumber) | 0.11.9 | MIT | A |
| [pg8000](https://codeberg.org/tlocke/pg8000) | 1.31.5 | BSD-3-Clause | A |
| [pillow](https://python-pillow.org) | 10.4.0 | HPND | A |
| pluggy | 1.6.0 | MIT | A |
| [polyfactory](https://github.com/litestar-org/polyfactory) | 3.3.0 | MIT | A |
| [psutil](https://github.com/giampaolo/psutil) | 7.2.2 | BSD-3-Clause | A |
| [pyclipper](https://github.com/fonttools/pyclipper) | 1.4.0 | MIT | A |
| [pycparser](https://github.com/eliben/pycparser) | 3.11 | BSD-3-Clause | A |
| [pydantic](https://github.com/pydantic/pydantic) | 2.14.1 | MIT | A |
| [pydantic-settings](https://github.com/pydantic/pydantic-settings) | 2.15.0 | MIT | A |
| [pydantic_core](https://github.com/pydantic) | 2.50.1 | MIT | A |
| [Pygments](https://pygments.org) | 2.21.0 | BSD-2-Clause | A |
| [pylatexenc](https://github.com/phfaist/pylatexenc) | 2.11 | MIT | A |
| [pypdfium2](https://github.com/pypdfium2-team/pypdfium2) | 5.14.0 | Apache-2.0 OR BSD-3-Clause | A |
| [python-dateutil](https://github.com/dateutil/dateutil) | 2.9.0.post0 | Apache-2.0 OR BSD-3-Clause | A |
| [python-docx](https://github.com/python-openxml/python-docx) | 1.2.0 | MIT | A |
| [python-dotenv](https://github.com/theskumar/python-dotenv) | 1.2.4 | BSD-3-Clause | A |
| [python-oxmsg](https://github.com/scanny/python-oxmsg) | 0.0.2 | MIT | A |
| [python-pptx](https://github.com/scanny/python-pptx) | 1.0.2 | MIT | A |
| [pytz](http://pythonhosted.org/pytz) | 2026.5 | MIT | A |
| [PyYAML](https://pyyaml.org/) | 6.0.3 | MIT | A |
| [rapidocr](https://github.com/RapidAI/RapidOCR/releases) | 3.10.0 | Apache-2.0 | A |
| [referencing](https://github.com/python-jsonschema/referencing) | 0.37.0 | MIT | A |
| [regex](https://github.com/mrabarnett/mrab-regex) | 2026.9.29 | Apache-2.0 AND CNRI-Python | A |
| [requests](https://github.com/psf/requests) | 2.34.2 | Apache-2.0 | A |
| [rich](https://github.com/Textualize/rich) | 15.0.0 | MIT | A |
| [rpds-py](https://github.com/crate-py/rpds) | 0.30.0 | MIT | A |
| [rtree](https://github.com/Toblerity/rtree) | 1.4.1 | MIT | A |
| [safetensors](https://github.com/huggingface/safetensors) | 0.8.0 | Apache-2.0 | A |
| [scipy](https://scipy.org/) | 1.15.3 | BSD-3-Clause | A |
| [scramp](https://codeberg.org/tlocke/scramp) | 1.4.17 | MIT-0 | A |
| [semchunk](https://github.com/isaacus-dev/semchunk) | 3.2.5 | MIT | A |
| [shapely](https://github.com/shapely/shapely) | 2.1.2 | BSD-3-Clause | A |
| [shellingham](https://github.com/sarugaku/shellingham) | 1.5.4 | ISC | A |
| [six](https://github.com/benjaminp/six) | 1.17.0 | MIT | A |
| [soupsieve](https://github.com/facelessuser/soupsieve) | 2.10 | MIT | A |
| [starlette](https://github.com/encode/starlette) | 0.46.2 | BSD-3-Clause | A |
| [sympy](https://sympy.org) | 1.14.0 | BSD-3-Clause | A |
| [tabulate](https://github.com/astanin/python-tabulate) | 0.10.0 | MIT | A |
| [tiktoken](https://github.com/openai/tiktoken) | 0.8.0 | MIT | A |
| [tokenizers](https://github.com/huggingface/tokenizers) | 0.23.3 | Apache-2.0 | A |
| [torch](https://pytorch.org) | 2.14.1+cpu | Apache-2.0 AND Apache-2.0 WITH LLVM-exception AND BSD-2-Clause AND BSD-3-Clause AND BSL-1.0 AND MIT | A |
| [torchvision](https://github.com/pytorch/vision) | 0.29.1+cpu | BSD-3-Clause | A |
| [tqdm](https://tqdm.github.io) | 4.70.1 | MPL-2.0 AND MIT | B |
| [transformers](https://github.com/huggingface/transformers) | 5.19.0 | Apache-2.0 | A |
| [tree-sitter](https://tree-sitter.github.io/tree-sitter/) | 0.26.0 | MIT | A |
| [tree-sitter-c](https://github.com/tree-sitter/tree-sitter-c) | 0.24.2 | MIT | A |
| [tree-sitter-javascript](https://github.com/tree-sitter/tree-sitter-javascript) | 0.25.0 | MIT | A |
| [tree-sitter-python](https://github.com/tree-sitter/tree-sitter-python) | 0.25.0 | MIT | A |
| [tree-sitter-typescript](https://github.com/tree-sitter/tree-sitter-typescript) | 0.23.2 | MIT | A |
| [typer](https://github.com/fastapi/typer) | 0.26.8 | MIT | A |
| [typing-inspection](https://github.com/pydantic/typing-inspection) | 0.4.4 | MIT | A |
| [typing_extensions](https://github.com/python/typing_extensions) | 4.16.0 | PSF-2.0 | A |
| [tzdata](https://github.com/python/tzdata) | 2026.5 | Apache-2.0 | A |
| [urllib3](https://github.com/urllib3/urllib3/blob/main/CHANGES.rst) | 2.8.0 | MIT | A |
| [uvicorn](https://www.uvicorn.org/) | 0.32.1 | BSD-3-Clause | A |
| uvloop | 0.23.0 | Apache-2.0 OR MIT | A |
| [watchfiles](https://github.com/samuelcolvin/watchfiles) | 1.3.0 | MIT | A |
| [websockets](https://github.com/python-websockets/websockets) | 16.1.1 | BSD-3-Clause | A |
| [xlsxwriter](https://github.com/jmcnamara/XlsxWriter) | 3.2.9 | BSD-3-Clause | A |

## Python packages: `retrieval-service`

| Package | Version | License | Cat. |
|---|---|---|---|
| [annotated-types](https://github.com/annotated-types/annotated-types) | 0.8.0 | MIT | A |
| [anyio](https://anyio.readthedocs.io/en/stable/versionhistory.html) | 4.15.1 | MIT | A |
| [asn1crypto](https://github.com/wbond/asn1crypto) | 1.5.1 | MIT | A |
| [certifi](https://github.com/certifi/python-certifi) | 2026.7.22 | MPL-2.0 | B |
| [charset-normalizer](https://github.com/jawah/charset_normalizer/blob/master/CHANGELOG.md) | 3.5.2 | MIT | A |
| [click](https://github.com/pallets/click/) | 8.5.0 | BSD-3-Clause | A |
| [fastapi](https://github.com/fastapi/fastapi) | 0.115.14 | MIT | A |
| [h11](https://github.com/python-hyper/h11) | 0.16.0 | MIT | A |
| [httptools](https://github.com/MagicStack/httptools) | 0.9.0 | MIT | A |
| [idna](https://github.com/kjd/idna) | 3.20 | BSD-3-Clause | A |
| [pg8000](https://codeberg.org/tlocke/pg8000) | 1.31.5 | BSD-3-Clause | A |
| [pydantic](https://github.com/pydantic/pydantic) | 2.14.1 | MIT | A |
| [pydantic-settings](https://github.com/pydantic/pydantic-settings) | 2.15.0 | MIT | A |
| [pydantic_core](https://github.com/pydantic) | 2.50.1 | MIT | A |
| [python-dateutil](https://github.com/dateutil/dateutil) | 2.9.0.post0 | Apache-2.0 OR BSD-3-Clause | A |
| [python-dotenv](https://github.com/theskumar/python-dotenv) | 1.2.4 | BSD-3-Clause | A |
| [PyYAML](https://pyyaml.org/) | 6.0.3 | MIT | A |
| [regex](https://github.com/mrabarnett/mrab-regex) | 2026.9.29 | Apache-2.0 AND CNRI-Python | A |
| [requests](https://github.com/psf/requests) | 2.34.2 | Apache-2.0 | A |
| [scramp](https://codeberg.org/tlocke/scramp) | 1.4.17 | MIT-0 | A |
| [six](https://github.com/benjaminp/six) | 1.17.0 | MIT | A |
| [starlette](https://github.com/encode/starlette) | 0.46.2 | BSD-3-Clause | A |
| [tiktoken](https://github.com/openai/tiktoken) | 0.8.0 | MIT | A |
| [typing-inspection](https://github.com/pydantic/typing-inspection) | 0.4.4 | MIT | A |
| [typing_extensions](https://github.com/python/typing_extensions) | 4.16.0 | PSF-2.0 | A |
| [urllib3](https://github.com/urllib3/urllib3/blob/main/CHANGES.rst) | 2.8.0 | MIT | A |
| [uvicorn](https://www.uvicorn.org/) | 0.32.1 | BSD-3-Clause | A |
| uvloop | 0.23.0 | Apache-2.0 OR MIT | A |
| [watchfiles](https://github.com/samuelcolvin/watchfiles) | 1.3.0 | MIT | A |
| [websockets](https://github.com/python-websockets/websockets) | 16.1.1 | BSD-3-Clause | A |

## Python packages: `mcp`

| Package | Version | License | Cat. |
|---|---|---|---|
| [aiofile](https://github.com/mosquito/aiofile) | 3.12.3 | Apache-2.0 | A |
| [annotated-types](https://github.com/annotated-types/annotated-types) | 0.8.0 | MIT | A |
| [anyio](https://anyio.readthedocs.io/en/stable/versionhistory.html) | 4.15.1 | MIT | A |
| [attrs](https://www.attrs.org/en/stable/changelog.html) | 26.1.0 | MIT | A |
| [Authlib](https://github.com/authlib/authlib) | 1.8.0 | BSD-3-Clause | A |
| beartype | 0.23.1 | MIT | A |
| [cachetools](https://github.com/tkem/cachetools/) | 7.2.1 | MIT | A |
| caio | 0.12.9 | Apache-2.0 | A |
| [certifi](https://github.com/certifi/python-certifi) | 2026.7.22 | MPL-2.0 | B |
| [cffi](https://cffi.readthedocs.io/en/latest/whatsnew.html) | 2.1.1 | MIT-0 | A |
| [click](https://github.com/pallets/click/) | 8.5.0 | BSD-3-Clause | A |
| [cryptography](https://github.com/pyca/cryptography) | 50.0.2 | Apache-2.0 OR BSD-3-Clause | A |
| [cyclopts](https://github.com/BrianPugh/cyclopts) | 4.25.3 | Apache-2.0 | A |
| [dnspython](https://www.dnspython.org) | 2.8.0 | ISC | A |
| [docstring_parser](https://github.com/rr-/docstring_parser) | 0.18.0 | MIT | A |
| [email-validator](https://github.com/JoshData/python-email-validator) | 2.3.0 | Unlicense | A |
| [exceptiongroup](https://github.com/agronholm/exceptiongroup/blob/main/CHANGES.rst) | 1.3.1 | MIT | A |
| [fastmcp](https://gofastmcp.com) | 3.4.8 | Apache-2.0 | A |
| [fastmcp-slim](https://gofastmcp.com) | 3.4.8 | Apache-2.0 | A |
| griffelib | 2.3.0 | ISC | A |
| [h11](https://github.com/python-hyper/h11) | 0.16.0 | MIT | A |
| [httpcore](https://www.encode.io/httpcore/) | 1.0.9 | BSD-3-Clause | A |
| [httpx](https://github.com/encode/httpx) | 0.28.1 | BSD-3-Clause | A |
| [httpx-sse](https://github.com/florimondmanca/httpx-sse) | 0.4.3 | MIT | A |
| [idna](https://github.com/kjd/idna) | 3.20 | BSD-3-Clause | A |
| [jaraco.classes](https://github.com/jaraco/jaraco.classes) | 3.4.0 | MIT | A |
| [jaraco.context](https://github.com/jaraco/jaraco.context) | 6.1.2 | MIT | A |
| [jaraco.functools](https://github.com/jaraco/jaraco.functools) | 4.6.0 | MIT | A |
| [jeepney](https://gitlab.com/takluyver/jeepney) | 0.9.0 | MIT | A |
| [joserfc](https://github.com/authlib/joserfc) | 1.7.5 | BSD-3-Clause | A |
| [jsonref](https://github.com/gazpachoking/jsonref) | 1.1.0 | MIT | A |
| [jsonschema](https://github.com/python-jsonschema/jsonschema) | 4.26.0 | MIT | A |
| [jsonschema-path](https://github.com/p1c2u/jsonschema-path) | 0.5.0 | Apache-2.0 | A |
| [jsonschema-specifications](https://github.com/python-jsonschema/jsonschema-specifications) | 2025.9.1 | MIT | A |
| [keyring](https://github.com/jaraco/keyring) | 25.7.0 | MIT | A |
| [markdown-it-py](https://github.com/executablebooks/markdown-it-py) | 4.2.0 | MIT | A |
| [mcp](https://modelcontextprotocol.io) | 1.30.0 | MIT | A |
| [mdurl](https://github.com/executablebooks/mdurl) | 0.1.2 | MIT | A |
| [more-itertools](https://github.com/more-itertools/more-itertools) | 11.1.0 | MIT | A |
| [openapi-pydantic](https://github.com/mike-oakley/openapi-pydantic) | 0.6.0 | MIT | A |
| [opentelemetry-api](https://github.com/open-telemetry/opentelemetry-python/tree/main/opentelemetry-api) | 1.45.1 | Apache-2.0 | A |
| [packaging](https://github.com/pypa/packaging) | 26.3 | Apache-2.0 OR BSD-2-Clause | A |
| [pathable](https://github.com/p1c2u/pathable) | 0.6.0 | Apache-2.0 | A |
| [platformdirs](https://github.com/tox-dev/platformdirs) | 4.12.4 | MIT | A |
| py-key-value-aio | 0.4.6 | Apache-2.0 | A |
| [pycparser](https://github.com/eliben/pycparser) | 3.11 | BSD-3-Clause | A |
| [pydantic](https://github.com/pydantic/pydantic) | 2.14.1 | MIT | A |
| [pydantic-settings](https://github.com/pydantic/pydantic-settings) | 2.15.0 | MIT | A |
| [pydantic_core](https://github.com/pydantic) | 2.50.1 | MIT | A |
| [Pygments](https://pygments.org) | 2.21.0 | BSD-2-Clause | A |
| [PyJWT](https://github.com/jpadilla/pyjwt) | 2.15.1 | MIT | A |
| [pyperclip](https://github.com/asweigart/pyperclip) | 1.11.0 | BSD-3-Clause | A |
| [python-dotenv](https://github.com/theskumar/python-dotenv) | 1.2.4 | BSD-3-Clause | A |
| [python-multipart](https://github.com/Kludex/python-multipart) | 0.0.32 | Apache-2.0 | A |
| [PyYAML](https://pyyaml.org/) | 6.0.3 | MIT | A |
| [referencing](https://github.com/python-jsonschema/referencing) | 0.37.0 | MIT | A |
| [rich](https://github.com/Textualize/rich) | 15.0.0 | MIT | A |
| [rich-rst](https://wasi-master.github.io/rich-rst) | 2.2.0 | MIT | A |
| [rpds-py](https://github.com/crate-py/rpds) | 0.30.0 | MIT | A |
| [SecretStorage](https://github.com/mitya57/secretstorage) | 3.5.0 | BSD-3-Clause | A |
| [sse-starlette](https://github.com/sysid/sse-starlette) | 3.5.0 | BSD-3-Clause | A |
| [starlette](https://github.com/Kludex/starlette) | 1.7.0 | BSD-3-Clause | A |
| [typing-inspection](https://github.com/pydantic/typing-inspection) | 0.4.4 | MIT | A |
| [typing_extensions](https://github.com/python/typing_extensions) | 4.16.0 | PSF-2.0 | A |
| [uncalled-for](https://github.com/chrisguidry/uncalled-for) | 0.4.1 | MIT | A |
| [uvicorn](https://uvicorn.dev/) | 0.54.0 | BSD-3-Clause | A |
| [watchfiles](https://github.com/samuelcolvin/watchfiles) | 1.3.0 | MIT | A |
| [websockets](https://github.com/python-websockets/websockets) | 16.1.1 | BSD-3-Clause | A |
