# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0

"""Integration test comparing the default vs. structured pipelines on a real,
generated PDF with headings, a numbered subsection, an intact table and both a
full-page render and an embedded raster figure.

This mirrors the manual side-by-side test used to validate the structured
(section-aware) pipeline: it builds a small synthetic manual with reportlab
(test-fixture generation only — unrelated to the parsing code under test),
then asserts on the concrete differences between the two parsing/chunking
strategies (section awareness, table duplication, page/heading metadata).

The structured-pipeline half needs Docling (a core dependency); it is
skipped automatically if it isn't installed in the current environment
(e.g. a minimal CI job). The default-pipeline half only needs the core
dependencies (pypdfium2, pdfminer.six, pdfplumber) that are always installed.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image, ImageDraw
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from common_lib.settings import settings
from common_lib.text_splitter import TokenTextSplitter
from src.ingestion.pdf_parser import parse_pdf


# A4 in PDF points. Layout below is written with a top-left origin (y grows
# downwards); _Page flips it to reportlab's bottom-left origin.
_PAGE_W, _PAGE_H = 595, 842


class _Page:
    def __init__(self, c: canvas.Canvas) -> None:
        self.c = c
        self.y = 72

    def line(self, text: str, size: float = 11, dy: float = 18, bold: bool = False) -> None:
        self.text(72, self.y, text, size=size, bold=bold)
        self.y += dy

    def text(self, x: float, y: float, text: str, size: float = 11, bold: bool = False) -> None:
        self.c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        self.c.drawString(x, _PAGE_H - y, text)

    def rule(self, x0: float, y0: float, x1: float, y1: float) -> None:
        self.c.line(x0, _PAGE_H - y0, x1, _PAGE_H - y1)


def _diagram_png() -> Image.Image:
    """Raster copy of the torch diagram (embedded as a figure on page 2)."""
    scale = 2
    img = Image.new("RGB", (300 * scale, 180 * scale), "white")
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, 300 * scale - 1, 180 * scale - 1], outline="black", width=3)
    draw.ellipse([(260 - 18) * scale, (90 - 18) * scale, (260 + 18) * scale, (90 + 18) * scale],
                 outline="black", width=3)
    draw.line([240 * scale, 100 * scale, 260 * scale, 90 * scale], fill="black", width=3)
    draw.text((20 * scale, 22 * scale), "Torch Body", fill="black")
    draw.text((220 * scale, 122 * scale), "Nozzle (Fig. 5.1)", fill="black")
    return img


def _build_sample_manual(path: Path) -> None:
    """Generate a 2-page synthetic manual PDF with a table and an image."""
    c = canvas.Canvas(str(path), pagesize=(_PAGE_W, _PAGE_H))

    # ---- Page 1: title, "4 Maintenance" > "4.1 Nozzle Replacement" (+table),
    # "4.2 Safety" ----
    page = _Page(c)
    page.line("Plasma Cutter X100 - Operations Manual", size=18, dy=30, bold=True)
    page.line("This manual describes setup, maintenance and safety for the X100.", dy=24)
    page.line("4 Maintenance", size=14, dy=22, bold=True)
    page.line("This section covers routine maintenance tasks for the torch assembly.", dy=24)
    page.line("4.1 Nozzle Replacement", size=12, dy=20, bold=True)
    page.line("Turn off the main power switch before starting.", dy=16)
    page.line("Unscrew the retaining cap counter-clockwise.", dy=16)
    page.line("Remove the worn nozzle and insert the new one.", dy=16)
    page.line("Torque the retaining cap to the value in the table below.", dy=24)

    table_x0, table_y0 = 72, page.y
    col_w = [90, 110, 110]
    rows = [
        ["Param", "Value", "Tolerance"],
        ["Torque", "5 Nm", "+/- 0.5 Nm"],
        ["Gas Pressure", "6 bar", "+/- 0.2 bar"],
    ]
    row_h = 20
    table_w = sum(col_w)
    table_h = row_h * len(rows)
    for r in range(len(rows) + 1):
        yy = table_y0 + r * row_h
        page.rule(table_x0, yy, table_x0 + table_w, yy)
    for col in range(len(col_w) + 1):
        xx = table_x0 + sum(col_w[:col])
        page.rule(xx, table_y0, xx, table_y0 + table_h)
    for r, row in enumerate(rows):
        xx = table_x0
        for col, cell in enumerate(row):
            page.text(xx + 4, table_y0 + r * row_h + 14, cell, size=10)
            xx += col_w[col]

    page.y = table_y0 + table_h + 30
    page.line("4.2 Safety", size=12, dy=20, bold=True)
    page.line(
        "Always wear protective gloves and eye protection when replacing the nozzle.",
        dy=16,
    )
    page.line("Never operate the torch with the nozzle cap removed.", dy=24)
    c.showPage()

    # ---- Page 2: "5 Torch Assembly Diagram" (+embedded figure), "5.1 Nozzle
    # Detail" ----
    page2 = _Page(c)
    page2.line("5 Torch Assembly Diagram", size=14, dy=22, bold=True)
    page2.line("The figure below shows the torch head with labelled components.", dy=24)

    y = page2.y
    c.setLineWidth(1.5)
    c.rect(72, _PAGE_H - (y + 180), 300, 180)
    c.circle(72 + 260, _PAGE_H - (y + 90), 18)
    page2.rule(72 + 240, y + 100, 72 + 260, y + 90)
    c.setLineWidth(1)
    page2.text(72 + 20, y + 30, "Torch Body", size=10)
    page2.text(72 + 220, y + 130, "Nozzle (Fig. 5.1)", size=9)

    c.drawImage(ImageReader(_diagram_png()), 400, _PAGE_H - (y + 90), width=150, height=90)

    page2.y = y + 200
    page2.line("5.1 Nozzle Detail", size=12, dy=20, bold=True)
    page2.line(
        "The nozzle sits at the distal end of the torch body as shown in Fig. 5.1.",
        dy=16,
    )
    page2.line("Error 5.2: if the nozzle is misaligned, gas flow drops below 6 bar.", dy=16)
    c.showPage()
    c.save()


@pytest.fixture(scope="module")
def sample_manual_pdf(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("structured_test") / "sample_manual.pdf"
    _build_sample_manual(path)
    return path


# --------------------------------------------------------------------------- #
# Default pipeline: no section awareness, tables can be duplicated
# --------------------------------------------------------------------------- #
def test_default_pipeline_has_no_section_awareness(sample_manual_pdf: Path, monkeypatch):
    # Page renders are off by default; enable them to check how they're indexed.
    monkeypatch.setattr(settings, "ENABLE_PAGE_IMAGES", True)
    parsed = parse_pdf(sample_manual_pdf)
    splitter = TokenTextSplitter(chunk_size=512, chunk_overlap=64, encoding_name="cl100k_base")

    chunks = [
        (block.kind, block.page, piece)
        for block in parsed.text_blocks
        for piece in splitter.split_text(block.text)
    ]

    # The heading "4.1 Nozzle Replacement" is its own chunk, disconnected from
    # its body text -- no heading/section metadata exists on any chunk.
    heading_chunks = [c for c in chunks if c[2].strip() == "4.1 Nozzle Replacement"]
    assert heading_chunks, "expected the heading to be its own standalone chunk"

    # The table content appears twice: once as raw page text scattered across
    # column-wise blocks (pdfminer's layout analysis) and once as the intact
    # pdfplumber markdown table -- with no section tag on either.
    table_chunks = [c for c in chunks if c[0] == "table"]
    assert len(table_chunks) == 1
    assert "Torque" in table_chunks[0][2] and "5 Nm" in table_chunks[0][2]
    raw_cells = {c[2].strip() for c in chunks if c[0] == "text"}
    assert {"Torque", "5 Nm", "Gas Pressure"} <= raw_cells, "expected the table cells duplicated as raw text"

    # Full-page renders are indexed as images regardless of content; there is
    # no way to distinguish "figure" from "whole page" beyond `content_type`.
    assert len(parsed.image_blocks) == 3  # 2 page renders + 1 embedded figure
    assert sum(1 for b in parsed.image_blocks if b.kind == "page_image") == 2


# --------------------------------------------------------------------------- #
# Structured pipeline: full heading path, table exactly once, section-tagged
# images, correct page numbers -- via the Docling converter.
# --------------------------------------------------------------------------- #
def test_structured_pipeline_section_awareness(sample_manual_pdf: Path):
    pytest.importorskip("docling")

    from src.ingestion.structural_chunker import StructuralChunker, heading_path_str
    from src.ingestion.structured_parser import parse_document

    parsed = parse_document(sample_manual_pdf)
    assert parsed.converter == "docling"
    assert parsed.num_pages == 2

    # Headings must be clean (no leaked markdown emphasis markers) and every
    # element must carry a resolved (0-based) page number.
    headings = [e for e in parsed.elements if e.kind == "heading"]
    assert all("*" not in h.text for h in headings)
    assert all(e.page is not None for e in parsed.elements)

    chunked = StructuralChunker().chunk(parsed)

    # Deep breadcrumb resolves correctly down to the numbered subsection.
    nozzle_chunk = next(c for c in chunked.text_chunks if "Turn off the main power" in c.text)
    assert nozzle_chunk.section == "4.1 Nozzle Replacement"
    assert heading_path_str(nozzle_chunk.heading_path) == (
        "Plasma Cutter X100 - Operations Manual > 4 Maintenance > "
        "4.1 Nozzle Replacement"
    )
    assert nozzle_chunk.page == 0

    safety_chunk = next(c for c in chunked.text_chunks if "protective gloves" in c.text)
    assert safety_chunk.section == "4.2 Safety"

    nozzle_detail_chunk = next(
        c for c in chunked.text_chunks if "distal end of the torch body" in c.text
    )
    assert nozzle_detail_chunk.section == "5.1 Nozzle Detail"
    assert nozzle_detail_chunk.page == 1

    # The table is emitted exactly once, kept intact, tagged with its section.
    tables = [c for c in chunked.text_chunks if c.content_type == "table"]
    assert len(tables) == 1
    assert "Torque" in tables[0].text and "5 Nm" in tables[0].text
    assert tables[0].section == "4.1 Nozzle Replacement"

    # Images carry section context (unlike the default pipeline's flat pages).
    assert len(chunked.images) >= 1
    assert all(img.section == "5 Torch Assembly Diagram" for img in chunked.images)
    assert all(img.page == 1 for img in chunked.images)
